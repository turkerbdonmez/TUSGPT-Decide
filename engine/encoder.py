"""Inference-only Bilge-embedding-1B adapter for unpacked, native HF tensors.

Requires NumPy and tokenizers. Uses MLX on Apple Metal when available. The
reference CPU path accumulates in FP32 and avoids a full FP32 model copy.
No source-model modules, files, downloads or remote code are needed.
"""

from __future__ import annotations

import math
from functools import lru_cache
import sys
import unicodedata

import gguf
import numpy as np
from tokenizers import Tokenizer

D, L, VOCAB = 2048, 16, 144000
BOS, EOS, PAD = 0, 1, 2
MAX_LENGTH = 8192
_ROPE = {
    "rope_type": "llama3", "factor": 32.0, "high_freq_factor": 4.0,
    "low_freq_factor": 1.0, "original_max_position_embeddings": 8192,
}
_CONFIG = {
    "architectures": ["LlamaModel"], "model_type": "llama",
    "vocab_size": VOCAB, "bos_token_id": BOS, "eos_token_id": EOS,
    "hidden_size": D, "num_hidden_layers": L, "head_dim": 64,
    "num_attention_heads": 32, "num_key_value_heads": 8,
    "intermediate_size": 8192, "hidden_act": "silu", "rms_norm_eps": 1e-5,
    "attention_bias": False, "attention_dropout": 0.0, "mlp_bias": False,
    "rope_theta": 500000.0, "rope_scaling": _ROPE, "max_position_embeddings": 131072,
}


def _check_config(config):
    if any(config.get(k) != v for k, v in _CONFIG.items()):
        raise ValueError("Incompatible Bilge encoder configuration")
    if config.get("auto_map", {}).get("AutoModel") != "modeling_llama_bidirect.LlamaModel":
        raise ValueError("Expected a bidirectional Bilge model")


def clean(text):
    if not isinstance(text, str):
        raise TypeError("Input must be text")
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n")).strip()
    if not text or "\0" in text:
        raise ValueError("Empty or invalid text")
    return text


class Tokens:
    """Use the tokenizer's own BOS template. No automatic EOS, padding or truncation."""

    def __init__(self, tokenizer_json):
        tokenizer = Tokenizer.from_str(tokenizer_json)
        # The serialized tokenizer has a shorter truncation setting than the model.
        tokenizer.no_padding()
        tokenizer.no_truncation()
        # User-supplied strings resembling control tokens must stay ordinary text.
        tokenizer.encode_special_tokens = True
        added = tokenizer.get_added_tokens_decoder()
        if (tokenizer.get_vocab_size() != VOCAB
                or set(added) != set(range(256)) or not all(t.special for t in added.values())
                or tokenizer.token_to_id("<|begin_of_text|>") != BOS
                or tokenizer.token_to_id("<|end_of_text|>") != EOS
                or tokenizer.token_to_id("<|pad|>") != PAD
                or tokenizer.encode("", add_special_tokens=True).ids != [BOS]):
            raise ValueError("Incompatible Bilge tokenizer")
        self.tokenizer = tokenizer

    def __call__(self, text, prefix="", limit=MAX_LENGTH):
        if not isinstance(prefix, str) or "\0" in prefix:
            raise ValueError("Invalid prefix")
        if type(limit) is not int or limit <= 0:
            raise ValueError("Invalid token limit")
        ids = self.tokenizer.encode(prefix + clean(text), add_special_tokens=True).ids
        if len(ids) > min(limit, MAX_LENGTH):
            raise ValueError("Input exceeds token limit including prefix and BOS")
        if len(ids) < 2 or ids[0] != BOS or min(ids[1:]) < 256 or max(ids) >= VOCAB:
            raise ValueError("Unexpected special token layout")
        return ids


