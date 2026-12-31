"""Hardware routing and recovery with synthetic devices and no model downloads."""
from __future__ import annotations

import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import app
from catalog import MODELS
import controller
import gguf_engine as gguf
import windows_gpu as gpu


def preferences(**values):
    obj = Mock()
    obj.value.side_effect = lambda key, default, **kw: values.get(key, default)
    return obj


class HardwareTests(unittest.TestCase):
    def test_mac_feature_limits(self):
        for version, supported in [("12.6.1", False), ("13.2.1", False), ("13.3", True),
                                   ("14.0.1", True), ("26.1", True)]:
            with self.subTest(version=version), patch.object(sys, "platform", "darwin"), \
                    patch.object(platform, "mac_ver", return_value=(version, (), "")):
                self.assertEqual(controller.direct_supported(), supported)

    def test_platform_mode_and_cpu_preference(self):
        for system, machine, default in [
            ("darwin", "arm64", "auto"), ("darwin", "x86_64", "cpu"),
            ("win32", "AMD64", "auto"), ("linux", "x86_64", "cpu"),
        ]:
            with self.subTest(system=system, machine=machine), patch.object(sys, "platform", system), \
                    patch.object(platform, "machine", return_value=machine):
                mode = controller._worker_mode
                self.assertEqual(mode(preferences()), default)
                self.assertEqual(mode(preferences(), "cpu"), "cpu")
                self.assertEqual(mode(preferences(windows_backend="cpu", backend="cpu")), "cpu")
                if default == "auto":
                    self.assertEqual(mode(preferences(windows_backend="cpu")),
                                     "cpu" if system == "win32" else "auto")

    def test_device_verification_and_cpu_only_runtime(self):
        server = Path("/bin/llama-server")
        for report, expected in [
            (b"  MTL0: Apple M4 Max (98304 MiB, 91000 MiB free)", ("MTL0", 99)),
            (b"  Metal: Apple M1 (8192 MiB, 6000 MiB free)", ("Metal", 99)),
            (b"BLAS: Accelerate (0 MiB, 0 MiB free)\n  :  (0 MiB, 0 MiB free)", None),
        ]:
            with self.subTest(report=report), patch.object(subprocess, "run",
                    return_value=SimpleNamespace(stdout=report)) as run:
                adapter = gguf._metal_probe(server, {"LLAMA_API_KEY": "unused"})
                self.assertEqual(adapter, expected)
                self.assertNotIn("LLAMA_API_KEY", run.call_args.kwargs["env"])
                args = gguf._arguments(server, "file", "mlx", 1000, "alias", adapter)
                self.assertEqual(args[args.index("--device")+1], expected[0] if expected else "none")
                self.assertEqual(args[args.index("-ngl")+1], "99" if expected else "0")
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("probe", 16)):
            self.assertIsNone(gguf._metal_probe(server, {}))

    def test_mac_auto_startup_uses_cpu_if_metal_fails(self):
        with patch.object(sys, "platform", "darwin"), \
                patch.object(platform, "machine", return_value="arm64") as arch, \
                patch.object(gguf.model_store, "detect", return_value=("file", MODELS["q6"])), \
                patch.object(gguf, "_Server", side_effect=[RuntimeError("GPU"), 1, 2, 3]) as start:
            self.assertEqual(gguf.load("file", "auto", "q6"), 1)
            self.assertEqual(gguf.load("file", "cpu", "q6"), 2)
            arch.return_value = "x86_64"
            self.assertEqual(gguf.load("file", "auto", "q6"), 3)
            self.assertEqual([c.args[1] for c in start.call_args_list], ["mlx", "numpy", "numpy", "numpy"])

    def test_cpu_reported_when_runtime_has_no_gpu(self):
        with patch.object(sys, "platform", "darwin"), patch.object(gguf, "_metal_probe", return_value=None), \
                patch.object(gguf.socket, "socket"), \
                patch.object(gguf, "_runtime", return_value=Path("/bin/llama-server")), \
                patch.object(gguf, "_spawn", return_value=(object(), 123)) as spawn, \
                patch.object(gguf._Server, "_ready"), patch.object(gguf, "_stop"), \
                patch.object(gguf, "_memory", return_value=0):
            server = gguf._Server("file", "mlx")
            try:
                self.assertEqual(server.backend, "numpy")
                self.assertIn("--no-op-offload", spawn.call_args.args[0])
            finally:
                server.close()

    def test_no_wrong_family_on_quantized_variants(self):
        for key in ("reranker", "reranker_q8", "reranker_q6", "reranker_q4"):
            with self.subTest(key=key), patch.object(gguf.model_store, "detect",
                    return_value=("file", MODELS[key])), patch.object(gguf, "_Server") as start:
                with self.assertRaises(ValueError):
                    gguf.load("file", "auto", key)
                start.assert_not_called()

    def test_second_directml_adapter_after_first_fails(self):
        model = SimpleNamespace(backend="numpy", encoder=SimpleNamespace(backend="numpy"))
        def enable(encoder, device_id):
            if device_id == 1:
                raise RuntimeError("driver")
            encoder.backend = "directml"
        dml = SimpleNamespace(enable=Mock(side_effect=enable))
        rows = [(0, 0x8086, 30000), (1, 0x10DE, 12000), (2, 0x1002, 8192)]
        with patch.dict(sys.modules, {"directml": dml}), patch.object(sys, "platform", "win32"), \
                patch.object(gpu, "dxgi_adapters", return_value=rows):
            gpu.enable_reranker(model)
            self.assertEqual(model.backend, "directml")
            self.assertEqual([c.kwargs["device_id"] for c in dml.enable.call_args_list], [1, 2])


