"""Independent X candidate, inference only. CPU ranking over cached or fresh vectors."""
import numpy as np
import rank_tw as rt

COLS=[10,11,*range(12,41),*range(45,54),59,60,*range(62,74),79,80]
def evidence(x):return x[:,:,COLS]
def rerank(scope,trees,d,debug=False):
 tree,pair,aux=trees
 tid,tx=d['T'];ids,x=d['U']
 core=rt.score(tree,tid,tx)
 independent=rt.score(aux,ids,evidence(x))
 # Keep T normalization intact. Nominate two new challengers before pair comparisons.
 n=(tid>=0).sum(1);col=np.arange(ids.shape[1])[None,:]
 old=col<n[:,None];extra=(ids>=0)&~old
 padded=np.pad(core,((0,0),(0,ids.shape[1]-tid.shape[1])),constant_values=-np.inf)
 score=np.where(old,.86*padded+.14*independent,independent-1.5)
 score[ids<0]=-np.inf
 score[extra]=np.minimum(score[extra],np.broadcast_to(np.sort(padded,axis=1)[:,-3,None],ids.shape)[extra])
 priority=np.where(old,score,-np.inf)
 ix=np.argsort(-priority,axis=1,kind='stable')[:,:12]
 challengers=np.argsort(-np.where(extra,score,-np.inf),axis=1,kind='stable')[:,:2]
 for i in range(2):
  rows=extra.sum(1)>i;ix[rows,11-i]=challengers[rows,i]
 z=np.arange(len(ids))[:,None]
 # Re-evaluate these 12 against each other, without guaranteeing a slot in the final output.
 sc=score[z,ix];u=ids[z,ix]
 final=rt._pair(scope,pair,x[z,ix],u,sc)
 score[z,ix]=final
 if debug:return score,ix
 return rt.top(ids,score)


class Ranker(rt.Ranker):
    """Original T pairwise ranker plus the X evidence model and 10+2 reranking."""
    def __init__(self, lab, a, lexmodel, stages='X'):
        if stages != 'X':
            raise ValueError('Only stage X is bundled')
        super().__init__(lab, a, lexmodel, 'T')
        self.trees = {'X': (*self.trees['T'], rt._tree(a['X.tree'], len(COLS)))}

    def predict(self, v, texts, keys=None):
        if keys is not None and tuple(keys) != ('X',):
            raise ValueError('Only stage X is bundled')
        v = np.asarray(v, dtype=np.float32)
        if v.shape != (len(texts), self.a['H'].shape[1]) or not np.isfinite(v).all():
            raise ValueError('Vector input shape or values')
        result = np.empty((len(v), 10), np.int32)
        for start in range(0, len(v), 128):
            sl = slice(start, start + 128)
            channels = rt.build(self.scope, self.a, self.lex, v[sl], texts[sl], True, True)
            result[sl] = rerank(self.scope, self.trees['X'], channels)
        return {'X': result}