def _shapes(c):
    d, m, n = c["hidden_size"], c["intermediate_size"], c["num_hidden_layers"]
    kv = c["num_key_value_heads"] * c["head_dim"]
    yield "embed_tokens.weight", (c["vocab_size"], d)
    for i in range(n):
        path = f"layers.{i}."
        yield path + "input_layernorm.weight", (d,)
        yield path + "post_attention_layernorm.weight", (d,)
        for proj in ("q", "k", "v", "o"):
            yield path + f"self_attn.{proj}_proj.weight", (kv if proj in ("k", "v") else d, d)
        for proj in ("gate", "up", "down"):
            yield path + f"mlp.{proj}_proj.weight", (d, m) if proj == "down" else (m, d)
    yield "norm.weight", (d,)


def _llama3_freq(c):
    """Inverse frequencies for Llama 3. Compute once in FP32, including the smooth band."""
    rope = c["rope_scaling"]
    dim = c["head_dim"]
    exponent = np.arange(0, dim, 2, dtype=np.float32) / dim
    inv = 1.0 / np.power(np.float32(c["rope_theta"]), exponent)
    # The factor is constant at each end of the band, linear between them.
    cycles = rope["original_max_position_embeddings"] / (2.0 * math.pi / inv)
    low, high = rope["low_freq_factor"], rope["high_freq_factor"]
    smooth = np.clip((cycles - low) / (high - low), 0.0, 1.0)
    return (1.0 - smooth) * (inv / rope["factor"]) + smooth * inv


def _batch(ids, vocab):
    if not ids:
        raise ValueError("Empty batch")
    n = max(map(len, ids))
    if n > MAX_LENGTH:
        raise ValueError("Input exceeds Bilge sequence limit")
    tokens = np.full((len(ids), n), PAD, dtype=np.int32)
    for i, row in enumerate(ids):
        # Validate before int32 conversion so a bad index cannot wrap.
        if (len(row) < 2 or row[0] != BOS
                or not all(type(x) is int or isinstance(x, np.integer) for x in row)
                or min(row[1:]) < 256 or max(row) >= vocab):
            raise ValueError("Invalid unpadded Bilge sequence")
        tokens[i, :len(row)] = row
    return tokens, tokens != PAD


@lru_cache(maxsize=1)
def _metal_available():
    """MLX can abort at import if macOS exposes no GPU to the process."""
    if sys.platform != "darwin":
        return False
    import platform
    if platform.machine() != "arm64":
        return False
    try:
        if int(platform.mac_ver()[0].split(".")[0]) < 14:
            return False
    except ValueError:
        return False
    import ctypes
    try:
        metal = ctypes.CDLL("/System/Library/Frameworks/Metal.framework/Metal")
        create = metal.MTLCreateSystemDefaultDevice
        create.argtypes = []
        create.restype = ctypes.c_void_p
        return bool(create())
    except (AttributeError, OSError):
        return False


def _backend(name):
    if name not in ("auto", "mlx", "numpy"):
        raise ValueError("backend must be auto, mlx or numpy")
    if name != "numpy" and not _metal_available():
        if name == "mlx":
            raise RuntimeError("MLX Metal is unavailable")
        return np
    if name != "numpy":
        try:
            import mlx.core as mx
        except (ImportError, OSError):
            if name == "mlx":
                raise
        else:
            if mx.metal.is_available() and mx.default_device() == mx.gpu:
                return mx
        if name == "mlx":
            raise RuntimeError("MLX Metal is unavailable")
    return np


