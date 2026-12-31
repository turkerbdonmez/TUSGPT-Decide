"""In-memory ONNX and fallback checks. Real-model tests require opt-in."""
import importlib.util
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "engine"), str(ROOT)]
import directml

MODEL = os.environ.get("TUSGPT_TEST_RERANKER")
HAS_ONNX = bool(importlib.util.find_spec("onnx") and importlib.util.find_spec("onnxruntime"))


class _Encoder:
    xp = np
    backend = "numpy"

    def encode(self, ids, with_hidden=False):
        return ids


class AdapterTests(unittest.TestCase):
    def test_sequence_limit_before_directml_layers(self):
        # Exercise the real adapter's input path without GPU or model files.
        item = _Encoder()
        item.config = {"vocab_size": 300, "rms_norm_eps": 1e-5}
        item.freq = np.ones(1, dtype=np.float32)
        item.w = {"embed_tokens.weight": np.ones((300, 2), dtype=np.float32),
                  "norm.weight": np.ones(2, dtype=np.float32)}
        ids = [directml.base.BOS] + [256] * 2047
        _, h = directml._forward(item, [], [ids], True)
        self.assertEqual(h.shape, (1, 2048, 2))
        with self.assertRaisesRegex(ValueError, "2048"):
            directml._forward(item, [], [ids + [256]], True)

    def test_invalid_adapter(self):
        item = _Encoder()
        for value in (-1, False, "0", None):
            with self.assertRaises(ValueError):
                directml.enable(item, value)
        self.assertEqual(vars(item), {})

    def test_unavailable_provider(self):
        item = _Encoder()
        with patch.object(directml, "_sessions", side_effect=RuntimeError("missing")):
            with self.assertRaises(RuntimeError):
                directml.enable(item, 0)
        self.assertEqual(vars(item), {})
        self.assertEqual(item.encode([[42]]), [[42]])

    def test_probe_mismatch_does_not_modify_session(self):
        item = _Encoder()
        with patch.object(directml, "_sessions", return_value=[]), \
                patch.object(directml, "_check", side_effect=ArithmeticError("mismatch")):
            with self.assertRaises(ArithmeticError):
                directml.enable(item)
        self.assertEqual(vars(item), {})

    def test_restore_after_failed_call(self):
        item = _Encoder()
        with patch.object(directml, "_sessions", return_value=[]), \
                patch.object(directml, "_check"), \
                patch.object(directml, "_forward", side_effect=RuntimeError("device lost")):
            self.assertIs(item, directml.enable(item))
            self.assertIs(item.xp, np)
            with self.assertRaises(RuntimeError):
                item.encode([[42]])
        directml.disable(item)
        directml.disable(item)
        self.assertEqual(item.backend, "numpy")
        self.assertEqual(item.encode([[42]]), [[42]])
        self.assertFalse(hasattr(item, "_gpu_sessions"))

    @unittest.skipUnless(HAS_ONNX, "ONNX dependencies are optional on this platform")
    def test_graph_contains_no_weights(self):
        import onnx
        graph, names = directml._graph(directml.base._CONFIG)
        self.assertLess(len(graph), 16384)
        model = onnx.load_from_string(graph)
        self.assertEqual(model.ir_version, 9)
        self.assertEqual(model.opset_import[0].version, 17)
        refs = [x for x in model.graph.initializer
                if x.data_location == onnx.TensorProto.EXTERNAL]
        self.assertEqual(names, [x.name for x in refs])
        self.assertEqual(len(refs), 9)
        self.assertFalse(any(x.raw_data for x in refs))

    @unittest.skipUnless(MODEL and HAS_ONNX, "set TUSGPT_TEST_RERANKER for local integration")
    def test_real_model(self):
        import api
        from types import MethodType
        # Optional actual GPU run on Windows. Otherwise use the portable CPU
        # execution provider solely as a reference for this same ONNX graph.
        use_device = os.environ.get("TUSGPT_TEST_DIRECTML") == "1"
        model = api.load(MODEL, "cpu")
        item = model.encoder
        queries = ["Burunda akıntı ve hapşırma başladı.", "Kaşıntı.",
                   "Yolculuk sonrasında bel ağrısı arttı. Gece ateş veya öksürük olmadı."]
        inputs = [[model.tokenize(q)] for q in queries]
        references = [item.encode(ids, with_hidden=True) for ids in inputs]
        rankings = [api.infer(model, text)["rows"] for text in queries]
        if use_device:
            directml.enable(item, int(os.environ.get("TUSGPT_TEST_ADAPTER", "0")))
        else:
            sessions = directml._sessions(item, None)
            directml._check(item, sessions)
            item._gpu_sessions = sessions
            item.encode = MethodType(directml._encode, item)
        try:
            for ids, expected, text, baseline in zip(inputs, references, queries, rankings):
                got = item.encode(ids, with_hidden=True)
                for a, b in zip(expected, got):
                    self.assertTrue(np.isfinite(b).all())
                    self.assertEqual(a.shape, b.shape)
                    self.assertLess(np.linalg.norm(a - b) / np.linalg.norm(a),
                                    .005 if use_device else .0001)
                self.assertEqual(api.infer(model, text)["rows"], baseline)
        finally:
            directml.disable(item)
        self.assertEqual(item.backend, "numpy")
        self.assertEqual(api.infer(model, queries[0])["rows"], rankings[0])


if __name__ == "__main__":
    unittest.main()
