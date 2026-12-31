"""In-memory DirectML transformer adapter. Ranking and pooling stay local on CPU.

One session per block avoids a multi-gigabyte protobuf. The ONNX template
contains only dimensions and operations. The verified GGUF supplies all weights
in memory. No query, profile, compiled model or converted file is written.
"""
from __future__ import annotations

import os
from types import MethodType
import numpy as np

from catalog import RERANKER_MAX_TOKENS

if __package__:
    from . import encoder as base
else:
    import encoder as base


_DML = "DmlExecutionProvider"
_CPU = "CPUExecutionProvider"
_DLL_HANDLES = None


def _graph(config):
    """Opset 17, one unpadded sequence. No causal mask or KV cache."""
    from onnx import helper, numpy_helper, TensorProto

    nodes, initializers, names = [], [], []
    sizes = dict(base._shapes(config))
    d = config["hidden_size"]
    head = config["head_dim"]
    heads = config["num_attention_heads"]
    kv = config["num_key_value_heads"]

    def op(kind, *args, n=1, **attrs):
        out = [f"t{len(nodes)}_{i}" for i in range(n)]
        nodes.append(helper.make_node(kind, list(args), out, **attrs))
        return out[0] if n == 1 else out

    def const(value, dtype=np.int64):
        name = f"c{len(initializers)}"
        initializers.append(numpy_helper.from_array(np.asarray(value, dtype=dtype), name))
        return name

    def weight(name):
        name += ".weight"
        # Matrix data are transposed on the host once at session construction.
        spec = TensorProto(name=name, data_type=TensorProto.FLOAT,
                           dims=sizes["layers.0." + name][::-1],
                           data_location=TensorProto.EXTERNAL)
        spec.external_data.add(key="location", value="in-memory")
        initializers.append(spec)
        names.append(name)
        return name

    def linear(x, name):
        return op("MatMul", x, weight(name))

    def rms(x, name):
        sq = op("ReduceMean", op("Mul", x, x), axes=[-1], keepdims=1)
        denom = op("Sqrt", op("Add", sq, const(config["rms_norm_eps"], np.float32)))
        return op("Mul", op("Div", x, denom), weight(name))

    def project(name, count, rotate):
        x = linear(att, "self_attn." + name + "_proj")
        x = op("Reshape", x, const([0, count, head]))
        if rotate:
            a, b = op("Split", x, axis=2, n=2)
            rotated = op("Concat", op("Neg", b), a, axis=2)
            x = op("Add", op("Mul", x, "cos"), op("Mul", rotated, "sin"))
        return op("Transpose", x, perm=[1, 0, 2])

    att = rms("hidden", "input_layernorm")
    q = project("q", heads, True)
    k = project("k", kv, True)
    v = project("v", kv, False)
    q = op("Reshape", q, const([kv, heads // kv, -1, head]))
    k = op("Unsqueeze", op("Transpose", k, perm=[0, 2, 1]), const([1]))
    v = op("Unsqueeze", v, const([1]))
    logits = op("Mul", op("MatMul", q, k), const(head ** -.5, np.float32))
    context = op("MatMul", op("Softmax", logits, axis=-1), v)
    context = op("Transpose", context, perm=[2, 0, 1, 3])
    context = op("Reshape", context, const([-1, d]))
    residual = op("Add", "hidden", linear(context, "self_attn.o_proj"))
    x = rms(residual, "post_attention_layernorm")
    gate = linear(x, "mlp.gate_proj")
    up = linear(x, "mlp.up_proj")
    activated = op("Mul", op("Mul", gate, op("Sigmoid", gate)), up)
    y = op("Add", residual, linear(activated, "mlp.down_proj"))

    def info(name, dims):
        return helper.make_tensor_value_info(name, TensorProto.FLOAT, dims)

    pos = ["length", 1, head]
    inputs = [info("hidden", ["length", d]), info("cos", pos), info("sin", pos)]
    graph = helper.make_graph(nodes, "BilgeBlock", inputs, [info(y, ["length", d])], initializers)
    model = helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)], ir_version=9)
    return model.SerializeToString(), names


