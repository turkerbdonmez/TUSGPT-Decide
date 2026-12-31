"""Portable T–W ranker. Vectors and texts must have the same order."""

from collections import defaultdict
import re
import unicodedata

import numpy as np
from scipy.sparse import csr_matrix


_TR = str.maketrans('IİÇçĞğÖöŞşÜüıâîûÂÎÛ', 'iiccggoossuuiaiuaiu')
_WORDS = re.compile(r'[^\W_]{2,}', re.UNICODE)
_CONTEXT = [0, 1, 3, 5, 6, 7, 9, 10, 11, 12, 15, 16, 19, 22, 25, 30, 35, 41, 42, 44, 45, 48]


def _tokens(text):
    return _WORDS.findall(unicodedata.normalize('NFKC', text).translate(_TR).lower())


def _grams(w):
    padded = '^' + w + '$'
    return (padded[i:i + 5] for i in range(len(w) - 2))


def _csr(rows, n):
    offsets = np.empty(len(rows) + 1, np.int32)
    offsets[0] = 0
    np.cumsum([len(t[0]) for t in rows], out=offsets[1:])
    cols = np.concatenate([t[0] for t in rows], dtype=np.int32, casting='unsafe')
    vals = np.concatenate([t[1] for t in rows], dtype=np.float32)
    return csr_matrix((vals, cols, offsets), shape=(len(rows), n))


def _queries(model, texts):
    vocab, grams, keys = model['vocab'], model['grams'], model['keys']
    words, pairs, chars = [], [], []
    for text in texts:
        terms = _tokens(text)
        seq = np.asarray([vocab.get(t, -1) for t in terms], np.int64)
        words.append(np.unique(seq[seq >= 0], return_counts=True))
        mask = (seq[:-1] >= 0) & (seq[1:] >= 0)
        pair = (seq[:-1][mask] << 32) | seq[1:][mask]
        ix = np.searchsorted(keys, pair)
        valid = ix < len(keys)
        ix = ix[valid]
        pairs.append(np.unique(ix[keys[ix] == pair[valid]], return_counts=True))
        parts = np.asarray([grams.get(g, -1) for t in terms for g in _grams(t)], np.int32)
        chars.append(np.unique(parts[parts >= 0], return_counts=True))

    qw, qp, qc = _csr(words, len(vocab)), _csr(pairs, len(keys)), _csr(chars, len(grams))
    for q in (qw, qp):
        q.data *= 2. / (q.data + 1.)
    np.log(qc.data, out=qc.data)
    qc.data += 1.
    qc.data *= model['idf'][qc.indices]
    qc.eliminate_zeros()
    norm = np.sqrt(np.asarray(qc.multiply(qc).sum(axis=1)).ravel())
    qc.data *= np.repeat(1. / np.maximum(norm, 1e-10), np.diff(qc.indptr))
    return qw, qp, qc


