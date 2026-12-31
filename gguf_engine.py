"""Local, authenticated llama.cpp inference for the four pinned chat files."""
from __future__ import annotations

import atexit
import http.client
import json
import os
from pathlib import Path
import platform
import re
import secrets
import socket
import subprocess
import sys
import time

import model_store

MAX_TOKENS = 8192
_HOST = "127.0.0.1"
_START_TIMEOUT = 360
_QUERY_TIMEOUT = 420
_MAX_RESPONSE = 2 * 1024 * 1024
_WINDOWS_JOB = None


def _runtime():
    name = "llama-server.exe" if os.name == "nt" else "llama-server"
    if getattr(sys, "frozen", False):
        path = Path(sys._MEIPASS) / "runtime" / name
    elif os.environ.get("TUSGPT_APP_ROOT"):
        path = Path(os.environ["TUSGPT_APP_ROOT"]) / "runtime" / name
    else:
        path = Path(__file__).resolve().parent / "runtime" / name
        if not path.is_file() and sys.platform == "darwin":
            path = Path("/opt/homebrew/bin/llama-server")
    if not path.is_absolute() or not path.is_file() or not os.access(path, os.X_OK):
        raise FileNotFoundError("GGUF çalıştırıcısı bulunamadı.")
    return path


def _environment(runtime, key):
    # Never inherit remote endpoint options, proxies, tools, logfile overrides,
    # model search paths, parent app secrets or custom library injection.
    allowed = {"HOME", "LANG", "LC_ALL", "LC_CTYPE", "USER", "TMP", "TEMP", "TMPDIR",
               "SYSTEMROOT", "WINDIR", "USERPROFILE", "APPDATA", "LOCALAPPDATA"}
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    directory = str(runtime.parent)
    if os.name == "nt":
        windows = Path(os.environ["SystemRoot"])
        env["PATH"] = os.pathsep.join([directory, str(windows / "System32"), str(windows)])
    else:
        env["PATH"] = directory + ":/usr/bin:/bin"
        if sys.platform.startswith("linux"):
            env["LD_LIBRARY_PATH"] = directory
    env["HF_HUB_OFFLINE"] = "1"
    env["LLAMA_API_KEY"] = key
    return env


def _own_windows_job():
    """Enrol this dedicated worker first, so child creation is never unguarded.

    The job's handle is not inheritable and remains open until worker exit.
    Closing the worker, including TerminateProcess, closes the last handle.
    """
    global _WINDOWS_JOB
    if _WINDOWS_JOB is not None:
        return
    import ctypes as c
    from ctypes import wintypes as w

    class BasicLimits(c.Structure):
        _fields_ = [
            ("process_time", c.c_longlong), ("job_time", c.c_longlong),
            ("flags", w.DWORD), ("min_ws", c.c_size_t), ("max_ws", c.c_size_t),
            ("processes", w.DWORD), ("affinity", c.c_size_t),
            ("priority", w.DWORD), ("scheduling", w.DWORD),
        ]

    class Limits(c.Structure):
        _fields_ = [("basic", BasicLimits), ("io", c.c_ulonglong * 6),
                    ("memory", c.c_size_t * 4)]

    kernel = c.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [c.c_void_p, w.LPCWSTR]
    kernel.CreateJobObjectW.restype = w.HANDLE
    kernel.SetInformationJobObject.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD]
    kernel.GetCurrentProcess.argtypes = []
    kernel.GetCurrentProcess.restype = w.HANDLE
    kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    kernel.CloseHandle.argtypes = [w.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise c.WinError(c.get_last_error())
    limits = Limits()
    limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not (kernel.SetInformationJobObject(job, 9, c.byref(limits), c.sizeof(limits))
            and kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess())):
        err = c.get_last_error()
        kernel.CloseHandle(job)
        raise c.WinError(err)
    _WINDOWS_JOB = job


# The pipe on fd 3 is owned solely by the worker. EOF on any exit, even SIGKILL,
# ends the server. The supervisor reaps both children if the server fails.
# The shell program is constant. Paths and arguments never enter the script.
_SUPERVISOR = r"""
exec 3<&0
"$@" 3<&- </dev/null >/dev/null 2>&1 &
server=$!
(
    IFS= read -r line <&3 || :
    kill -KILL "$server" 2>/dev/null || :
) &
guard=$!
printf '%s\n' "$server"
wait "$server"
code=$?
kill -KILL "$guard" 2>/dev/null || :
wait "$guard" 2>/dev/null
exit "$code"
"""


def _spawn(args, env):
    silent = dict(stderr=subprocess.DEVNULL, env=env, close_fds=True)
    if os.name == "nt":
        _own_windows_job()
        proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                creationflags=subprocess.CREATE_NO_WINDOW, **silent)
        return proc, proc.pid
    proc = subprocess.Popen(["/bin/sh", "-c", _SUPERVISOR, "supervise", *args],
                            start_new_session=True, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, **silent)
    try:
        with proc.stdout:
            pid = int(proc.stdout.readline(24))
    except (OSError, ValueError):
        _stop(proc)
        raise RuntimeError("GGUF motoru başlatılamadı.") from None
    return proc, pid