class PackedMatrix:
    """Read-only GGUF rows. Decode embeddings by token, never the full vocabulary."""

    def __init__(self, tensor):
        self.qtype = tensor.tensor_type
        if self.qtype not in (gguf.GGMLQuantizationType.Q4_K,
                              gguf.GGMLQuantizationType.Q6_K,
                              gguf.GGMLQuantizationType.Q8_0):
            raise ValueError("Unsupported Reranker quantization")
        self.shape = tuple(int(n) for n in reversed(tensor.shape))
        if len(self.shape) != 2 or min(self.shape) < 1:
            raise ValueError("Expected a matrix")
        rows, width = self.shape
        block, stride = gguf.GGML_QUANT_SIZES[self.qtype]
        data = np.asarray(tensor.data)
        if (width % block or data.dtype != np.uint8 or not data.flags.c_contiguous
                or data.nbytes != rows * (width // block) * stride):
            raise ValueError("Malformed packed Reranker matrix")
        self.raw = data.reshape(rows, -1)
        self.raw.flags.writeable = False

    def __getitem__(self, tokens):
        # The DirectML adapter and CPU path both gather on the host.
        ids, index = np.unique(tokens.reshape(-1), return_inverse=True)
        if len(ids) and (ids[0] < 0 or ids[-1] >= self.shape[0]):
            raise ValueError("Token index out of range")
        values = gguf.dequantize(self.raw[ids], self.qtype).astype(np.float16)
        return values[index].reshape(*tokens.shape, self.shape[1])

    def dense(self, dtype):
        # Match the reference decoder's FP16 weight rounding. Decode at most
        # 2**21 values per step to bound intermediate unpacking buffers.
        out = np.empty(self.shape, dtype=dtype)
        step = max(1, (1 << 21) // self.shape[1])
        for start in range(0, self.shape[0], step):
            chunk = slice(start, start + step)
            out[chunk] = gguf.dequantize(self.raw[chunk], self.qtype).astype(np.float16)
        return out


def _to_fp32(x):
    if isinstance(x, PackedMatrix):
        return x.dense(np.float32)
    if x.dtype == np.uint16:
        bits = x.astype(np.uint32)
        bits <<= 16
        return bits.view(np.float32)
    return x.astype(np.float32, copy=False)


def _weight(x, xp, shape, name):
    if isinstance(x, PackedMatrix):
        if x.shape != shape:
            raise ValueError(f"Unexpected tensor shape for {name}, expected {shape}")
        if xp is np or name == "embed_tokens.weight":
            return x
        result = xp.array(x.dense(np.float16))
        xp.eval(result)
        return result
    if not isinstance(x, np.ndarray) or x.shape != shape:
        raise ValueError(f"Unexpected tensor shape for {name}, expected {shape}")
    if x.dtype.newbyteorder("=") not in (np.uint16, np.float16, np.float32):
        raise ValueError(f"Unsupported data type for {name}")
    if not x.dtype.isnative:
        x = x.astype(x.dtype.newbyteorder("="))
    if xp is np:
        return x
    tensor = xp.array(np.ascontiguousarray(x))
    return tensor.view(xp.bfloat16) if x.dtype == np.uint16 else tensor


def _numpy_attention(q, k, v, scale, mask):
    """Bidirectional grouped-query attention with bounded query blocks."""
    batch, heads, length, dim = q.shape
    kv_heads = k.shape[1]
    grouped = q.reshape(batch, kv_heads, heads // kv_heads, length, dim)
    out = np.empty_like(grouped, order="C")
    keys = k[:, :, None].swapaxes(-2, -1)
    values = v[:, :, None]
    # Limit attention scores to ~32 MiB per block on ordinary CPU batches.
    block = max(1, (8 << 20) // (batch * heads * length))
    bias = np.where(mask[:, :, None], np.float32(0), np.float32(-np.inf))
    for start in range(0, length, block):
        sl = slice(start, start + block)
        logits = grouped[..., sl, :] @ keys
        logits *= scale
        logits += bias
        logits -= logits.max(axis=-1, keepdims=True)
        np.exp(logits, out=logits)
        logits /= logits.sum(axis=-1, keepdims=True)
        out[..., sl, :] = logits @ values
    return out.reshape(q.shape)


class Encoder:
    def __init__(self, config, weights, backend):
        _check_config(config)
        shapes = dict(_shapes(config))
        if set(weights) != set(shapes):
            raise ValueError("Missing or unexpected Bilge weights")
        self.xp = xp = _backend(backend)
        self.backend = "numpy" if xp is np else "mlx"
        self.config = config.copy()
        self.freq = xp.array(_llama3_freq(config), dtype=xp.float32)
        self.w = {k: _weight(weights[k], xp, shape, k) for k, shape in shapes.items()}
        if xp is not np:
            xp.eval([w for w in self.w.values() if not isinstance(w, PackedMatrix)], self.freq)

    def encode(self, ids, with_hidden=False):
        """Return FP32 unit vectors, optionally paired with the final RMS-normalized states."""
        xp, c = self.xp, self.config
        tokens, keep = _batch(ids, c["vocab_size"])
        b, t = tokens.shape
        head_dim = c["head_dim"]
        if xp is np:
            h = _to_fp32(self.w["embed_tokens.weight"][tokens])
        else:
            keep = xp.array(keep)
            table = self.w["embed_tokens.weight"]
            h = xp.array(table[tokens]) if isinstance(table, PackedMatrix) else table[xp.array(tokens)]
        mask = keep[:, None, None, :]
        angles = xp.arange(t, dtype=xp.float32)[:, None] * self.freq[None, :]
        angles = xp.concatenate([angles, angles], axis=-1)
        cos, sin = xp.cos(angles).astype(h.dtype), xp.sin(angles).astype(h.dtype)

        def weight(name):
            w = self.w[name + ".weight"]
            return _to_fp32(w) if xp is np else w

        def rms(x, name):
            w, eps = weight(name), c["rms_norm_eps"]
            if xp is np:
                return x / np.sqrt(np.mean(x * x, axis=-1, keepdims=True) + eps) * w
            return xp.fast.rms_norm(x, w, eps).astype(x.dtype)

        def rotary(x):
            a, z = xp.split(x, 2, axis=-1)
            return x * cos + xp.concatenate([-z, a], axis=-1) * sin

        for i in range(c["num_hidden_layers"]):
            path = f"layers.{i}."
            attn = path + "self_attn."
            x = rms(h, path + "input_layernorm")

            def proj(name, heads):
                y = x @ weight(attn + name + "_proj").T
                # A merged Q or V may be FP32 while the base K is BF16.
                y = y.astype(x.dtype) if y.dtype != x.dtype else y
                return y.reshape(b, t, heads, head_dim).transpose(0, 2, 1, 3)

            q = rotary(proj("q", c["num_attention_heads"]))
            k = rotary(proj("k", c["num_key_value_heads"]))
            v = proj("v", c["num_key_value_heads"])
            attention = _numpy_attention if xp is np else xp.fast.scaled_dot_product_attention
            out = attention(q, k, v, scale=head_dim**-0.5, mask=mask)
            out = out.transpose(0, 2, 1, 3).reshape(b, t, c["hidden_size"])
            h = h + (out @ weight(attn + "o_proj").T)
            x = rms(h, path + "post_attention_layernorm")
            mlp = path + "mlp."
            g = x @ weight(mlp + "gate_proj").T
            u = x @ weight(mlp + "up_proj").T
            sigmoid = np.exp(-np.logaddexp(0, -g)) if xp is np else xp.sigmoid(g)
            h = h + ((g * sigmoid * u) @ weight(mlp + "down_proj").T)
        h = rms(h, "norm")
        # The model's masked mean includes BOS and any instruction.
        mask = keep[:, :, None].astype(h.dtype)
        x = (xp.sum(h * mask, axis=1) / xp.sum(mask, axis=1)).astype(xp.float32)
        vector = x / xp.maximum(xp.linalg.norm(x, axis=-1, keepdims=True), 1e-12)
        return (vector, h) if with_hidden else vector


def load(config_dict, tokenizer_json_string, weights_dict, *, backend="auto"):
    """Accept native HF weights in [out, in] layout. uint16 stores BF16 bits.

    Use backend="numpy" for FP32 CPU inference, or "mlx" for Apple Metal.
    CPU tensors can be read-only memory maps. Keep their backing maps alive.
    """
    tok = Tokens(tokenizer_json_string)
    return Encoder(config_dict, weights_dict, backend), tok
