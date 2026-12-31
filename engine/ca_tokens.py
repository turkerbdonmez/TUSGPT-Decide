"""Portable Bilge query encoding with shared hidden states, independent of training files."""
import re

import numpy as np

from catalog import RERANKER_MAX_TOKENS

if __package__:
    from . import cc_teacher, encoder
else:
    import cc_teacher
    import encoder


D, SPANS, SEED = 128, 32, 74281
# Rule-based token salience, never estimated from the query corpus.
STOP = frozenset('ve ile bir bu de da için olarak sonra hasta hastanın hastada yapılan ise üzerine olarak başvurdu'.split())
WORD = re.compile(r'[^\W\d_]+(?:[’\x27][^\W\d_]+)?|\d+(?:[,.]\d+)*|[+\-−%°<>≥≤=/]')


def projection():
    # Project contextual hidden vectors, not the embedding table.
    return np.random.default_rng(SEED).standard_normal((2048, D), dtype=np.float32) / np.float32(np.sqrt(D))


def _spans(text, offsets):
    """Compact contiguous word groups, preserving negation, numbers and units.

    Each word is assigned to one span before subword pooling. Adjacent groups
    cover the entire sequence. Empty padding spans are zero, BOS never pooled.
    """
    words = list(WORD.finditer(text))
    out = np.zeros((SPANS, len(offsets)), dtype=np.float32)
    if not words:
        out[0, 1:] = 1 / (len(offsets)-1)
        return out
    sal = np.array([.18 if w.group().lower() in STOP else (.35 if not w.group()[0].isalnum() else 1.)
                    for w in words], np.float32)
    # A word broken into several Bilge pieces gets one total vote.
    ends = np.array([w.end() for w in words], np.int32)
    spans = np.array(offsets[1:], dtype=np.int32)
    centers = np.maximum(spans[:, 0], spans[:, 1] - 1)
    wi = np.searchsorted(ends, centers, side='right').clip(0, len(words)-1)
    starts = np.array([w.start() for w in words], np.int32)
    valid = np.where((spans[:, 1] > starts[wi]) & (spans[:, 0] < ends[wi]))[0]
    if len(valid) == 0:
        out[0, 1:] = 1 / (len(offsets)-1)
        return out
    w = wi[valid]
    n = min(SPANS, max(1, int(np.ceil(sal.sum()/1.8))))
    edge = (sal.cumsum() - .5 * sal) * (n / sal.sum())
    target = np.minimum(n-1, edge[w].astype(np.int32))
    out[target, valid+1] = sal[w] / np.bincount(w, minlength=len(words))[w]
    return out / np.maximum(out.sum(1, keepdims=True), 1e-8)

def query(model, text, projection):
    """Compute the unit vector and compressed contextual tokens in one Bilge pass.

    The GGUF stores the fixed projection in FP32. As in the original extraction,
    the product is calculated in the hidden state dtype, then normalized in FP32.
    """
    if not (isinstance(projection, np.ndarray) and projection.shape == (2048, D)
            and projection.dtype == np.float32 and np.isfinite(projection).all()):
        raise ValueError("Expected a finite [2048,128] FP32 projection")
    text = encoder.clean(text)
    encoded = model.tokenize.tokenizer.encode(text, add_special_tokens=True)
    ids = encoded.ids
    if len(ids) > RERANKER_MAX_TOKENS:
        raise ValueError(f"Olgu {len(ids)} token içeriyor. "
                         f"Başlangıç belirteci dahil sınır {RERANKER_MAX_TOKENS} token. "
                         "Lütfen metni kısaltın. Hiçbir bölüm otomatik olarak kesilmedi.")
    if not (1 < len(ids) and ids[0] == encoder.BOS and min(ids[1:]) >= 256
            and max(ids) < encoder.VOCAB and len(encoded.offsets) == len(ids)):
        raise ValueError("Bilge bu metni işleyemedi. Girdiyi kontrol edin.")
    att = _spans(text, encoded.offsets)
    vec, hidden = model.encoder.encode([ids], with_hidden=True)
    if isinstance(hidden, np.ndarray):
        def normalize(x):
            return x * np.reciprocal(np.sqrt(np.maximum((x*x).sum(axis=-1, keepdims=True), 1.e-12)))
        h = (hidden @ projection.astype(hidden.dtype, copy=False)).astype(np.float32)
        z = normalize(att[None] @ normalize(h)).astype(np.float16)
    else:
        import mlx.core as mx
        proj = mx.array(projection).astype(hidden.dtype)
        h = (hidden @ proj).astype(mx.float32)
        h = h * mx.rsqrt(mx.maximum(mx.sum(h*h, axis=-1, keepdims=True), 1.e-12))
        z = mx.array(att[None]) @ h
        z = (z * mx.rsqrt(mx.maximum(mx.sum(z*z, axis=-1, keepdims=True), 1.e-12))).astype(mx.float16)
        mx.eval(z, vec)
    v = np.asarray(vec, dtype=np.float32).copy()
    q = cc_teacher.compress_query(np.asarray(z))
    if v.shape != (1, 2048) or not np.isfinite(v).all() or q.shape != (1, 8, D):
        raise ValueError("Unexpected Bilge output")
    return v, q, len(ids)