class WorkerTests(unittest.TestCase):
    def run_request(self, key, system, mode, api, dml=None):
        incoming = io.BytesIO(b'{"action":"rank","text":"demo"}\n{"action":"exit"}\n')
        out = io.BytesIO()
        module = "api" if MODELS[key].kind == "reranker" else "gguf_engine"
        with patch.dict(sys.modules, {module: api, "directml": dml}), patch.dict(os.environ, {}), \
                patch.object(sys, "path", list(sys.path)), patch.object(sys, "platform", system), \
                patch.object(sys, "argv", ["app.py", "--worker", "model", mode, key]), \
                patch.object(sys, "stdin", SimpleNamespace(buffer=incoming)), \
                patch.object(sys, "stdout", SimpleNamespace(buffer=out)):
            self.assertEqual(app.worker(), 0)
        return [json.loads(raw[4:]) for raw in out.getvalue().splitlines()]

    def test_metal_runtime_failure_retries_same_edition(self):
        for key in MODELS:
            with self.subTest(key=key):
                device = SimpleNamespace(backend="mlx")
                if MODELS[key].kind == "gguf":
                    device.close = Mock()
                cpu = SimpleNamespace(backend="numpy")
                api = SimpleNamespace(load=Mock(side_effect=[device, cpu]), MAX_TOKENS=MODELS['reranker'].limit,
                                      token_count=Mock(return_value=5),
                                      infer=Mock(side_effect=[RuntimeError(), {"backend": "numpy"}]))
                log = self.run_request(key, "darwin", "auto", api)
                self.assertEqual([m["type"] for m in log], ["ready", "backend", "result"])
                self.assertEqual(log[-1]["backend"], "numpy")
                self.assertEqual(log[-1]["model_key"], key)
                self.assertEqual([c.kwargs for c in api.load.call_args_list],
                                 [{"backend": b, "expected_key": key} for b in ("auto", "cpu")])
                self.assertEqual([c.args[1] for c in api.infer.call_args_list], ["demo", "demo"])
                if hasattr(device, "close"):
                    device.close.assert_called_once()

    def test_directml_runtime_failure_restores_cpu(self):
        engine = SimpleNamespace(backend="numpy", encoder=SimpleNamespace(backend="numpy"))
        api = SimpleNamespace(load=Mock(return_value=engine), MAX_TOKENS=MODELS['reranker'].limit,
                              token_count=Mock(return_value=3),
                              infer=Mock(side_effect=[RuntimeError(), {"backend": "numpy"}]))
        dml = SimpleNamespace(enable=lambda enc, device_id: setattr(enc, "backend", "directml"),
                              disable=lambda enc: setattr(enc, "backend", "numpy"))
        with patch.object(gpu, "dxgi_adapters", return_value=[(1, 0x1002, 8192)]):
            log = self.run_request("reranker_q6", "win32", "auto", api, dml)
        self.assertEqual([m["backend"] for m in log], ["directml", "numpy", "numpy"])
        api.load.assert_called_once_with("model", backend="auto", expected_key="reranker_q6")

    def test_manual_cpu_never_probes_an_adapter(self):
        engine = SimpleNamespace(backend="numpy")
        api = SimpleNamespace(load=Mock(return_value=engine), MAX_TOKENS=MODELS['reranker'].limit,
                              token_count=Mock(return_value=3), infer=Mock(return_value={"backend": "numpy"}))
        with patch.object(gpu, "dxgi_adapters") as probe:
            log = self.run_request("reranker_q4", "win32", "cpu", api)
        probe.assert_not_called()
        self.assertEqual([m["backend"] for m in log], ["numpy", "numpy"])


class ControllerTests(unittest.TestCase):
    def test_native_crash_replays_only_active_request_once(self):
        for device in ("mlx", "directml", "vulkan"):
            with self.subTest(device=device), patch.object(controller, "QProcess") as proc, \
                    patch.object(sys, "platform", "darwin" if device == "mlx" else "win32"), \
                    patch.object(platform, "machine", return_value="arm64"):
                first, second = Mock(), Mock()
                proc.side_effect = [first, second]
                first.state.return_value = second.state.return_value = proc.NotRunning
                first.write.return_value = second.write.return_value = 10
                c = controller.Controller(preferences())
                c.launch("file")
                first.readAllStandardOutput.return_value = (
                    'TD1 {"type":"ready","backend":"%s"}\n' % device).encode()
                c.read(first)
                self.assertTrue(c.send("rank", "demo"))
                c.ended(first)
                self.assertEqual((c.mode, c.stage), ("cpu", "rank"))
                second.readAllStandardOutput.return_value = b'TD1 {"type":"ready","backend":"numpy"}\n'
                c.read(second)
                second.write.assert_called_once_with(first.write.call_args.args[0])
                self.assertEqual(c.backend, "numpy")
                second.readAllStandardOutput.return_value = b'TD1 {"type":"result","backend":"numpy"}\n'
                c.read(second)
                self.assertEqual(c.stage, "ready")
                self.assertIsNone(c._rank_message)
                c.ended(second)
                self.assertEqual(c.stage, "error")
                self.assertEqual(proc.call_count, 2)


if __name__ == "__main__":
    unittest.main()
