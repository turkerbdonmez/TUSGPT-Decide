"""Reranker operations on MLX or NumPy. Importing this file never imports Metal.

The frozen Reranker heads were authored against mlx.core. Their array operations also
exist in NumPy except for the primitives below. Use context-local dispatch so
a CPU session cannot change another session's Metal backend.
"""
from contextlib import contextmanager
from contextvars import ContextVar

import numpy as np
from scipy.special import expit, softmax


class _Numpy:
    # All operations are eager. The reference runner's mx.eval synchronizations
    # don't require additional work when the preceding ops were already executed.
    @staticmethod
    def eval(*arrays):
        return None

    @staticmethod
    def rsqrt(x):
        return np.reciprocal(np.sqrt(x))

    @staticmethod
    def where(mask, a, b):
        # MLX single-precision scalar defaults. NumPy otherwise promotes the
        # floating scalar attention mask to double including downstream ops.
        if isinstance(a, float) and isinstance(b, float):
            return np.where(mask, np.float32(a), np.float32(b))
        return np.where(mask, a, b)

    sigmoid = staticmethod(expit)
    softmax = staticmethod(softmax)
    array = staticmethod(np.asarray)

    def __getattr__(self, name):
        return getattr(np, name)


_numpy = _Numpy()
_current = ContextVar("rank_ops")


@contextmanager
def bind(xp):
    token = _current.set(_numpy if xp is np else xp)
    try:
        yield
    finally:
        _current.reset(token)


class _Dispatch:
    def __getattr__(self, name):
        return getattr(_current.get(), name)


mx = _Dispatch()
