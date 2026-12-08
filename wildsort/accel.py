# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Hardware acceleration: pick the fastest device and tune PyTorch for it.

Order: NVIDIA GPU (CUDA) > Intel Arc / Core Ultra graphics (XPU, PyTorch 2.5+) > Apple GPU (MPS) > CPU.
* NVIDIA: FP16 mixed precision (tensor cores), TF32 matrix maths, cuDNN autotuning, batch size from VRAM.
* Intel GPU: FP16 mixed precision, moderate batches (integrated graphics share system memory).
* CPU: PyTorch gets the physical cores minus those Vaanam uses for reading / decoding RAW files.
FP16 is used for inference only; if a model rejects it, Vaanam switches that model back to FP32 by itself.
"""
from __future__ import annotations

import contextlib
import os


def cpu_workers(s: dict | None = None) -> int:
    """Threads for reading / decoding RAW previews (JPEG decoding releases Python's lock, so this scales)."""
    n = int((s or {}).get("workers", 0) or 0)
    if n > 0:
        return n
    return max(2, min(12, (os.cpu_count() or 4) - 1))


def ram_gb() -> float:
    """Installed memory in GB (0 if unknown)."""
    try:
        if os.name == "nt":
            import ctypes

            class MemStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = MemStatus()
            st.dwLength = ctypes.sizeof(MemStatus)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                return st.ullTotalPhys / 2**30
            return 0.0
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30
    except (OSError, ValueError, AttributeError):
        return 0.0


def light_mode(s: dict, device: str = "cpu") -> str:
    """'' for full quality, otherwise why the light settings are used (slow PC without a usable GPU)."""
    mode = (s.get("performance_mode") or "auto").lower()
    if mode == "full":
        return ""
    if mode == "light":
        return "chosen in More settings"
    if device not in ("cpu", ""):
        return ""
    cores, ram = os.cpu_count() or 4, ram_gb()
    if cores <= 4 or (0 < ram < 12):
        return f"this PC has {cores} processor threads and {ram:.0f} GB memory, and no graphics card the AI can use"
    return ""


def gpu_device() -> str:
    """'cuda' / 'xpu' / 'mps' when a graphics card PyTorch can use is present, else 'cpu' (no test run)."""
    try:
        import torch
    except ImportError:
        return "cpu"
    try:
        if torch.cuda.is_available():
            return "cuda"
        if getattr(torch, "xpu", None) is not None and torch.xpu.is_available():
            return "xpu"
        if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            return "mps"
    except Exception:
        pass
    return "cpu"


LIGHT = {"keyframes_per_burst": 1, "md_image_size": 640, "preview_max_size": 1536}


def apply_light_mode(s: dict, device: str | None = None) -> tuple[dict, str]:
    """Settings for this run: on a slow PC (or when chosen) fewer keyframes per burst, a smaller MegaDetector
    input and smaller previews - roughly twice as fast, slightly less sharp-eyed for tiny distant birds."""
    reason = light_mode(s, device if device is not None else gpu_device())
    if not reason:
        return s, ""
    out = dict(s)
    out["keyframes_per_burst"] = min(int(s.get("keyframes_per_burst", 2) or 2), LIGHT["keyframes_per_burst"])
    if not int(s.get("md_image_size", 0) or 0):
        out["md_image_size"] = LIGHT["md_image_size"]
    out["preview_max_size"] = min(int(s.get("preview_max_size", 2048) or 2048), LIGHT["preview_max_size"])
    return out, reason


def _probe(torch, device: str) -> str:
    """Run a tiny calculation on the GPU: '' if it works, otherwise the error (e.g. a card too old for this
    PyTorch build: "no kernel image is available")."""
    try:
        x = torch.randn(64, 64, device=device)
        float((x @ x).sum().item())
        return ""
    except Exception as e:   # noqa: BLE001 - any failure means: do not use this GPU
        return f"{e.__class__.__name__}: {str(e).splitlines()[0][:160]}"


def disable_gpu(torch) -> None:
    """Make every library (BioCLIP, MegaDetector) see no GPU, so all of them use the processor."""
    try:
        torch.cuda.is_available = lambda: False
    except Exception:
        pass
    xpu = getattr(torch, "xpu", None)
    if xpu is not None:
        try:
            xpu.is_available = lambda: False
        except Exception:
            pass


def setup(pref: str = "auto", precision: str = "auto", log=print) -> dict:
    """Returns {'device', 'name', 'amp' (torch dtype or None), 'batch', 'md_size'}. A graphics card that fails
    a quick test run is not used: everything then runs on the processor (with a message in the log)."""
    import torch
    want = (pref or "auto").lower()
    for dev, ok in (("cuda", lambda: torch.cuda.is_available()),
                    ("xpu", lambda: getattr(torch, "xpu", None) is not None and torch.xpu.is_available())):
        try:
            present = want in ("auto", dev) and ok()
        except Exception:
            present = False
        if present:
            err = _probe(torch, dev)
            if err:
                log(f"The graphics card cannot run the AI ({err}) - using the processor instead. "
                    f"Updating the graphics driver, or reinstalling, may fix this.")
                disable_gpu(torch)
                if want == dev:
                    want = "cpu"
    info = {"device": "cpu", "name": "CPU", "amp": None, "batch": 8, "md_size": 960}
    xpu = getattr(torch, "xpu", None)
    if want in ("auto", "cuda") and torch.cuda.is_available():
        props = torch.cuda.get_device_properties(0)
        gb = props.total_memory / 2**30
        info.update(device="cuda", name=f"{props.name} ({gb:.0f} GB)", md_size=1280,
                    batch=64 if gb >= 12 else 32 if gb >= 6 else 16 if gb >= 3.5 else 8)
        torch.backends.cudnn.benchmark = True
        torch.backends.cuda.matmul.allow_tf32 = True
        torch.backends.cudnn.allow_tf32 = True
        if precision != "fp32":
            info["amp"] = torch.float16
    elif want in ("auto", "xpu") and xpu is not None and xpu.is_available():
        try:
            name = xpu.get_device_name(0)
        except Exception:
            name = "Intel GPU"
        info.update(device="xpu", name=name, batch=16, md_size=960)
        if precision != "fp32":
            info["amp"] = torch.float16
    elif want in ("auto", "mps") and getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        info.update(device="mps", name="Apple GPU", batch=16, md_size=1280)
    else:
        if want not in ("auto", "cpu"):
            log(f"Requested device '{pref}' is not available - using the CPU.")
        cores = os.cpu_count() or 4
        decode = cpu_workers()
        torch.set_num_threads(max(1, min(cores, cores - decode // 2)))
        info.update(name=f"CPU ({cores} threads, {torch.get_num_threads()} for AI)")
    try:
        torch.set_float32_matmul_precision("high")
    except Exception:
        pass
    return info


def inference(info: dict):
    """Context for fast inference: no autograd bookkeeping, mixed precision where it helps."""
    import torch
    stack = contextlib.ExitStack()
    stack.enter_context(torch.inference_mode())
    if info.get("amp") is not None:
        stack.enter_context(torch.autocast(device_type=info["device"], dtype=info["amp"]))
    return stack


def shrink(img, longest: int):
    """Downscale before handing an image to a model that will resize it anyway (saves CPU time)."""
    if img is None or max(img.size) <= longest:
        return img
    im = img.copy()
    im.thumbnail((longest, longest), reducing_gap=2.0)
    return im
