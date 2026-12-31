"""Model inference. No label knowledge other than the published codebook. CPU sparse + MLX."""
import numpy as np
from rank_ops import mx
from metric_head import norm,unique_rank
from lexical import Lexical
def wide(atlas_obj,vec,text,q,initial):
 # Same pre-gate retrieval as adaptive2/runner/expand. No CM learned gate or calibration.
 import atlas
 a=atlas_obj;u=mx.array(a.vis);p=a.space
 case=norm(mx.array(vec)-p['mean']);context=norm(mx.array(q.astype('f').mean(1))-p['qmean'])
 lexical=mx.array((atlas.words(text)@a.index).toarray())
 scores=[(case@p['center'].T)[:,u],(case@p['titles'].T)[:,u],(context@p['context'].T)[:,u],lexical[:,u]]
 z=[mx.clip((r-mx.mean(r,axis=1,keepdims=True))/mx.maximum(mx.std(r,axis=1,keepdims=True),1.e-5),-5.,14.) for r in scores]
 combo=.46*z[0]+.10*z[1]+.16*z[2]+.28*z[3]
 def take(s,k):
  i=mx.argpartition(-s,k,axis=1)[:,:k];v=mx.take_along_axis(s,i,axis=1);mx.eval(i,v)
  t=a.vis[np.asarray(i)]
  return np.take_along_axis(t,np.lexsort((t,-np.asarray(v)),axis=1),axis=1)
 r=np.column_stack([initial,take(combo,64),take(scores[1],32),take(scores[3],32),take(scores[0],32)])
 out=np.full(r.shape,-1,'i')
 for j,row in enumerate(r):
  keep=np.sort(np.unique(a.g[row],return_index=True)[1]);out[j,:len(keep)]=row[keep]
 return out
def pick(x,i):return np.take_along_axis(x,i,axis=1)
class Clinical:
 def __init__(self,ct,arrays,lex,policy):
  self.head=ct;self.weights=policy;self.lex=Lexical(lex)
  self.W=mx.array(arrays['w']);self.C=mx.array(arrays['c']);self.profile=norm(mx.array(arrays['a']).astype(mx.float32))
  self.family=arrays['g'];self.unknown=arrays['u'];self.vis=ct.vis
  if not np.array_equal(self.vis,self.lex.vis):raise ValueError('Visibility drift')
  mx.eval(self.W,self.C,self.profile)
 def predict(self,v,tx,merged,pool,details=False):
  x=mx.array(v);ct=self.head
  h=norm(norm(x-ct.center)@ct.w)
  p=h@ct.profiles[0].T;r=h@ct.profiles[1].T
  core=.5*(p+r)-.06*mx.abs(p-r)
  sibling=norm(norm(x-self.C)@self.W)@self.profile.T
  words=mx.array(self.lex.score(tx))
  def tops(s):
   cols=mx.argpartition(-s,63,axis=1)[:,:64]
   val=mx.take_along_axis(s,cols,axis=1)
   mx.eval(cols,val)
   return np.asarray(cols).astype('i'),np.asarray(val)
  bins=[tops(s)for s in (core,sibling,words)]
  raw=np.column_stack([merged,pool]+[self.vis[z[0]]for z in bins])
  vld=raw>=0
  # One row per code. Deduplicate equivalent display headings only at the end.
  order=np.argsort(raw,axis=1,kind='stable');a=pick(raw,order)
  keep=np.ones_like(a,bool);keep[:,1:]=np.diff(a,axis=1)!=0
  np.put_along_axis(vld,order,keep,axis=1);vld&=(raw>=0)
  pos=ct.it[np.maximum(raw,0)];safe=np.maximum(pos,0)
  assert (pos[vld]>=0).all()
  def feature(s,b):
   val=np.asarray(mx.take_along_axis(s,mx.array(safe),axis=1))
   hi=b[1]
   return (val-hi.mean(1,keepdims=True))/np.maximum(hi.std(1,keepdims=True),1.e-5)
  sc=feature(core,bins[0])
  ss=np.clip(feature(sibling,bins[1]),-2.,5.)
  sl=np.clip(feature(words,bins[2]),-2.,5.)
  g=self.family[safe];rel=(g[:,:,None]==g[:,None,:10])
  support=rel.sum(-1)
  # More than one competing code under the same diagnosis, or a very close family hit.
  amb=np.minimum(1.,support/2.)*(.55+.45*rel[:,:,:5].any(2))
  backoff=amb*self.unknown[safe]
  # Broad shortlist membership, not the old CM classifier. Reward corroboration from several channels.
  belongs=np.zeros((len(v),len(self.vis)+1),'f')
  poolpos=np.where(pool<0,len(self.vis),ct.it[pool])
  np.put_along_axis(belongs,poolpos,1.,axis=1)
  seen=pick(belongs,safe)
  corroborate=np.clip(.36*ss+.33*sl+.31*np.clip(sc,-2,5),-1.5,4.5)
  broad=seen*(.75+corroborate)
  prior=np.zeros_like(sc);prior[:,:10]=np.log(13./np.arange(2,12,dtype='f'))
  res={}
  for k,(c,b,s,l,t) in self.weights.items():
   val=prior+c*sc+b*broad+s*ss+l*sl+t*backoff
   if k!='DB':val[:,0]=1e6
   else:val[:,0]+=.20
   val[~vld]=-1e6
   res[k]=unique_rank(raw,val,ct.groups)
  if details:return res,np.where(vld,raw,-1)
  return res
