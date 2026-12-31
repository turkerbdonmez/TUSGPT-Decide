"""BX. A small joint transformer on frozen Bilge span and support tokens.

The candidate bank is fold-specific. Build it from the matching support-only
contextual.fit result. Its last slot transports the centering vector, never a
key/value in attention. No candidate index or other candidate enters a pair.
The caller adds the resulting logit to the base ranking score.
"""
import numpy as np
from rank_ops import mx

D, Q, T = 128, 8, 7
WIDTH, HEADS, FF, READ, LAYERS = 64, 2, 96, 32, 1
SPANS, PROTOS, TITLE_DIM, SEED = 32, 32, 2048, 74281
N_EVIDENCE, L = T - 1, Q + T - 1


def _unit(x):
    return x / np.sqrt(np.maximum((x*x).sum(-1, keepdims=True), 1.e-12))


def _need(condition, message):
    if not condition:
        raise ValueError(message)


def compress_query(ctx):
    """Raw span bank -> contiguous group means. Keep original norm until centering."""
    _need(ctx.ndim == 3 and ctx.shape[1:] == (SPANS, D), 'expected [n,32,128] spans')
    out = np.empty((len(ctx), Q, D), dtype=np.float16)
    for i in range(0, len(ctx), 1024):
        sl = slice(i, i+1024)
        x = np.asarray(ctx[sl], dtype=np.float32)
        _need(np.isfinite(x).all(), 'nonfinite spans')
        live = np.any(x != 0, axis=-1)
        count = live.sum(1, keepdims=True)
        slots = np.minimum(count, Q)
        index = (live.cumsum(1)-1) * slots // np.maximum(1, count)
        membership = ((index[:, None, :] == np.arange(Q)[None, :, None])
                      & live[:, None, :]).astype(np.float32)
        means = (membership @ x) / np.maximum(membership.sum(-1, keepdims=True), 1.)
        out[sl] = means
    _need(np.isfinite(out).all(), 'compressed spans outside fp16 range')
    return out


def _pool(v, anchor):
    """Four spherical centers. Greedy diverse seeds followed by one update."""
    rows = np.arange(len(v))
    live = np.any(v != 0, -1)
    first = np.where(live, (v*anchor[:, None]).sum(-1), -2.).argmax(1)
    seeds = [v[rows, first]]
    nearest = np.full(live.shape, -2., np.float32)
    for _ in range(N_EVIDENCE-3):
        nearest = np.maximum(nearest, (v*seeds[-1][:, None]).sum(-1))
        idx = np.where(live, nearest, 2.).argmin(1)
        seeds.append(v[rows, idx])
    seeds = np.stack(seeds, axis=1)
    scores = v @ seeds.swapaxes(1, 2)
    ix = scores.argmax(-1)
    member = np.eye(len(seeds[0]), dtype=np.float32)[ix] * live[..., None]
    merged = member.swapaxes(1, 2) @ v
    return _unit(np.where((merged*merged).sum(-1, keepdims=True) > 1.e-10,
                          merged, seeds))


def compress_candidates(profile, title):
    """Projected title, support anchor, four prototype clusters, support center."""
    n = len(title)
    v = profile['prototypes']
    _need(title.shape == (n, TITLE_DIM) and v.shape == (n, PROTOS, D),
          'expected [c,2048] titles and [c,32,128] prototypes')
    anchor = profile.get('anchors')
    _need(anchor is None or anchor.shape == (n,D), 'expected [c,128] anchors')
    center = np.asarray(profile['center'], dtype=np.float32)
    _need(center.shape == (D,) and np.isfinite(center).all(), 'expected fold center')
    # Same deterministic projection used by evidence/contextual.py.
    proj = np.random.default_rng(SEED).standard_normal((TITLE_DIM, D), dtype=np.float32)
    proj /= np.float32(np.sqrt(D))
    out = np.empty((n, T, D), dtype=np.float16)
    for i in range(0, n, 512):
        sl = slice(i, i+512)
        x = np.asarray(v[sl], dtype=np.float32)
        _need(np.isfinite(x).all(), 'nonfinite support prototypes')
        a = _unit(x.sum(1) if anchor is None else np.asarray(anchor[sl], dtype=np.float32))
        out[sl, 0] = _unit(np.asarray(title[sl], dtype=np.float32) @ proj)
        out[sl, 1] = a
        out[sl, 2:-1] = _pool(x, a)
        out[sl, -1] = center
    _need(np.isfinite(out).all(), 'nonfinite compressed candidate')
    return out


