"""Automatic Windows GPU routing inside a supervised worker. No case data in probes."""
from pathlib import Path
import os
import re
import subprocess
import sys
import uuid


# Accelerate only native x64 workers. Under x64 emulation the reported
# processor can be AMD64 even though the host and its drivers are ARM64.
_AMD64 = 0x8664
_MIN_GPU_BUILD = (10, 0, 18362)  # Windows 10 1903, conservative application policy.


def _native_x64():
    import ctypes as c
    from ctypes import wintypes as w

    kernel = c.WinDLL("kernel32.dll", winmode=0x800)
    current = kernel.GetCurrentProcess
    current.argtypes = []
    current.restype = w.HANDLE
    query = kernel.IsWow64Process2
    query.argtypes = [w.HANDLE, c.POINTER(w.WORD), c.POINTER(w.WORD)]
    query.restype = w.BOOL
    process, host = w.WORD(), w.WORD()
    return bool(query(current(), c.byref(process), c.byref(host))
                and process.value == 0 and host.value == _AMD64)


def _gpu_allowed():
    if sys.platform != "win32":
        return False
    try:
        # An unknown host, an unavailable API or a legacy kernel stays on CPU.
        return sys.getwindowsversion().platform_version >= _MIN_GPU_BUILD and _native_x64()
    except (AttributeError, ImportError, OSError, TypeError, ValueError):
        return False


def dxgi_adapters():
    """Return hardware adapters in DXGI order for DirectML's device_id."""
    if not _gpu_allowed():
        return []
    import ctypes as c
    from ctypes import wintypes as w

    class Description(c.Structure):
        _fields_ = [
            ("name", w.WCHAR*128), ("vendor", w.UINT), ("device", w.UINT),
            ("subsystem", w.UINT), ("revision", w.UINT),
            ("dedicated", c.c_size_t), ("system", c.c_size_t), ("shared", c.c_size_t),
            ("luid_low", w.DWORD), ("luid_high", w.LONG), ("flags", w.UINT)
        ]

    def method(obj, index, ret, *args):
        table=c.cast(obj,c.POINTER(c.POINTER(c.c_void_p))).contents
        return c.WINFUNCTYPE(ret,c.c_void_p,*args)(table[index])

    def release(obj):
        method(obj,2,w.ULONG)(obj)

    factory=c.c_void_p()
    # IID_IDXGIFactory1, EnumAdapters1, IDXGIAdapter1::GetDesc1.
    iid=c.create_string_buffer(uuid.UUID("770aae78-f26f-4dba-a829-253c83d1b387").bytes_le)
    create=c.WinDLL('dxgi.dll',winmode=0x800).CreateDXGIFactory1
    create.restype=w.LONG
    create.argtypes=[c.c_void_p,c.POINTER(c.c_void_p)]
    if create(iid,c.byref(factory))<0 or not factory.value:
        return []
    rows=[]
    try:
        enumerate_one=method(factory,12,w.LONG,w.UINT,c.POINTER(c.c_void_p))
        for number in range(32):
            device=c.c_void_p()
            if enumerate_one(factory,number,c.byref(device))<0 or not device.value:
                break
            try:
                info=Description()
                status=method(device,10,w.LONG,c.POINTER(Description))(device,c.byref(info))
                if status>=0 and not info.flags & 2:
                    rows.append((number,int(info.vendor),int(info.dedicated)//(1<<20)))
            finally:
                release(device)
    finally:
        release(factory)
    return rows


def _candidates(rows):
    # DirectML builds a float32 graph even for a quantized Reranker.
    choices = [(mb, index) for index, vendor, mb in rows
               if vendor in (0x1002, 0x10DE) and mb >= 6144]
    return [i for _, i in sorted(choices, key=lambda pair: (-pair[0], pair[1]))]


def select_adapter(rows):
    return next(iter(_candidates(rows)), None)


def enable_reranker(model):
    if sys.platform != "win32" or model.backend != "numpy":
        return
    try:
        choices = _candidates(dxgi_adapters())
        if not choices:
            return
        import directml
    except Exception:
        return
    for index in choices:
        try:
            directml.enable(model.encoder, device_id=index)
            if model.encoder.backend == "directml":
                model.backend = "directml"
                return
        except Exception:
            # A driver can fail on one adapter while another works. Never
            # relabel a partially attached encoder as CPU without detaching.
            if model.encoder.backend == "directml" or hasattr(model.encoder, "_gpu_sessions"):
                directml.disable(model.encoder)
            if model.encoder.backend != "numpy":
                raise


def _vulkan_device(report, file_bytes):
    choices=[]
    for line in report.splitlines():
        m=re.match(r"^\s*(Vulkan\d+):\s*(.+?)\s+\((\d+)\s+MiB,\s*(\d+)\s+MiB free\)",line,re.I)
        if not m:
            continue
        device,name,_,free=m.groups()
        if not re.search(r"NVIDIA|GeForce|Radeon|\bAMD\b",name,re.I):
            continue
        # Leave room for input, compute buffers and the desktop. This is an
        # estimate, not a promise of residency. Initialization can still fail.
        usable=int(free)-2048
        layers=min(21,int(usable*(1<<20)*20/max(file_bytes,1)))
        if layers>=1:
            choices.append((usable,device,layers))
    if not choices:
        return None
    _,name,layers=max(choices)
    return name,layers


def vulkan_probe(runtime,env,path):
    if not _gpu_allowed():
        return None
    plugin=runtime.parent/"vulkan"/"ggml-vulkan.dll"
    if not plugin.is_file():
        return None
    probe_env=dict(env,GGML_BACKEND_PATH=str(plugin))
    probe_env.pop("LLAMA_API_KEY",None)
    try:
        result=subprocess.run([str(runtime),"--list-devices"],cwd=runtime.parent,
            env=probe_env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,timeout=16,creationflags=subprocess.CREATE_NO_WINDOW,check=True)
        pick=_vulkan_device(result.stdout.decode("utf-8","replace"),Path(path).stat().st_size)
        if pick:
            env["GGML_BACKEND_PATH"]=str(plugin)
        return pick
    except (subprocess.SubprocessError,OSError,ValueError):
        return None
