"""Local-only tests. Set TUSGPT_TEST_MODEL to a verified chat file for real calls."""
from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import gguf_engine as engine
from catalog import MODELS


def _answer():
    return {
        "choices": [{
            "finish_reason": "stop",
            "message": {"content": "".join(f"R{i:02} — BAŞLIK {i}\n" for i in range(10))},
        }],
        "usage": {"prompt_tokens": 6, "completion_tokens": 11,
                  "prompt_tokens_details": {"cached_tokens": 0}},
    }


class Fixture:
    backend = "numpy"
    _peak = 0
    _pid = 0

    def __init__(self, n=6):
        self.n = n
        self.calls = []

    def request(self, endpoint, **params):
        self.calls.append((endpoint, params))
        if endpoint == "/apply-template":
            return {"prompt": "rendered"}
        if endpoint == "/tokenize":
            return {"tokens": [0] * self.n}
        if endpoint == "/v1/chat/completions":
            return _answer()
        raise AssertionError(endpoint)


class EngineTests(unittest.TestCase):
    def test_no_model_mixup(self):
        with patch.object(engine.model_store, "detect", return_value=(Path("x"), MODELS["reranker"])), \
                patch.object(engine, "_spawn") as spawn:
            with self.assertRaises(ValueError):
                engine.load("x")
            spawn.assert_not_called()
        self.assertEqual({k for k, spec in MODELS.items() if spec.kind == "gguf"},
                         {"f16", "q8", "q6", "q4"})

    def test_controls_and_no_log(self):
        args = engine._arguments("server", "file", "numpy", 8888, "local")
        for flag in ["--offline", "--log-disable", "--no-webui", "--no-cache-prompt",
                     "--no-context-shift", "--no-slots", "--no-agent"]:
            self.assertIn(flag, args)
        for arg, value in [("--host", "127.0.0.1"), ("--cache-ram", "0"), ("-np", "1"),
                           ("-ngl", "0"), ("--device", "none"), ("-c", "16384")]:
            self.assertEqual(args[args.index(arg)+1], value)
        with patch.dict(os.environ, {"HTTPS_PROXY": "bad", "LLAMA_ARG_MODEL_URL": "bad",
                                     "LLAMA_ARG_LOG_FILE": "bad", "HF_TOKEN": "bad"}):
            env = engine._environment(Path("bin") / "server", "local-only")
            self.assertEqual(env["LLAMA_API_KEY"], "local-only")
            self.assertNotIn("local-only", args)
            self.assertNotIn("bad", env.values())

    def test_only_one_message(self):
        model = Fixture()
        with patch.object(engine, "_memory", return_value=3 * 2**30):
            output = engine.infer(model, "  Ateş var.\nÖksürük yok.  ")
        prompt = [{"role": "user", "content": "/10 Ateş var.\nÖksürük yok."}]
        self.assertEqual(model.calls, [
            ("/apply-template", {"messages": prompt}),
            ("/tokenize", {"content": "rendered", "add_special": True, "parse_special": True}),
            ("/v1/chat/completions", {"messages": prompt, "seed": 42, "stream": False,
             "temperature": 0, "max_tokens": 12, "cache_prompt": False}),
        ])
        self.assertEqual(output["rows"], [{"code": f"R{i:02}", "title": f"BAŞLIK {i}"}
                                          for i in range(10)])
        self.assertEqual(output["tokens"], 6)
        self.assertEqual(output["peak_gib"], 3)

    def test_limits(self):
        for bad in ("", "\t", "x\0y", None):
            model = Fixture()
            with self.assertRaises(ValueError):
                engine.infer(model, bad)
            self.assertFalse(model.calls)
        self.assertEqual(engine.MAX_TOKENS, 8192)
        with self.assertRaisesRegex(ValueError, "8193"):
            model = Fixture(8193)
            engine.infer(model, "uzun metin")
        self.assertEqual(len(model.calls), 2)

    def test_malformed_answers_rejected(self):
        for key, value in [("prompt_tokens", 7), ("completion_tokens", 10),
                           ("prompt_tokens_details", {"cached_tokens": 3})]:
            obj = _answer()
            obj["usage"][key] = value
            with self.assertRaises(ValueError):
                engine._parse(obj, 6)
        for content in ("x", "R01 — Başlık\n" * 10, "R01 — \n" * 10):
            obj = _answer()
            obj["choices"][0]["message"]["content"] = content
            with self.assertRaises(ValueError):
                engine._parse(obj, 6)
        obj = _answer()
        obj["choices"][0]["finish_reason"] = "length"
        with self.assertRaises(ValueError):
            engine._parse(obj, 6)

    def test_assets(self):
        with patch.object(sys, "frozen", True, create=True), \
                patch.object(sys, "_MEIPASS", str(ROOT / "missing"), create=True):
            with self.assertRaises(FileNotFoundError):
                engine._runtime()

    def test_start_failure_closes(self):
        process = object()
        with patch.object(engine, "_runtime", return_value=Path("server")), \
                patch.object(engine.socket, "socket") as socket_factory, \
                patch.object(engine, "_spawn", return_value=(process, 7)) as start, \
                patch.object(engine._Server, "_ready", side_effect=TimeoutError()), \
                patch.object(engine, "_stop") as stop:
            sock = socket_factory.return_value.__enter__.return_value
            sock.getsockname.return_value = ("127.0.0.1", 53278)
            with self.assertRaises(TimeoutError):
                engine._Server("model", "numpy")
            sock.bind.assert_called_once_with(("127.0.0.1", 0))
            args = start.call_args.args[0]
            self.assertEqual(args[args.index("--port")+1], "53278")
            stop.assert_called_once_with(process)

    @unittest.skipUnless(os.name == "posix", "POSIX pipe supervisor")
    def test_forced_worker_exit(self):
        # A sleeping fake process exercises abrupt worker loss without a model.
        source = """
import os,sys
sys.path.insert(0,sys.argv[1])
import gguf_engine as g
proc,pid=g._spawn([sys.executable,"-IB","-c","import time; time.sleep(20)"],os.environ.copy())
print(pid,flush=True)
os._exit(0)
"""
        child = subprocess.run([sys.executable, "-IB", "-c", source, str(ROOT)],
                               check=True, capture_output=True, timeout=5)
        pid = int(child.stdout)
        for _ in range(80):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(.05)
        else:
            self.fail("guarded child survived worker")

    @unittest.skipUnless(os.environ.get("TUSGPT_TEST_MODEL"), "requires local GGUF")
    def test_real_chat(self):
        m = engine.load(os.environ["TUSGPT_TEST_MODEL"])
        try:
            self.assertEqual(m._http("/v1/models", auth=False)[0], 401)
            q = "Yüzme sonrasında sağ kulak ağrısı ve akıntı gelişti."
            result = engine.infer(m, q)
            self.assertEqual(result["tokens"], engine.token_count(m, q))
            self.assertEqual(len(result["rows"]), 10)
            json.dumps(result, allow_nan=False)
            self.assertEqual(result["rows"], engine.infer(m, q)["rows"])
            long_input = "ve" + " ve" * 8190
            self.assertEqual(engine.token_count(m, long_input), engine.MAX_TOKENS)
            with self.assertRaises(ValueError):
                engine.infer(m, long_input + " ve")
        finally:
            m.close()
            m.close()
        test = socket.socket()
        try:
            test.settimeout(1)
            self.assertNotEqual(test.connect_ex(("127.0.0.1", m._port)), 0)
        finally:
            test.close()


if __name__ == "__main__":
    unittest.main()