def init(seed):
    """Flat FP32 trainable parameter tree with local deterministic initialization."""
    rng = np.random.default_rng(seed)

    def draw(rows, cols, gain=1.):
        return rng.standard_normal((rows, cols), dtype=np.float32) * np.float32(gain / rows**.5)

    params = {
        'project': draw(D, WIDTH, D**.5),
        'roles': draw(4, WIDTH, .36),  # query / title / anchor / prototype
        'position': draw(Q, WIDTH, .16),
        'read': draw(WIDTH*5, READ),
        'score': draw(READ, 1, .45),
    }
    for i in range(LAYERS):
        key = draw(WIDTH, WIDTH, .62)
        # A weak matching prior at initialization. Separate gradients thereafter.
        params[f'qkv{i}'] = np.concatenate(
            (key + draw(WIDTH, WIDTH, .20), key, draw(WIDTH, WIDTH)), axis=1)
        params[f'attn{i}'] = draw(WIDTH, WIDTH, .5)
        params[f'up{i}'] = draw(WIDTH, FF)
        params[f'down{i}'] = draw(FF, WIDTH, .5)
    return {k: mx.array(v, dtype=mx.float32) for k, v in params.items()}


def _rms(x):
    return x * mx.rsqrt(mx.mean(x*x, axis=-1, keepdims=True) + 1.e-6)


def _silu(x):
    return x * mx.sigmoid(x)


def _joint(p, x, mask, i):
    """Full bidirectional self-attention within each case/candidate pair."""
    n = x.shape[0]
    d = WIDTH // HEADS
    qkv = (_rms(x) @ p[f'qkv{i}']).reshape(n, L, 3, HEADS, d)
    a, b, v = [part.squeeze(2).transpose(0,2,1,3) for part in mx.split(qkv, 3, axis=2)]
    scores = (a @ b.swapaxes(-1, -2)) * (d**-.5)
    weights = mx.softmax(scores + mask, axis=-1)
    context = (weights @ v).transpose(0,2,1,3).reshape(n, L, WIDTH)
    x = x + context @ p[f'attn{i}']
    return x + _silu(_rms(x) @ p[f'up{i}']) @ p[f'down{i}']


def logits(params, q, cand):
    """MLX [B,8,128] and [B,K,7,128] -> [B,K] float32 residuals."""
    _need(q.ndim == 3 and tuple(q.shape[1:]) == (Q, D), 'compressed query shape')
    _need(cand.ndim == 4 and tuple(cand.shape[2:]) == (T, D)
          and cand.shape[0] == q.shape[0], 'compressed candidate shape')
    batch, k = cand.shape[:2]
    _need(batch and k, 'empty batch or candidate list')
    n = batch*k
    q = q.astype(mx.float32)
    c = cand.astype(mx.float32).reshape(n,T,D)
    present = mx.any(q != 0, axis=-1)
    active = mx.broadcast_to(present[:, None, :], (batch,k,Q)).reshape(n,Q)
    z = (q[:, None] - c[:, -1:].reshape(batch, k, 1, D)).reshape(n,Q,D)
    z = z * mx.rsqrt(mx.maximum(mx.sum(z*z, axis=-1, keepdims=True), 1.e-10))
    tokens = mx.concatenate([z, c[:, :-1]], axis=1)
    roles = params['roles']
    offsets = mx.concatenate([params['position'] + roles[:1], roles[1:3],
                              mx.broadcast_to(roles[3:], (N_EVIDENCE-2, WIDTH))], axis=0)
    x = tokens @ params['project'] + offsets
    valid = mx.concatenate([active, mx.any(c[:, :-1] != 0, axis=-1)], axis=1)
    mask = mx.where(valid[:, None, None, :], 0., -1.e4)
    for i in range(LAYERS):
        x = _joint(params, x, mask, i)
    x = _rms(x) * valid[..., None]
    total = mx.sum(active, axis=1, keepdims=True).astype(mx.float32)
    case = mx.sum(x[:, :Q], axis=1) / mx.maximum(total, 1.)
    title, anchor = x[:, Q], x[:, Q+1]
    support = mx.mean(x[:, Q+2:], axis=1)
    joint = mx.concatenate([case, anchor, case*title, case*anchor, case*support], axis=1)
    score = _silu(joint @ params['read']) @ params['score']
    return mx.where(total > 0, score, 0.).reshape(batch, k).astype(mx.float32)

