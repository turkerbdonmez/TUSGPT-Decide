"""Synthetic Windows adapter/runtime checks. These do not measure a physical GPU."""
import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
import app
import gguf_engine as chat
import windows_gpu as gpu
import model_store
from catalog import MODELS

REPORT=b"""Available devices:
  Vulkan0: AMD Radeon RX 6800 (16384 MiB, 12000 MiB free)
  Vulkan1: NVIDIA GeForce RTX 4060 (8192 MiB, 6432 MiB free)
  Vulkan2: Intel Graphics (32768 MiB, 32000 MiB free)
"""

class WindowsTests(unittest.TestCase):
    def test_native_x64_requires_confirmed_host_and_process(self):
        import ctypes
        for ok, process, host, allowed in (
            (1, 0, 0x8664, True),        # native AMD64
            (1, 0x8664, 0xAA64, False), # x64 process on ARM64
            (1, 0, 0xAA64, False),      # native ARM64
            (1, 0x014C, 0x8664, False), # x86 process on AMD64
            (0, 0, 0x8664, False),       # failed OS query
        ):
            with self.subTest(process=process, host=host, ok=ok):
                kernel=Mock()
                def query(handle, guest_out, native_out):
                    ctypes.cast(guest_out, ctypes.POINTER(ctypes.c_ushort))[0]=process
                    ctypes.cast(native_out, ctypes.POINTER(ctypes.c_ushort))[0]=host
                    return ok
                kernel.IsWow64Process2.side_effect=query
                with patch.object(ctypes, "WinDLL", return_value=kernel, create=True):
                    self.assertEqual(gpu._native_x64(), allowed)

    def test_windows_gpu_policy(self):
        for build, native, allowed in [
            (17134, True, False), (17763, True, False), (18362, True, True),
            (19045, True, True), (22000, True, True), (26100, True, True),
            (26100, False, False),
        ]:
            version=SimpleNamespace(platform_version=(10,0,build))
            with self.subTest(build=build,native=native), patch.object(sys,"platform","win32"), \
                    patch.object(sys,"getwindowsversion",return_value=version,create=True), \
                    patch.object(gpu,"_native_x64",return_value=native):
                self.assertEqual(gpu._gpu_allowed(),allowed)

    def test_cpu_skips_driver_probes_on_arm_or_old_windows(self):
        for build, native, error in [(17763,True,None),(26100,False,None),
                                      (26100,True,OSError()),(26100,True,AttributeError())]:
            version=SimpleNamespace(platform_version=(10,0,build))
            with self.subTest(build=build,native=native,error=error), \
                    patch.object(sys,"platform","win32"), \
                    patch.object(sys,"getwindowsversion",return_value=version,create=True), \
                    patch.object(gpu,"_native_x64",return_value=native,side_effect=error), \
                    patch.object(subprocess,"run") as run, patch.dict(sys.modules,{"directml":Mock()}) as modules:
                model=SimpleNamespace(backend="numpy",encoder=SimpleNamespace(backend="numpy"))
                self.assertEqual(gpu.dxgi_adapters(),[])
                gpu.enable_reranker(model)
                self.assertEqual(model.backend,"numpy")
                modules["directml"].enable.assert_not_called()
                env={}
                self.assertIsNone(gpu.vulkan_probe(None,env,None))
                self.assertEqual(env,{})
                run.assert_not_called()

    def test_dxgi(self):
        self.assertIsNone(gpu.select_adapter([(0,0x8086,16000),(1,0x1002,4096)]))
        self.assertEqual(gpu.select_adapter([(0,0x8086,16000),(1,0x1002,6144)]),1)
        self.assertEqual(gpu.select_adapter([(0,0x1002,8192),(2,0x10de,12288)]),2)

    def test_directml_choice(self):
        model=SimpleNamespace(encoder=SimpleNamespace(backend="numpy"),backend="numpy")
        def start(enc,device_id):
            self.assertEqual(device_id,2)
            enc.backend="directml"
        dml=SimpleNamespace(enable=start)
        with patch.dict(sys.modules,{"directml":dml}),patch.object(sys,"platform","win32"), \
                patch.object(gpu,'dxgi_adapters',return_value=[(2,0x1002,8192)]):
            gpu.enable_reranker(model)
            self.assertEqual(model.backend,"directml")
            model.encoder.backend=model.backend="numpy"
            dml.enable=Mock(side_effect=RuntimeError("missing driver"))
            gpu.enable_reranker(model)
            self.assertEqual(model.backend,"numpy")

    def test_device_detection(self):
        self.assertEqual(gpu._vulkan_device(REPORT.decode(),10000<<20),("Vulkan0",19))
        self.assertEqual(gpu._vulkan_device(REPORT.decode().splitlines()[2],10000<<20),("Vulkan1",8))
        for s in ["Unknown","Vulkan0: AMD (2048 MiB, 1522 MiB free)","Vulkan0: CPU (30000 MiB, 24000 MiB free)"]:
            self.assertIsNone(gpu._vulkan_device(s,1<<30))

    @patch.object(gpu, "_gpu_allowed", return_value=True)
    def test_plugin_isolation(self, _policy):
        with tempfile.TemporaryDirectory() as tmp, patch.object(sys,"platform","win32"), \
                patch.object(subprocess,"CREATE_NO_WINDOW",0,create=True), \
                patch.object(subprocess,"run",return_value=SimpleNamespace(stdout=REPORT)) as run:
            path=Path(tmp)/"file.gguf"
            path.write_bytes(b"unit-test")
            exe=Path(tmp)/"llama-server.exe"
            plugin=exe.parent/"vulkan"/"ggml-vulkan.dll"
            with patch.dict(os.environ,{"GGML_BACKEND_PATH":"external"}):
                env=chat._environment(exe,"token")
            self.assertNotIn("GGML_BACKEND_PATH",env)
            self.assertIsNone(gpu.vulkan_probe(exe,env,path))
            run.assert_not_called()
            plugin.parent.mkdir()
            plugin.touch()
            run.side_effect=subprocess.TimeoutExpired("probe",16)
            self.assertIsNone(gpu.vulkan_probe(exe,env,path))
            self.assertNotIn("GGML_BACKEND_PATH",env)
            run.side_effect=None
            device=gpu.vulkan_probe(exe,env,path)
            self.assertEqual(env["GGML_BACKEND_PATH"],str(plugin))
            self.assertEqual(run.call_args.args[0],[str(exe),"--list-devices"])
            args=chat._arguments(exe,path,"vulkan",8080,"local",device)
            for flag,value in [("--device","Vulkan0"),("-ngl","21"),("--split-mode","none")]:
                self.assertEqual(args[args.index(flag)+1],value)
            # An unsplit input is required for this encoder, even on a small GPU.
            self.assertGreaterEqual(int(args[args.index("-ub")+1]),chat.MAX_TOKENS)
            self.assertNotIn("--no-op-offload",args)

    def test_cpu_and_retry(self):
        with patch.object(sys,"platform","win32"),patch.object(chat.model_store,'detect',return_value=("p",MODELS["q8"])), \
             patch.object(chat,"_Server",side_effect=[OSError(),12,13]) as ctor:
            self.assertEqual(chat.load("p","auto","q8"),12)
            self.assertEqual(chat.load("p","cpu","q8"),13)
            self.assertEqual([c.args[1] for c in ctor.call_args_list],["vulkan","numpy","numpy"])

    def test_worker_recovery(self):
        device=SimpleNamespace(backend='vulkan',close=Mock())
        cpu=SimpleNamespace(backend='numpy',close=Mock())
        incoming=io.BytesIO(b'{"action":"rank","text":"\\u0000"}\n{"action":"rank","text":"demo"}\n{"action":"exit"}\n')
        out=io.BytesIO()
        with patch.object(sys,'argv',["app.py","--worker","file","auto","q8"]), \
                patch.object(sys,'stdin',SimpleNamespace(buffer=incoming)), \
                patch.object(sys,'stdout',SimpleNamespace(buffer=out)),patch.dict(os.environ,{}), \
                patch.object(chat,'load',side_effect=[device,cpu]) as load, \
                patch.object(chat,'token_count',return_value=4), \
                patch.object(chat,'infer',side_effect=[RuntimeError('allocation'),{'rows':[],'backend':'numpy'}]) as infer:
            self.assertEqual(app.worker(),0)
        log=[json.loads(line[4:]) for line in out.getvalue().splitlines()]
        self.assertEqual([r['type'] for r in log],['ready','invalid','backend','result'])
        self.assertEqual(load.call_args.kwargs['backend'],'cpu')
        self.assertEqual(infer.call_count,2)
        self.assertEqual(log[-1]['backend'],'numpy')
        device.close.assert_called_once()
        cpu.close.assert_called_once()

    def test_preferences(self):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import QSettings
        from desktop import Window
        from dialogs import Models
        from controller import Controller
        q=QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp,patch.object(Controller,"scan"),patch.object(sys,"platform","win32"):
            prefs=QSettings(str(Path(tmp)/"test.ini"),QSettings.IniFormat)
            w=Window(prefs)
            try:
                d=Models(w)
                self.assertEqual(d.choice.currentIndex(),0)
                self.assertFalse(d.choice.isHidden())
                d.set_backend(0)
                self.assertEqual(prefs.value("windows_backend"),"auto")
                self.assertFalse(prefs.contains("backend"))
                d.close()
                again=Models(w)
                self.assertEqual(again.choice.currentIndex(),0)
                again.set_backend(1)
                self.assertEqual(prefs.value("windows_backend"),"cpu")
                check=Models(w)
                self.assertEqual(check.choice.currentIndex(),1)
                check.close()
                self.assertEqual(model_store.backend_name("directml"),"DirectML + CPU")
                self.assertEqual(model_store.backend_name("vulkan"),"Vulkan + CPU")
                again.close()
            finally:
                w.close()
                q.processEvents()

if __name__=="__main__":
    unittest.main()
