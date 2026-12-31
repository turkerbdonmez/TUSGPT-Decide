"""Offline Reranker precision, backend and optional worker integration tests."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import call, patch

import gguf
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "engine"), str(ROOT)]
import api
import encoder
from catalog import MODELS

Q = gguf.GGMLQuantizationType
KEYS = {"reranker": "BF16", "reranker_q8": "Q8_0", "reranker_q6": "Q6_K",
        "reranker_q4": "Q4_K_M"}


def _matrix(kind):
    # Only synthetic rows. Give floating-point block scales finite values.
    block, stride = gguf.GGML_QUANT_SIZES[kind]
    rng = np.random.default_rng(42)
    raw = rng.integers(0, 256, (8, 512 // block, stride), dtype=np.uint8)
    for offset in {Q.Q4_K: [0, 2], Q.Q6_K: [208], Q.Q8_0: [0]}[kind]:
        raw[..., offset:offset+2] = np.array([.03125], dtype="<f2").view(np.uint8)
    return SimpleNamespace(tensor_type=kind, shape=(512, 8), data=raw.reshape(8, -1))


class RerankerPrecisionTests(unittest.TestCase):
    def test_default_limit_includes_bos_and_keeps_gguf_independent(self):
        self.assertEqual(api.MAX_TOKENS, 2048)
        self.assertLessEqual(api.MAX_TOKENS, encoder.MAX_LENGTH)
        for key, model in MODELS.items():
            self.assertEqual(model.limit, api.MAX_TOKENS if key in KEYS else 8192)

    def test_identifies_every_supported_digest_and_rejects_cross_selection(self):
        self.assertEqual({k: m.precision for k, m in MODELS.items() if m.kind == "reranker"}, KEYS)
        for key, model in MODELS.items():
            for size, digest in model.identities:
                with self.subTest(key=key):
                    if key in KEYS:
                        self.assertEqual(api._match(size, digest), key)
                        self.assertEqual(api._match(size, digest, key), key)
                    else:
                        with self.assertRaises(ValueError):
                            api._match(size, digest)
                    for other in KEYS.keys() - {key}:
                        with self.assertRaises(ValueError):
                            api._match(size, digest, other)
                    with self.assertRaises(ValueError):
                        api._match(size + 1, digest)
                    with self.assertRaises(ValueError):
                        api._match(size, "0"*64)

    def test_dense_and_selected_rows_match_reference_including_mixed_k(self):
        for precision, kind in (("Q4_K_M", Q.Q4_K), ("Q4_K_M", Q.Q6_K),
                                ("Q6_K", Q.Q6_K), ("Q8_0", Q.Q8_0)):
            with self.subTest(precision=precision, kind=kind):
                tensor = _matrix(kind)
                reference = gguf.dequantize(tensor.data, kind).astype(np.float16)
                matrix = api._encoder_weight(tensor, precision)
                self.assertFalse(matrix.raw.flags.writeable)
                self.assertIs(encoder._weight(matrix, np, (8, 512), "weight"), matrix)
                # The CPU path and the ONNX DirectML adapter read this representation.
                np.testing.assert_array_equal(encoder._to_fp32(matrix), reference.astype(np.float32))
                ids = np.array([[4, 0, 4], [2, 4, 0]])
                with patch.object(gguf, "dequantize", wraps=gguf.dequantize) as decode:
                    np.testing.assert_array_equal(matrix[ids], reference[ids])
                    self.assertEqual(decode.call_args.args[0].shape[0], 3)
                np.testing.assert_array_equal(matrix[ids[0]], reference[ids[0]])
                # Metal stages matrices in FP16 and leaves embeddings packed.
                adapter = SimpleNamespace(array=np.array, eval=lambda x: None)
                self.assertIs(encoder._weight(matrix, adapter, (8, 512), "embed_tokens.weight"), matrix)
                decoded = encoder._weight(matrix, adapter, (8, 512), "weight")
                self.assertEqual(decoded.dtype, np.float16)
                np.testing.assert_array_equal(decoded, reference)

    def test_malformed_or_mislabelled_weights_are_rejected(self):
        for precision in ("BF16", "Q8_0", "Q6_K"):
            with self.assertRaises(ValueError):
                api._encoder_weight(_matrix(Q.Q4_K), precision)
        matrix = encoder.PackedMatrix(_matrix(Q.Q8_0))
        for index in (-1, 8):
            with self.assertRaises(ValueError):
                matrix[np.array([index])]
        tensor = _matrix(Q.Q6_K)
        tensor.data = tensor.data[:, :-1].copy()
        with self.assertRaises(ValueError):
            encoder.PackedMatrix(tensor)
        with self.assertRaises(ValueError):
            encoder._weight(matrix, np, (512, 8), "weight")

    def test_normalization_is_fp32_for_quants(self):
        norm = SimpleNamespace(shape=(32,), tensor_type=Q.F32, data=np.ones(32, np.float32))
        for precision in ("Q8_0", "Q6_K", "Q4_K_M"):
            self.assertIs(api._encoder_weight(norm, precision), norm.data)
        with self.assertRaises(ValueError):
            api._encoder_weight(norm, "BF16")
        norm.tensor_type = Q.BF16
        norm.data = np.ones(32, np.uint16)
        self.assertEqual(api._encoder_weight(norm, "BF16").dtype, np.uint16)
        with self.assertRaises(ValueError):
            api._encoder_weight(norm, "Q8_0")

    def test_no_metal_device_loads_cpu_without_importing_mlx(self):
        with patch.object(encoder, "_metal_available", return_value=False):
            self.assertIs(encoder._backend("auto"), np)
            with self.assertRaises(RuntimeError):
                encoder._backend("mlx")

    def test_auto_gpu_load_failure_retries_cpu_but_explicit_gpu_does_not(self):
        with patch.object(api, "_select", return_value="mlx"), \
                patch.object(api, "_Model", side_effect=[RuntimeError("device"), "ok"]) as loader:
            self.assertEqual(api.load("test", expected_key="reranker_q6"), "ok")
            self.assertEqual(loader.call_args_list, [call("test", "mlx", "reranker_q6"),
                                                      call("test", "numpy", "reranker_q6")])
        with patch.object(api, "_select", return_value="mlx"), \
                patch.object(api, "_Model", side_effect=RuntimeError("device")) as loader:
            with self.assertRaises(RuntimeError):
                api.load("test", backend="mlx")
            self.assertEqual(loader.call_count, 1)


class RerankerWorkerTests(unittest.TestCase):
    def check_worker(self, key):
        # Point TUSGPT_TEST_RERANKER_DIR to canonical filenames, or set
        # TUSGPT_TEST_RERANKER_Q8 etc. to individual release or compatible files.
        given = os.getenv("TUSGPT_TEST_" + key.upper())
        base = os.getenv("TUSGPT_TEST_RERANKER_DIR")
        if not given and not base:
            self.skipTest("Provide a local Reranker test file or model directory")
        path = Path(given) if given else Path(base) / MODELS[key].name
        text = "Yüzme sonrasında sağ kulak ağrısı ve akıntı gelişti."
        rows = [{"action": "count", "text": text, "serial": 7},
                {"action": "rank", "text": "ve" + " ve"*2046},
                {"action": "rank", "text": "ve" + " ve"*2047},
                {"action": "rank", "text": text},
                {"action": "exit"}]
        data = "".join(json.dumps(row) + "\n" for row in rows)
        proc = subprocess.run([sys.executable, "-IB", str(ROOT / "app.py"), "--worker",
                               str(path.resolve()), "cpu", key], input=data, capture_output=True,
                              encoding="utf-8", timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        received = [json.loads(line[4:]) for line in proc.stdout.splitlines() if line.startswith("TD1 ")]
        self.assertEqual([row["type"] for row in received], ["ready", "count", "result", "invalid", "result"])
        self.assertEqual(received[0]["model_key"], key)
        self.assertEqual(received[1]["n"], 11)
        self.assertEqual(received[2]["tokens"], 2048)
        self.assertEqual(len({r["code"] for r in received[2]["rows"]}), 10)
        self.assertIn("2049", received[3]["message"])
        self.assertIn("2048", received[3]["message"])
        result = received[-1]
        self.assertEqual(result["model_key"], key)
        self.assertEqual(result["backend"], "numpy")
        self.assertEqual(len(result["rows"]), 10)
        self.assertEqual(len({r["code"] for r in result["rows"] if r["title"]}), 10)
        self.assertTrue(result["atlas"])

    def test_bf16(self):
        self.check_worker("reranker")

    def test_q8(self):
        self.check_worker("reranker_q8")

    def test_q6(self):
        self.check_worker("reranker_q6")

    def test_q4(self):
        self.check_worker("reranker_q4")


if __name__ == "__main__":
    unittest.main()
