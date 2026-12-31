import numpy as np
import rank_tw as rt
import rank_x as xr
import am_bridge as rb
import am_style as style
import am_lex as lm

def soft(z,t=1.4):
 a=np.exp((z-z.max(1,keepdims=True))/t)
 return a/a.sum(1,keepdims=True)
def merge(scope,ids,probs,extra,w):
    more,logit=extra
    p=soft(logit,1.25)
    n=len(ids)
    common=(scope.groups[ids][:,:,None]==scope.groups[more][:,None,:])&(ids[:,:,None]>=0)
    match=np.any(common,axis=1)
    l=np.where(ids>=0,(1-w)*probs+w*(common*p[:,None,:]).sum(2),-np.inf)
    r=np.where(match,-np.inf,w*p)
    return rt.top(np.column_stack((ids,more)),np.column_stack((l,r)))
"""Training-distribution vocabulary familiarity without storing the raw dictionary."""
from collections import Counter
import re,hashlib,unicodedata
import numpy as np
def tokens(text):
 return re.findall(r'[a-zçğıöşüâîû]+|\d+|[^\w\s]',unicodedata.normalize('NFKC',text).translate(str.maketrans('Iİ','ıi')).lower())
def hashed(t):
 return hashlib.blake2b(t.encode(),digest_size=12).digest()
def encode(tx,lookup):
 out=np.zeros((len(tx),len(lookup)),'f')
 for i,t in enumerate(tx):
  seq=tokens(t)
  for w,n in Counter(seq).items():
   k=lookup.get(hashed('0' if w.isdecimal()else w))
   if k is not None:out[i,k]+=n
  np.sqrt(out[i],out=out[i])
  out[i]/=np.sqrt(max(1,len(seq)))
 return out
def indices(block):
 return {z.tobytes():i for i,z in enumerate(block['vocabulary'])}
def surprise(a,b):
 x=a-b['m']
 return np.sum((x@b['chol'])**2,axis=1),a@b['direction']
def atypical(tx,block,ix):
 d,x=surprise(encode(tx,ix),block)
 return (d>block['high'][0])|(x<block['low'][0])

"""No coded diagnosis or source identity in this query's routing features."""
import numpy as np
def diagnostics(x,ids):
    out=[]
    ok=ids>=0
    for j in (0,12,41,45,48,51,62,65,71):
        a=np.where(ok,x[:,:,j],-np.inf)
        levels=np.sort(a,axis=1)[:,-1:-13:-1]
        s=np.maximum(levels[:,0]-levels[:,-1],1.e-6)
        out.extend([levels[:,0],(levels[:,0]-levels[:,1])/s,(levels[:,0]-levels[:,4])/s,
                     a[:,0]/np.maximum(np.abs(levels[:,0]),.01),
                     np.mean((a[:,:5]-levels[:,4,None])/s[:,None],axis=1),
                     (a[:,:5]>=levels[:,4,None]).sum(1)])
    out.extend([x[:,0,7],x[:,0,9],x[:,0,44],x[:,0,74],x[:,:5,44].mean(1),x[:,:5,74].mean(1)])
    z=np.column_stack(out).astype('f');assert np.isfinite(z).all();return z

def anchor(scope,z,pred,keep):
 # Stable insertion, including deduplication of synonymous titles.
 for i in np.flatnonzero(keep):
  first=z[i,0];p=pred[i];q=p[scope.groups[p]!=scope.groups[first]]
  pred[i]=np.r_[first,q[:9]]

def unit(x):return x/np.maximum(np.linalg.norm(x,axis=1,keepdims=True),1.e-8)
def top_dense(scope,s,k=48):
 v=s[:,scope.ids].copy();rows=np.arange(len(s))[:,None]
 for group in scope.aliases:
  best=group[np.argmax(v[:,group],axis=1)]
  val=v[rows[:,0],best];v[:,group]=-np.inf;v[rows[:,0],best]=val
 idx=np.argpartition(-v,k-1,axis=1)[:,:k]
 idx=idx[rows,np.lexsort((idx,-v[rows,idx]),axis=1)]
 return scope.ids[idx],v[rows,idx]