def _stop(proc):
    if proc is None:
        return
    if proc.stdin is not None:
        proc.stdin.close()
    elif proc.poll() is None:
        proc.kill()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        if os.name == "nt":
            proc.kill()
        else:
            import signal
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        proc.wait(timeout=5)


def _memory(pid):
    """Return server memory in bytes or None. macOS reports a sample."""
    try:
        if sys.platform == "darwin":
            raw = subprocess.check_output(["/bin/ps", "-o", "rss=", "-p", str(pid)],
                                          stderr=subprocess.DEVNULL, timeout=2)
            return int(raw.strip()) * 1024
        if sys.platform.startswith("linux"):
            for line in Path(f"/proc/{pid}/status").read_bytes().splitlines():
                if line.startswith(b"VmHWM:"):
                    return int(line.split()[1]) * 1024
        if os.name == "nt":
            import ctypes as c
            from ctypes import wintypes as w

            class Memory(c.Structure):
                _fields_ = [("cb", w.DWORD), ("faults", w.DWORD), ("values", c.c_size_t * 8)]

            kernel = c.WinDLL("kernel32")
            kernel.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
            kernel.OpenProcess.restype = w.HANDLE
            kernel.CloseHandle.argtypes = [w.HANDLE]
            kernel.K32GetProcessMemoryInfo.argtypes = [w.HANDLE, c.POINTER(Memory), w.DWORD]
            handle = kernel.OpenProcess(0x0410, False, pid)
            if handle:
                try:
                    counters = Memory()
                    counters.cb = c.sizeof(counters)
                    if kernel.K32GetProcessMemoryInfo(handle, c.byref(counters), counters.cb):
                        return int(counters.values[0])
                finally:
                    kernel.CloseHandle(handle)
    except (OSError, AttributeError, subprocess.SubprocessError, ValueError):
        pass
    return None


