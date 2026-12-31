"""Portable lexical pool and score. All features are local to each input and fixed training supports."""
import numpy as np
from scipy.sparse import csr_matrix
import am_tokens as lex_tokens
K=64
def unit(x):
    return x/np.maximum(np.linalg.norm(x,axis=-1,keepdims=True),1.e-7)
def project(v,mu):
    return unit(v-(v@mu)[:,None]*mu)
def aliases(groups):
    return [np.flatnonzero(groups==g) for g in np.flatnonzero(np.bincount(groups)>1)]
def payload(a):
    terms={v.tobytes():i for i,v in enumerate(a['keys'])}
    assert len(terms)==len(a['keys'])
    return terms
def unpack(a):
    d=len(a['keys']);n=len(a['ids'])
    mats=[csr_matrix((a['val'+k].astype('f'),a['col'+k].astype('i4'),a['ptr'+k]),shape=(d,n))for k in map(str,range(7))]
    return (mats,a['mu'],a['centroid'].astype('f'),a['title'].astype('f'),a['ids'],aliases(a['groups']))
def features(data,bow,v):
    mats,mu,c,t,ids,alias=data
    assert bow.shape[0]==len(v)
    # Exact retained terms, ordered phrases, short stems, repeated cues, cross-half recurrence, title, parent.
    w,p,a,r,b,h,e=[(bow@m).toarray() for m in mats]
    z=project(v,mu)
    u=z@c.T; s=z@t.T
    def scale(x):
        return x/np.maximum(x.max(1,keepdims=True),1.e-4)
    def center(x):
        y=x-x.mean(1,keepdims=True)
        return scale(y)
    # No H, H-rank, O-hybrid or candidate-origin term. Blend mostly lexical and include independent title matches.
    base=.18*scale(w)+.16*scale(p)+.1*scale(a)+.13*scale(r)+.12*scale(b)+.11*scale(h)+.035*scale(e)
    sim=.10*center(u)+.065*center(s)
    mix=base+sim
    rows=np.arange(len(v))[:,None]
    for group in alias:
        best=group[np.argmax(mix[:,group],axis=1)]
        val=mix[rows[:,0],best]
        mix[:,group]=-np.inf
        mix[rows[:,0],best]=val
    j=np.argpartition(-mix,K-1,axis=1)[:,:K]
    j=j[rows,np.lexsort((j,-mix[rows,j]),axis=1)]
    vals=[];votes=[];strength=[]
    for mat in (w,p,a,r,b,h,e,base,u,s,mix):
        x=mat[rows,j]
        m=x.max(1,keepdims=True)
        d=x.mean(1,keepdims=True)
        f=np.partition(x,-5,axis=1)[:,-5,None]
        sc=np.maximum(x.std(1,keepdims=True),1.e-5)
        votes.append((x>=f)&(x>0))
        strength.append((x-d)/sc)
        vals.extend((x,(x-d)/sc,x-m,(x-f)/sc))
    votes=np.stack(votes,axis=2)
    vals.extend([votes[:,:,:5].sum(2),votes[:,:,:7].sum(2),votes[:,:,-3:-1].sum(2),
                 np.minimum(strength[0],strength[8]),np.minimum(strength[5],strength[9]),
                 np.minimum(strength[3],strength[4]),np.minimum(strength[7],strength[9])])
    return ids[j],np.stack(vals,axis=2).astype('f')
class Ranker:
    def __init__(self,a,tree):
        self.tree=tree;self.keys=payload(a);self.data=unpack(a)
        assert tree.num_feature()==51
    def predict(self,v,texts):
        v=np.asarray(v,dtype='f')
        assert v.shape==(len(texts),self.data[2].shape[1]) and np.isfinite(v).all()
        result=np.empty((len(v),K),'i4');score=np.empty_like(result,dtype='f')
        for start in range(0,len(v),96):
            sl=slice(start,start+96)
            q=lex_tokens.encode(texts[sl],self.keys)
            ids,x=features(self.data,q,v[sl])
            raw=self.tree.predict(x.reshape(-1,x.shape[-1]),raw_score=True,num_threads=3).reshape(ids.shape)
            order=np.argsort(-raw,axis=1,kind='stable')
            result[sl]=np.take_along_axis(ids,order,axis=1)
            score[sl]=np.take_along_axis(raw,order,axis=1)
        assert np.isfinite(score).all()
        return result,score