def _session(rt, model, names, weights, index, device_id):
    opts = rt.SessionOptions()
    opts.execution_mode = rt.ExecutionMode.ORT_SEQUENTIAL
    opts.enable_mem_pattern = False
    opts.enable_profiling = False
    opts.log_severity_level = 3
    opts.intra_op_num_threads = 1
    opts.inter_op_num_threads = 1
    opts.graph_optimization_level = rt.GraphOptimizationLevel.ORT_ENABLE_BASIC
    if device_id is None:  # Regression tests exercise this same graph without a GPU.
        providers = [_CPU]
    else:
        opts.add_session_config_entry("session.disable_cpu_ep_fallback", "1")
        providers = [(_DML, {"device_id": str(device_id)})]
    arrays = []
    for name in names:
        matrix = base._to_fp32(weights[f"layers.{index}.{name}"])
        arrays.append(rt.OrtValue.ortvalue_from_numpy(np.ascontiguousarray(matrix.T)))
    opts.add_external_initializers(names, arrays)
    session = rt.InferenceSession(model, sess_options=opts, providers=providers)
    session.disable_fallback()
    if device_id is not None and session.get_providers()[0] != _DML:
        raise RuntimeError("DirectML oturumu doğrulanamadı.")
    return session


def _preload():
    """Prefer the runtime's packaged DirectML DLL over a system copy."""
    global _DLL_HANDLES
    if os.name != "nt" or _DLL_HANDLES is not None:
        return
    import ctypes
    import importlib.util
    from pathlib import Path
    spec = importlib.util.find_spec("onnxruntime")
    if spec is None or not spec.origin:
        raise ImportError("ONNX Runtime bulunamadı.")
    directory = Path(spec.origin).resolve().parent / "capi"
    handle = os.add_dll_directory(str(directory))
    try:
        dll = ctypes.WinDLL(str(directory / "DirectML.dll"))
    except BaseException:
        handle.close()
        raise
    _DLL_HANDLES = handle, dll


def _sessions(source, device_id):
    if device_id is not None:
        _preload()
    import onnxruntime as rt
    rt.disable_telemetry_events()
    if device_id is not None and _DML not in rt.get_available_providers():
        raise RuntimeError("DirectML bu sistemde kullanılamıyor.")
    model, names = _graph(source.config)
    return [_session(rt, model, names, source.w, j, device_id)
            for j in range(source.config["num_hidden_layers"])]


def _forward(source, sessions, ids, with_hidden):
    if len(ids) != 1:
        raise ValueError("DirectML tek olgu bekliyor.")
    tokens, _ = base._batch(ids, source.config["vocab_size"])
    if tokens.shape[1] > RERANKER_MAX_TOKENS:
        raise ValueError(f"Girdi {RERANKER_MAX_TOKENS} token sınırını aşıyor.")
    hidden = base._to_fp32(source.w["embed_tokens.weight"][tokens[0]])
    angles = np.arange(len(hidden), dtype=np.float32)[:, None] * source.freq[None, :]
    angles = np.concatenate([angles, angles], axis=-1)[:, None, :]
    values = {"cos": np.cos(angles), "sin": np.sin(angles)}
    for session in sessions:
        values["hidden"] = hidden
        hidden, = session.run(None, values)
    hidden = hidden[None]
    scale = np.sqrt(np.mean(hidden * hidden, axis=-1, keepdims=True) + source.config["rms_norm_eps"])
    h = hidden / scale * base._to_fp32(source.w["norm.weight"])
    x = h.mean(axis=1)
    vector = x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-12)
    if not np.isfinite(h).all() or not np.isfinite(vector).all():
        raise ArithmeticError("Geçersiz DirectML sonucu.")
    return (vector, h) if with_hidden else vector


def _encode(self, ids, with_hidden=False):
    return _forward(self, self._gpu_sessions, ids, with_hidden)


def _check(source, sessions):
    # Fixed synthetic tokens only. Compare token states and pooled output before
    # changing the active backend. No patient input enters the self-test.
    ids = [[base.BOS, 614, 1123, 3512, 982, 375, 281, 3090]]
    ref = source.encode(ids, with_hidden=True)
    got = _forward(source, sessions, ids, True)
    for a, b in zip(ref, got):
        err = np.linalg.norm(a - b) / max(float(np.linalg.norm(a)), 1e-10)
        if not np.isfinite(err) or err > .005:
            raise ArithmeticError("GPU doğrulaması başarısız oldu.")


def enable(encoder, device_id=0):
    """Attach only after a successful device probe. Leave the NumPy ops binding."""
    if type(device_id) is not int or device_id < 0:
        raise ValueError("Geçersiz ekran kartı seçimi.")
    if encoder.xp is not np or encoder.backend != "numpy" or "encode" in vars(encoder):
        raise ValueError("DirectML için temiz bir CPU kodlayıcısı gerekiyor.")
    sessions = _sessions(encoder, device_id)
    _check(encoder, sessions)
    encoder._gpu_sessions = sessions
    encoder.encode = MethodType(_encode, encoder)
    encoder.backend = "directml"
    return encoder


def disable(encoder):
    """Restore the original CPU method and release the GPU sessions."""
    if hasattr(encoder, "_gpu_sessions"):
        del encoder.encode
        del encoder._gpu_sessions
        encoder.backend = "numpy"
    return encoder
