"""One scoring implementation shared by offline GGUF and the experiment."""
import numpy as np
from rank_ops import mx
import cc_teacher as teacher
CHANNELS=16
def init(seed,student=False):
 g=np.random.default_rng(seed);out={} if student else teacher.init(seed)
 for key,a,b in [('ha',CHANNELS,48),('hb',48,24),('hc',24,1),('hr',CHANNELS,1)]:
  out[key]=mx.array(g.standard_normal((a,b),dtype=np.float32)*np.float32((.08 if key in ('hr','hc') else 1.)/np.sqrt(a)))
 out['ab']=mx.zeros(48);out['bb']=mx.zeros(24)
 return out
def student(net,x):
 def act(h):return h*mx.sigmoid(h)
 t=x.astype(mx.float32)
 h=act(t@net['ha']+net['ab']);h=act(h@net['hb']+net['bb'])
 return (h@net['hc']+t@net['hr']).squeeze(-1)
def head(net,x,q,bank,ids,k):
 if k=='CF':return student(net,x)
 raw=teacher.logits(net,q,bank[ids])
 return raw if k=='CA'else raw+student(net,x)
def infer(k,models,g,atlas,q,ids,x):
 vals=[];routes=0
 for b in range(0,len(ids),64):
  sl=slice(b,b+64);u=mx.array(q[sl]);cols=mx.array(ids[sl]);features=mx.array(x[sl])
  if k=='CG':
   score=student(g,features)
   sortedz=mx.sort(-score,axis=1)
   hard=(sortedz[:,5]-sortedz[:,4])<.45
   mx.eval(hard,score);z=np.asarray(score).copy()
   sel=np.flatnonzero(np.asarray(hard)).astype('i')
   if len(sel):
    j=mx.array(sel);teacher_z=sum(head(p,features[j],u[j],atlas,cols[j],'combined')for p in models)/len(models)
    mx.eval(teacher_z);z[sel]=.65*z[sel]+.35*np.asarray(teacher_z)
    routes+=len(sel)
   vals.append(z)
  else:
   z=sum(head(p,features,u,atlas,cols,k)for p in models)/len(models)
   mx.eval(z);vals.append(np.asarray(z).copy())
 value=np.concatenate(vals)
 if not np.isfinite(value).all():raise ValueError('Invalid portable scores')
 return value,routes
def merge(initial,ids,score,groups):
 """Keep the first result and normalize the contribution of each channel."""
 initial=np.asarray(initial,dtype='i');n=len(initial)
 assert initial.shape==(n,10) and len(ids)==n
 ids=np.asarray(ids,dtype='i')
 post=np.exp(np.clip((score-np.max(score,axis=1,keepdims=True))/1.45,-60.,0.))
 post=post/post.sum(1,keepdims=True)
 old=1/(np.arange(10,dtype='f')+2.)**1.2;old/=old.sum()
 base=np.broadcast_to(old,(n,10))
 z=np.concatenate([.81*base,.19*post],axis=1)
 labels=np.concatenate([initial,ids],axis=1)
 # Sum evidence from both channels. Keep prior identifier when titles are equivalent.
 same=(groups[initial][:,:,None]==groups[ids][:,None,:])
 z[:,:10]+= .19*(same*post[:,None,:]).sum(2)
 z[:,10:]=np.where(same.any(1),-1,z[:,10:]);z[:,0]=1.
 loc=np.argsort(-z,kind='stable',axis=1)[:,:10]
 out=np.take_along_axis(labels,loc,axis=1).astype('i')
 if not ((out[:,0]==initial[:,0]).all()and (np.diff(np.sort(groups[out],1),axis=1)>0).all()):raise ValueError('Rank invariant')
 return out
