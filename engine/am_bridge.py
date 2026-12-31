"""Listwise ranking on single-query features. No patient bank, label ID, source tag or true label."""
import numpy as np
# The two sub-pools mean source-specific groups in ordinary folds and independent halves
# of one source in cross-source folds. Keep only symmetric evidence and no source index.
EVIDENCE=[10,11,12,13,14,15,22,23,24,35,36,37,*range(45,54),59,60,*range(62,74),79,80]
DIRECT=[*range(10),41,42,43,44,54,55,56,57,58,61,*range(74,79)]
def attributes(x,ids,blind):
    mask=ids>=0
    keep=EVIDENCE if blind else EVIDENCE+DIRECT
    data=[x[:,:,keep]]
    votes=[]
    for i in [12,45,48,62,65]:
        a=np.where(mask,x[:,:,i],-np.inf)
        v=np.partition(a,-5,axis=1)[:,-5,None]
        # Ties at zero convey no term evidence.
        count=np.where(mask & (a>0),a>=v,False)
        votes.append(count)
        data.append(np.where(mask,a-v,0)[:,:,None])
    votes=np.stack(votes,axis=2)
    v=np.stack([votes.sum(2),votes[:,:,[0,3]].sum(2),votes[:,:,[1,2,4]].sum(2),
                np.minimum(x[:,:,16],x[:,:,19]),np.abs(x[:,:,16]-x[:,:,19]),
                np.abs(x[:,:,38]-x[:,:,39]), np.minimum(x[:,:,46],x[:,:,66]),
                np.minimum(x[:,:,13],x[:,:,63])],axis=2).astype('f')
    a=np.concatenate([*data,v],axis=2)
    a[~mask]=0
    return a
def relative(s):
    # Align around rank five without using any other case in the batch.
    t=np.partition(s,(-12,-5,-2),axis=1)
    return (s-t[:,-5,None])/np.maximum(t[:,-2,None]-t[:,-12,None],1.)
def mix(k,scores,ids):
    x=scores['X']
    if k=='X':return x
    if k in ('AD','AE','AF'):
        alpha=.24 if k!='AF' else .16
        return (1.-alpha)*relative(x)+alpha*relative(scores[k])
    assert k=='AG'
    # A second opinion counts more if X cannot separate the leading hits.
    def probs(s):
        p=np.exp((s-s.max(1,keepdims=True))/1.4)
        return p/p.sum(1,keepdims=True)
    px=probs(x)
    weight=.12+.36*(1-px.max(1,keepdims=True))
    return np.where(ids>=0,(1-weight)*px+weight*(.64*probs(scores['AE'])+.36*probs(scores['AF'])),-np.inf)