def _metal_probe(runtime, env):
    """An arm64 host may still have a CPU-only llama.cpp or no Metal access."""
    probe_env = dict(env)
    probe_env.pop("LLAMA_API_KEY", None)
    try:
        result = subprocess.run([str(runtime), "--list-devices"], cwd=runtime.parent,
                                env=probe_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                stdin=subprocess.DEVNULL, timeout=16, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    for line in result.stdout.decode("utf-8", "replace").splitlines():
        device = re.match(r"^\s*(MTL\d+|Metal\d*):\s+\S", line, re.I)
        if device:
            return device.group(1), 99
    return None


def _arguments(runtime, path, backend, port, alias, adapter=None):
    gpu = backend in ("mlx", "vulkan") and adapter is not None
    layers = str(adapter[1]) if gpu else "0"
    return [
        str(runtime), "--host", _HOST, "--port", str(port), "--alias", alias,
        "-m", str(path), "-ngl", layers,
        *(["--device",adapter[0],"--split-mode","none"] if gpu else []),
        "-np", "1", "-c", "16384", "-t", "6", "-b", "16384", "-ub", "16384",
        "--no-cache-prompt", "--cache-ram", "0", "--no-context-shift", "--jinja",
        "--offline", "--no-slots", "--no-webui", "--no-agent", "--log-disable",
        "--cors-origins", "localhost", "--no-cors-credentials",
        *([] if gpu else ["--device", "none", "--no-op-offload", "--no-repack"]),
    ]


class _Server:
    def __init__(self, path, backend):
        runtime = _runtime()
        self.backend = backend
        self._key = secrets.token_urlsafe(32)
        self._alias = secrets.token_hex(16)
        self._proc = None
        self._peak = 0
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind((_HOST, 0))
            self._port = sock.getsockname()[1]
        env = _environment(runtime, self._key)
        adapter = None
        if sys.platform == "win32" and backend == "vulkan":
            from windows_gpu import vulkan_probe
            adapter = vulkan_probe(runtime, env, path)
        elif sys.platform == "darwin" and backend == "mlx":
            adapter = _metal_probe(runtime, env)
        if not adapter:
            self.backend = "numpy"
        args = _arguments(runtime, path, self.backend, self._port, self._alias, adapter)
        self._proc, self._pid = _spawn(args, env)
        try:
            self._ready()
            self._peak = _memory(self._pid) or 0
            atexit.register(self.close)
        except BaseException:
            self.close()
            raise

    def _check(self):
        if self._proc is None or self._proc.poll() is not None:
            raise RuntimeError("GGUF motoru kapalı. Modeli tekrar yükleyin.")

    def _http(self, endpoint, data=None, *, auth=True, timeout=_QUERY_TIMEOUT):
        self._check()
        conn = http.client.HTTPConnection(_HOST, self._port, timeout=timeout)
        try:
            payload = None if data is None else json.dumps(data, ensure_ascii=False).encode()
            headers = {"Content-Type": "application/json"}
            if auth:
                headers["Authorization"] = "Bearer " + self._key
            conn.request("GET" if payload is None else "POST", endpoint, payload, headers)
            with conn.getresponse() as response:
                raw = response.read(_MAX_RESPONSE + 1)
                if len(raw) > _MAX_RESPONSE:
                    raise RuntimeError("GGUF yanıtı çok büyük.")
                return response.status, json.loads(raw)
        finally:
            conn.close()

    def _ready(self):
        end = time.monotonic() + _START_TIMEOUT
        while time.monotonic() < end:
            try:
                status, data = self._http("/health", auth=False, timeout=2)
                if status == 200 and data.get("status") == "ok":
                    # No case data are sent until the runtime enforces its
                    # access key and advertises this instance's random alias.
                    status, _ = self._http("/v1/models", auth=False, timeout=2)
                    if status != 401:
                        raise RuntimeError("Yerel erişim denetimi doğrulanamadı.")
                    status, info = self._http("/v1/models", timeout=4)
                    if status != 200 or self._alias not in {m["id"] for m in info["data"]}:
                        raise RuntimeError("GGUF oturumu doğrulanamadı.")
                    return
            except (http.client.HTTPException, OSError, ValueError):
                self._check()
            time.sleep(.15)
        raise TimeoutError("GGUF yükleme süresi aşıldı.")

    def request(self, endpoint, **values):
        try:
            status, obj = self._http(endpoint, values)
        except (OSError, http.client.HTTPException, ValueError):
            raise RuntimeError("Yerel GGUF bağlantısı kesildi.") from None
        if status != 200 or not isinstance(obj, dict):
            raise RuntimeError("GGUF isteği tamamlanamadı.")
        return obj

    def close(self):
        proc, self._proc = self._proc, None
        self._key = ""
        if proc is not None:
            atexit.unregister(self.close)
            _stop(proc)


def load(path, backend="auto", expected_key=None):
    """Verify the file before starting an isolated server in the app worker."""
    if backend not in ("auto", "cpu", "numpy", "mlx"):
        raise ValueError("Geçersiz hesaplama seçimi.")
    metal = sys.platform == "darwin" and platform.machine().lower() == "arm64"
    if backend == "mlx" and not metal:
        raise ValueError("Bu sistemde Metal kullanılamıyor.")
    source, spec = model_store.detect(path)
    if spec.kind != "gguf" or (expected_key is not None and spec.key != expected_key):
        raise ValueError("Sohbet için uyumlu bir GGUF seçin.")
    if backend == "auto" and (metal or sys.platform == "win32"):
        try:
            return _Server(source, "mlx" if metal else "vulkan")
        except Exception:
            # Only retry the runtime. Identity and edition checks above must
            # never be bypassed on a GPU failure.
            return _Server(source, "numpy")
    return _Server(source, "mlx" if backend == "mlx" else "numpy")


def _messages(text):
    if not isinstance(text, str) or not text.strip() or "\0" in text:
        raise ValueError("Geçerli bir olgu metni girin.")
    return [{"role": "user", "content": "/10 " + text.strip()}]


def token_count(model, text):
    """Use this GGUF's chat template and tokenizer, including control tokens."""
    prompt = model.request("/apply-template", messages=_messages(text))["prompt"]
    result = model.request("/tokenize", content=prompt, add_special=True, parse_special=True)
    return len(result["tokens"])


def _parse(obj, n):
    try:
        item, = obj["choices"]
        usage = obj["usage"]
        if (item["finish_reason"] != "stop" or usage["completion_tokens"] != 11 or
                usage["prompt_tokens"] != n or
                (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)):
            raise ValueError
        lines = item["message"]["content"].strip().splitlines()
        if len(lines) != 10:
            raise ValueError
        rows = []
        for line in lines:
            code, delim, title = line.partition(" — ")
            if not delim or not code or not title or any(c.isspace() for c in code):
                raise ValueError
            rows.append({"code": code, "title": title})
        if len({row["code"] for row in rows}) != len(rows):
            raise ValueError
        return rows
    except (KeyError, AttributeError, TypeError, ValueError):
        raise ValueError("Eksik veya geçersiz GGUF sıralaması.") from None


def infer(model, text):
    """Request exactly one independent ten-row answer. No history or rewriting."""
    start = time.perf_counter()
    n = token_count(model, text)
    if n > MAX_TOKENS:
        raise ValueError(f"Olgu {n} token içeriyor. En fazla {MAX_TOKENS} token kullanılabilir.")
    obj = model.request("/v1/chat/completions", messages=_messages(text), temperature=0,
                        max_tokens=12, cache_prompt=False, seed=42, stream=False)
    rows = _parse(obj, n)
    elapsed = 1000.0 * (time.perf_counter() - start)
    model._peak = max(model._peak, _memory(model._pid) or 0)
    return {"rows": rows, "tokens": n, "ms": elapsed, "backend": model.backend,
            "peak_gib": model._peak / 2**30 if model._peak else None}
