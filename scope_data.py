"""Local lexical features for the five TUSGPT-Decide model editions."""
from __future__ import annotations

from functools import lru_cache as _cache
import hashlib as _hashlib
import io as _io
import json as _json
from pathlib import Path as _Path
import re as _re
import zlib as _zlib

import numpy as _np
from scipy.sparse import csr_matrix as _csr

__all__ = ["load", "lex_scores"]

_FILE = _Path(__file__).resolve().parent / "assets" / "scope.npz"
_DIGEST = "743eb89ac4dc57f2bd5c013ddbac81f74e7872ff05bc061077c5aa849cce1e23"
_SHAPE = (262144, 15799)
_TOKEN = _re.compile(r"[^\W_]+")
_LOWER = str.maketrans("Iİ", "ıi")


@_cache(maxsize=1)
def load() -> tuple[list[dict], _csr]:
    """Return the ordered label table and an unscaled float32 feature-by-label CSR."""
    payload = _FILE.read_bytes()
    if _hashlib.sha256(payload).hexdigest() != _DIGEST:
        raise ValueError("Yerel kod dizini doğrulanamadı. Uygulamayı yeniden kurun.")
    with _np.load(_io.BytesIO(payload), allow_pickle=False) as data:
        labels = _json.loads(data["labels"].tobytes())
        matrix = _csr((data["val"].astype(_np.float32), data["col"].astype(_np.int32),
                       data["ptr"]), shape=_SHAPE, copy=False)
    matrix.check_format(full_check=True)
    if len(labels) != _SHAPE[1] or not matrix.has_canonical_format:
        raise ValueError("Yerel kod dizini eksik.")
    for array in (matrix.data, matrix.indices, matrix.indptr):
        array.flags.writeable = False
    return labels, matrix


def lex_scores(text: str) -> _np.ndarray:
    """Sum the retained weights of distinct matching word and adjacent-pair buckets."""
    terms = [w[:6] for w in _TOKEN.findall(text.translate(_LOWER).lower())
             if len(w) > 2 or w.isdigit()]
    width, count = _SHAPE
    ids = {_zlib.crc32(w.encode("utf-8")) % width for w in terms}
    ids.update(_zlib.crc32((a + " " + b).encode("utf-8")) % width
               for a, b in zip(terms, terms[1:]))
    if not ids:
        return _np.zeros(count, dtype=_np.float32)
    cols = _np.array(sorted(ids), dtype=_np.int32)
    vector = _csr((_np.ones(len(cols), dtype=_np.float32), cols,
                   _np.array([0, len(cols)], dtype=_np.int32)), shape=(1, width))
    return (vector @ load()[1]).toarray().ravel()