def _scale(x):
    cut = min(32, max(1, x.shape[1] // 8))
    top = np.partition(x, -cut, axis=1)[:, -cut:].mean(axis=1, keepdims=True)
    return np.maximum(top - x.mean(axis=1, keepdims=True), 0.)


def _channels(model, texts, h, extra):
    qw, qp, qc = _queries(model, texts)
    bm = (qw @ model['words']).toarray()
    phrase = (qp @ model['pairs']).toarray()
    bm += .45 * phrase
    ch = (qc @ model['chars']).toarray()
    scale = _scale(h)
    scale[scale < 1e-7] = 1.
    o = h.copy()
    for z, alpha in ((bm, .23), (ch, .18)):
        norm = np.maximum(_scale(z), z.max(axis=1, keepdims=True) / 3)
        z /= np.maximum(norm, 1e-7)
        o += np.minimum(z, 1.5) * (alpha * scale)
    return (o, bm, ch, phrase), ((qw @ model["terms"]).toarray() if extra else None)


class _Scope:
    """Filter to trained, visible leaf diagnoses/injuries, with stable code ties."""

    def __init__(self, lab):
        codes, titles, groups, visible, group_ids = set(), {}, {}, [], []
        for i, row in enumerate(lab):
            code, title, group = row['code'], row['title'], row['group']
            if not code or code in codes or not title or group in ('', None):
                raise ValueError('Invalid or repeated catalog entry')
            if titles.setdefault(title, group) != group:
                raise ValueError('Conflicting title groups')
            codes.add(code)
            group_ids.append(groups.setdefault(group, len(groups)))
            if (row['terminal'] and row['task'] in ('diagnosis', 'injury')
                    and row['visible'] and row['train_count'] > 0):
                visible.append(i)
        self.groups = np.asarray(group_ids, np.int32)
        self.ids = np.array(sorted(visible, key=lambda i: lab[i]['code']), dtype=np.int32)
        positions = defaultdict(list)
        for j, group in enumerate(self.groups[self.ids]):
            positions[group].append(j)
        self.count = len(positions)
        self.aliases = [np.array(ids) for ids in positions.values() if len(ids) > 1]
        self.cat = np.unique([r['code'][:3] for r in lab], return_inverse=True)[1].astype('i4')
        self.depth = np.asarray([len(r['code'].replace('.', '')) for r in lab], 'f')
        self.freq = np.bincount(self.cat[self.ids], minlength=int(self.cat.max()) + 1)[self.cat].astype('f')
        self.parent = np.unique([str(r.get('parent') or '') for r in lab],
                                return_inverse=True)[1].astype('i4')
        self.parent[[r.get('parent') in (None, '', '0', 0) for r in lab]] = -1

    def shortlist(self, x, k):
        if self.count < k or not np.isfinite(x).all():
            raise ValueError('Insufficient groups or non-finite scores')
        scores = np.take(x, self.ids, axis=1)
        rows = np.arange(len(scores))
        for alias in self.aliases:
            best = alias[np.argmax(scores[:, alias], axis=1)]
            value = scores[rows, best]
            scores[:, alias] = -np.inf
            scores[rows, best] = value
        out = np.empty((len(x), k), dtype=np.int32)
        for j in range(k):
            pos = scores.argmax(axis=1)
            out[:, j] = self.ids[pos]
            scores[rows, pos] = -np.inf
        return out

    def union(self, h, o):
        # H keeps the first 32 places. O contributes only additional title groups.
        a, b = self.shortlist(h, 32), self.shortlist(o, 32)
        both = self.groups[a][:, :, None] == self.groups[b][:, None, :]
        extra = ~both.any(axis=1)
        ids = np.full((len(a), 64), -1, 'i4')
        ids[:, :32] = a
        hr, orr = np.full_like(ids, 32), np.full_like(ids, 32)
        hr[:, :32] = np.arange(32)
        orr[:, :32] = np.where(both.any(axis=2), both.argmax(axis=2), 32)
        i, j = np.nonzero(extra)
        k = 31 + extra.cumsum(axis=1)[i, j]
        ids[i, k], orr[i, k] = b[i, j], j
        return ids, hr, orr


def _centered(v, u):
    z = v - (v @ u)[:, None] * u
    return z / np.maximum(np.linalg.norm(z, axis=-1, keepdims=True), 1e-8)


def _features(scope, prof, v, h, o, bm, ch, bg, union):
    """The 62 P features, including the original normalization and padding rules."""
    ids, hr, orr = union
    mask = ids >= 0
    ind = np.maximum(ids, 0)
    n = mask.sum(1, keepdims=True)

    def sig(z):
        center = (z * mask).sum(1, keepdims=True) / n
        scale = np.sqrt(((z - center) ** 2 * mask).sum(1, keepdims=True) / n)
        return [z, (z - center) / np.maximum(1e-6, scale),
                z - np.where(mask, z, -np.inf).max(1, keepdims=True)]

    a, b, bm, ch, bg = [np.take_along_axis(x, ind, axis=1) for x in (h, o, bm, ch, bg)]
    z = _centered(v, prof['center'])
    i, j = np.nonzero(mask)
    dot = np.zeros((len(v), ids.shape[1], 7), 'f')
    for start in range(0, len(i), 512):
        sl = slice(start, start + 512)
        dot[i[sl], j[sl]] = np.einsum('bkd,bd->bk', prof['proto'][ind[i[sl], j[sl]]], z[i[sl]])
    cat = scope.cat[ind]
    same = (cat[:, :, None] == cat[:, None, :]) & mask[:, None, :]
    sd = prof['sig'][ind]
    feat = sig(a) + [
        a - a[:, 4:5], a - a[:, 9:10], hr,
        (same & (hr[:, None, :] < 32)).sum(2), same[:, :, :5].sum(2), same[:, :, 0],
        np.max(np.where(same, a[:, None, :], -1e5), axis=2) - a,
        scope.depth[ind], scope.freq[ind],
    ] + sig(dot[:, :, 0]) + [sd[:, :, :2].mean(axis=2)]
    for d in (dot[:, :, 1], dot[:, :, 2], dot[:, :, 1:3].max(axis=2)):
        feat += sig(d)
    for t in (3, 5):
        d = dot[:, :, t:t + 2]
        feat += sig(d.max(axis=2)) + [d.min(axis=2), d.max(axis=2) - dot[:, :, 1 if t == 3 else 2]]
    feat += sig(dot[:, :, 3:].max(axis=2)) + [sd[:, :, i] for i in (0, 1, 2)]
    feat += sig(b) + [orr] + sig(bm) + sig(ch) + sig(np.log1p(bg))
    feat += [hr - orr, 1 / (12 + hr) + 1 / (12 + orr), np.minimum(hr, orr),
             (same & (orr[:, None, :] < 5)).sum(2),
             np.max(np.where(same, b[:, None, :], -1e5), axis=2) - b,
             np.minimum(ch, bm), ch - bm, b - a]
    result = np.stack(feat, axis=2).astype('f')
    result[~mask] = 0
    return ids, result


def _matrix(a, b, cat, sib):
    d = a - b
    avg = .5 * (a[:, _CONTEXT] + b[:, _CONTEXT])
    extra = np.column_stack([cat, sib, d[:, 42] - d[:, 1], d[:, 45] - d[:, 48],
                             d[:, 16] - d[:, 19], d[:, 25] - d[:, 30],
                             np.minimum(a[:, 5], b[:, 5]), np.minimum(a[:, 44], b[:, 44])])
    return np.ascontiguousarray(np.concatenate([d, avg, extra], axis=1), dtype='f')


def _pair(scope, tree, x, ids, scores):
    # Every union has at least 32 valid candidates, so the full top 12 is valid.
    top = np.argsort(-scores, axis=1, kind='stable')[:, :12]
    l, r = np.triu_indices(12, 1)
    rows = np.repeat(np.arange(len(ids)), len(l))
    i1, i2 = top[:, l].ravel(), top[:, r].ravel()
    d = tree.num_feature() - 30
    a, b = x[rows, i1, :d], x[rows, i2, :d]
    left, right = ids[rows, i1], ids[rows, i2]
    cat = scope.cat[left] == scope.cat[right]
    parent = scope.parent[left]
    sib = (parent >= 0) & (parent == scope.parent[right])
    mat = np.concatenate([_matrix(a, b, cat, sib), _matrix(b, a, cat, sib)])
    raw = tree.predict(mat, raw_score=True, num_threads=3)
    pair = .5 * (raw[:len(rows)] - raw[len(rows):])
    old = scores[rows, i1] - scores[rows, i2]
    confidence = np.abs(np.tanh(pair / 1.9))
    mass = (1. + .30 * cat + .20 * sib) * np.exp(-old / 1.7)
    value = np.clip((pair - old) * .55, -.80, .80) * confidence * mass
    delta, weights = np.zeros_like(scores), np.full_like(scores, .70)
    np.add.at(delta, (rows, i1), value)
    np.add.at(delta, (rows, i2), -value)
    np.add.at(weights, (rows, i1), mass)
    np.add.at(weights, (rows, i2), mass)
    return scores + delta / weights


def _tree(blob, features):
    import lightgbm as lgb

    if blob.dtype not in (np.int8, np.uint8) or not 0 < blob.nbytes <= 128 << 20:
        raise ValueError('Expected a LightGBM text tensor')
    text = blob.tobytes().decode('utf-8')
    if not text.startswith('tree\n') or '\0' in text:
        raise ValueError('Invalid LightGBM text')
    model = lgb.Booster(model_str=text)
    if model.num_feature() != features or model.num_model_per_iteration() != 1:
        raise ValueError('Unexpected LightGBM dimensions')
    return model


def expand(scope, union, third):
    orig, hr, orr = union
    add = scope.shortlist(third, 16)
    mask = orig >= 0
    both = (scope.groups[orig][:, :, None] == scope.groups[add][:, None, :]) & mask[:, :, None]
    extra = ~both.any(1)
    ids = np.pad(orig, ((0,0),(0,16)), constant_values=-1)
    ur = np.full_like(ids,16)
    ur[:, :64] = np.where(both.any(2), both.argmax(2), 16)
    i,j = np.nonzero(extra)
    k = mask.sum(1)[i] + extra.cumsum(1)[i,j] - 1
    ids[i,k], ur[i,k] = add[i,j], j
    return (ids, np.pad(hr, ((0,0),(0,16)), constant_values=32),
            np.pad(orr, ((0,0),(0,16)), constant_values=32)), ur


def build(scope, a, model, v, texts, first=True, extra=True):
    h = v @ a['H'].T
    channels, terms = _channels(model, texts, h, extra)
    union = scope.union(h, channels[0])
    out = {}
    if first:
        out['T'] = _features(scope, a, v, h, *channels, union)
    if extra:
        z = _centered(v, a['center'])
        sim = z @ a['catalog'].T
        center = z @ a['proto'][:,0].T
        kw = terms / np.maximum(np.maximum(_scale(terms), terms.max(1,keepdims=True)/3),1.e-6)
        third = .54*center + .46*sim + .095*np.minimum(kw,1.6)
        extended, ur = expand(scope, union, third)
        ids, feat = _features(scope, a, v, h, *channels, extended)
        m = ids>=0
        n = m.sum(1,keepdims=True)
        add = []
        for signal in (sim, kw, np.log1p(terms), third):
            val = np.take_along_axis(signal,np.maximum(0,ids),1)
            avg = (val*m).sum(1,keepdims=True)/n
            std = np.sqrt(((val-avg)**2*m).sum(1,keepdims=True)/n)
            add.extend((val,(val-avg)/np.maximum(1e-6,std),val-np.where(m,val,-np.inf).max(1,keepdims=True)))
        add.extend((ur,1/(ur+8),np.minimum(ur,feat[:,:,5]),feat[:,:,5]-ur,feat[:,:,44]-ur,
                    add[0]-feat[:,:,12],np.minimum(add[3],feat[:,:,45])))
        extended = np.concatenate((feat,np.stack(add,axis=2).astype('f')),axis=2)
        extended[~m] = 0
        out['U'] = ids, extended
    return out


def score(tree,ids,x):
    mask = ids>=0
    scores = np.full(ids.shape,-np.inf,'f')
    scores[mask] = tree.predict(x[mask],raw_score=True,num_threads=4)
    if not np.isfinite(scores[mask]).all():
        raise ValueError('Invalid ranking score')
    return scores


def top(ids,scores):
    pos = np.argsort(-scores,axis=1,kind='stable')[:,:10]
    return np.take_along_axis(ids,pos,axis=1)


class Ranker:
    def __init__(self, lab, a, lexmodel, stages):
        self.scope = _Scope(lab)
        self.a = a
        self.lex = lexmodel
        self.trees = {}
        for k in stages:
            if k not in 'TUVW':
                raise ValueError('Unknown stage')
            self.trees[k] = _tree(a[k+'.tree'],62 if k=='T' else 81), _tree(a[k+'.pair'],111 if k=='W' else 81)

    def predict(self, v, texts, keys=None):
        keys = tuple(keys or self.trees.keys())
        v = np.asarray(v, dtype='f')
        if v.shape!=(len(texts),self.a['H'].shape[1]) or not np.isfinite(v).all():
            raise ValueError('Vector input shape or values')
        results = {k:np.empty((len(v),10),'i4') for k in keys}
        for i in range(0,len(v),96):
            sl = slice(i,i+96)
            d = build(self.scope,self.a,self.lex,v[sl],texts[sl],'T' in keys,any(k!='T' for k in keys))
            for k in keys:
                tree, pair = self.trees[k]
                ids, x = d['T' if k=='T' else 'U']
                scores = _pair(self.scope,pair,x,ids,score(tree,ids,x))
                if not np.isfinite(scores[ids>=0]).all():
                    raise ValueError('Invalid final score')
                results[k][sl] = top(ids,scores)
        return results
