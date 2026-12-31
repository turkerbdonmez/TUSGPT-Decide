"""Check the frozen numerical backend without loading cases or model data."""
import json
import platform


def run():
    try:
        from encoder import _metal_available
        if platform.machine() != "arm64" or not _metal_available():
            import numpy as np
            result = dict(backend="cpu", available=False, gpu=False, sample=int(np.arange(10).sum()))
        else:
            import mlx.core as mx
            result = dict(backend="mlx", available=mx.metal.is_available(),
                          gpu=mx.default_device() == mx.gpu, sample=mx.sum(mx.arange(10)).item())
    except Exception as exc:
        result = dict(error=repr(exc))
    print(json.dumps(result), flush=True)
    return int(result.get("sample") != 45)
