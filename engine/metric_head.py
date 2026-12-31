"""Combine a frozen Bilge embedding with the existing ranks without access to targets."""
import numpy as np
from rank_ops import mx
WEIGHTS={'L':.14,'M':.32,'S':.65}
def norm(a):
 return a*mx.rsqrt(mx.maximum((a*a).sum(-1,keepdims=True),1e-12))
def unique_rank(loc,s,groups):
 j=np.argsort(-s,axis=1,kind='stable')[:,:13]
 ranks=np.take_along_axis(loc,j,axis=1)
 g=groups[ranks]
 eq=g[:,:,None]==g[:,None,:]
 dup=(eq & np.tril(np.ones((13,13),bool),-1)[None]).any(axis=2)
 assert (~dup).sum(1).min()>=10
 t=np.argsort(dup,axis=1,kind='stable')[:,:10]
 return np.take_along_axis(ranks,t,axis=1)
class Projection:
 def __init__(self,arrays,groups):
  self.groups=np.asarray(groups,dtype='i')
  self.vis=arrays['vis'].astype('i')
  self.w=mx.array(arrays['w'].astype('f'))
  self.center=mx.array(arrays['center'].astype('f'))
  self.profiles=norm(mx.array(arrays['profiles'].astype('f')))
  self.it=np.full(len(self.groups),-1,'i');self.it[self.vis]=np.arange(len(self.vis))
  assert self.profiles.shape==(2,10317,384) and self.w.shape==(2048,384)
  mx.eval(self.profiles,self.w,self.center)
 def predict(self,v,merged,probe=None,levels=WEIGHTS,diagnostic=False):
  ids=self.it[merged];assert ids.min()>=0 and merged.shape==(len(v),10)
  q=norm(norm(mx.array(np.ascontiguousarray(v))-self.center)@self.w)
  u=q@self.profiles[0].T;w=q@self.profiles[1].T
  scores=(u+w)*.5-.06*mx.abs(u-w)
  res={}
  if probe is not None:
   # Each corpus uses the profiles from the other corpus.
   scores=mx.where(mx.array(probe[:,None]==0),w,u)
  top=mx.argpartition(-scores,63,axis=1)[:,:64]
  hi=mx.take_along_axis(scores,top,axis=1)
  ce_vals=mx.take_along_axis(scores,mx.array(ids),axis=1)
  mx.eval(hi,ce_vals,top)
  neural=np.asarray(hi);ind=self.vis[np.asarray(top)]
  if diagnostic or probe is not None:
   res['head']=unique_rank(ind,neural,self.groups)
   if probe is not None:return res
  both=np.concatenate([merged,ind],axis=1)
  prior=np.log(13./np.arange(2,12,dtype='f'))
  same=(ind[:,:,None]==merged[:,None,:]).any(axis=2)
  value=np.concatenate([np.asarray(ce_vals),neural],axis=1)
  z=(value-neural.mean(1,keepdims=True))/np.maximum(neural.std(1,keepdims=True),1.e-6)
  for stage,alpha in levels.items():
   s=z*alpha;s[:,:10]+=prior
   s[:,10:]=np.where(same,-1e5,s[:,10:])
   s[:,0]=1.e6
   out=unique_rank(both,s,self.groups)
   assert np.array_equal(out[:,0],merged[:,0])
   res[stage]=out
  return res