def mixprob(scope,ids,p,ids2,r,w):
 # Combine by visible title, retain representative ID of earlier channel.
 m=(ids[:,:,None]>=0)&(scope.groups[ids][:,:,None]==scope.groups[ids2][:,None,:])
 a=np.where(ids>=0,(1-w)*p+w*(m*r[:,None,:]).sum(2),-np.inf)
 b=np.where(m.any(1),-np.inf,w*r)
 return np.column_stack((ids,np.where(np.isfinite(b),ids2,-1))),np.column_stack((a,b))
def baselines(scope,ids,s,lex,old,word,unseen):
 ad=rb.mix('AD',s,ids);ag=rb.mix('AG',s,ids)
 distinct=.64*soft(s['AE'])+.36*soft(s['AF'])
 broad=.55*ag+.45*distinct;first=rt.top(ids,ad)
 gate=old|word|unseen;conf=soft(ad,.24);high=conf.max(1)>=.60
 base=np.where(old[:,None]|high[:,None],broad,.75*distinct+.25*ag)
 l,r=mixprob(scope,ids,np.where(gate[:,None],base,conf),lex[0],soft(lex[1],1.25),.12*gate[:,None])
 return l,r,first,(gate&~old&high)
# Imports and reference soft()/merge() are prepended at export time.
class Ranker(rt.Ranker):
    """Offline score fusion. Exposes the feature and fusion stages separately."""
    def __init__(self, lab, a, lexmodel, stages):
        if stages != 'fusion':
            raise ValueError('Expected the score fusion head')
        super().__init__(lab,a,lexmodel,'T')
        self.stage = stages
        self.x = (*self.trees['T'],rt._tree(a['X.tree'],len(xr.COLS)))
        self.models = {k:rt._tree(a[k+'.tree'],len(rb.EVIDENCE)+13+(0 if k=='AF' else len(rb.DIRECT)))
                       for k in ('AD','AE','AF')}
        self.trees = {stages:self.models}
        def group(prefix):
            return {k[len(prefix):]:v for k,v in a.items() if k.startswith(prefix)}
        self.geo, self.style, aux = group('AI.'), group('style.'), group('pool.')
        dim = a['H'].shape[1]
        n = len(self.scope.ids)
        for table,fields in [
            (self.geo,{'mean':(dim,), 'threshold':(1,), 'whitening':(dim,dim)}),
            (self.style,{'mu':(63,), 'scale':(63,), 'cutoff':(1,), 'chol':(63,63)})]:
            if set(table)!=set(fields) or any(table[k].shape!=shape or table[k].dtype!=np.float32
                                               for k,shape in fields.items()):
                raise ValueError('Invalid routing tensors')
        if not (np.array_equal(aux['ids'],self.scope.ids) and
                np.array_equal(aux['groups'],self.scope.groups[self.scope.ids]) and
                aux['keys'].ndim==2 and aux['keys'].shape[1]==16 and aux['keys'].dtype==np.int8 and
                aux['mu'].shape==(dim,) and aux['centroid'].shape==aux['title'].shape==(n,dim)):
            raise ValueError('Invalid lexical support or label alignment')
        self.other = lm.Ranker(aux,rt._tree(a['AM.tree'],51))
        for matrix in self.other.data[0]:
            matrix.check_format(full_check=True)

        self.word = group('word.')
        dim = len(self.word['vocabulary'])
        if not (self.word['vocabulary'].shape == (768,12) and self.word['vocabulary'].dtype == np.int8
                and self.word['chol'].shape == (dim,dim) and self.word['direction'].shape == (dim,)
                and self.word['m'].shape == (dim,) and self.word['low'].shape == self.word['high'].shape == (1,)):
            raise ValueError('Vocabulary arrays')
        self.lookup = indices(self.word)
        if len(self.lookup) != dim:
            raise ValueError('Duplicate term digest')


        self.domain = rt._tree(a['AR.tree'],60)
        self.cutoff = a['AR.cutoff'].view('<f8').item()
        if not np.isfinite(self.cutoff):
            raise ValueError('Non-finite domain threshold')

        self.policy = group('policy.')
        if set(self.policy)!={'center','direction'} or any(z.dtype!=np.float32 or z.shape!=(a['H'].shape[1],) for z in self.policy.values()):
            raise ValueError('Invalid embedding router')
        self.dense = group('transfer.')
        dim = a['H'].shape[1]
        shapes = {'R':(dim,dim), 'full':(len(lab),dim), 'a':(dim,256), 'b':(256,dim), 'scale':(1,)}
        if set(self.dense)!=set(shapes) or any(self.dense[k].shape!=shape or self.dense[k].dtype!=np.float32
                                               for k,shape in shapes.items()):
            raise ValueError('Invalid transfer head')

    def projected(self,v):
        a = self.dense
        x = unit(v@a['R'])
        z = unit(x+(x@a['a'])@a['b'])
        return top_dense(self.scope,(z@a['full'].T)*np.exp(a['scale'][0]))

    def routes(self,v,texts):
        self.predict(v,texts)
        return self.last_masks

    def batch(self,v,texts):
        geo,surface = style.outlier(v,texts,self.geo,self.style)
        old = geo|surface
        word = atypical(texts,self.word,self.lookup)
        d = rt.build(self.scope,self.a,self.lex,v,texts)
        ids,x = d['U']
        base = xr.rerank(self.scope,self.x,d,True)[0]
        unseen = self.domain.predict(diagnostics(x,ids),raw_score=True,num_threads=3)>self.cutoff
        self.last_masks = (geo,surface,word,unseen)
        routed = old|word|unseen
        att = rb.attributes(x,ids,False)
        scores = {'X':base,'AD':rt.score(self.models['AD'],ids,att),
                  'AE':rt.score(self.models['AE'],ids,att),
                  'AF':rt.score(self.models['AF'],ids,rb.attributes(x,ids,True))}
        lex = self.other.predict(v,texts)
        left,right,first,strong = baselines(self.scope,ids,scores,lex,old,word,unseen)
        extra,z = self.projected(v)
        cross = self.combine(left,right,first,strong,extra,z,routed)
        # The complement of this union never uses AM's atypical route, so AM there is the AD ranking.
        self.last_projected = routed | (((v-self.policy['center'])@self.policy['direction'])>0)
        return np.where(self.last_projected[:,None],cross,first)

    def combine(self,left,right,first,strong,extra,z,routed):
        a,b = mixprob(self.scope,left,right,extra,soft(z,2.),np.where(routed[:,None],.18,.055))
        out = rt.top(a,b)
        anchor(self.scope,first,out,strong)
        return out

    def predict(self,v,texts,keys=None):
        if keys is not None and keys != self.stage and tuple(keys)!=(self.stage,):
            raise ValueError('Only the score fusion stage is bundled')
        v = np.asarray(v,dtype=np.float32)
        if v.shape!=(len(texts),self.a['H'].shape[1]) or not np.isfinite(v).all():
            raise ValueError('Vector input shape or values')
        out = np.empty((len(v),10),np.int32)
        masks = np.zeros((4,len(v)),bool)
        chosen = np.zeros(len(v),bool)
        for start in range(0,len(v),128):
            sl = slice(start,start+128)
            out[sl] = self.batch(v[sl],texts[sl])
            masks[:,sl] = np.stack(self.last_masks)
            chosen[sl] = self.last_projected
        self.last_projected = chosen
        self.last_masks = tuple(masks)
        return {self.stage:out}
