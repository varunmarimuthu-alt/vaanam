# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Install the offline AI later, from inside the app (for an 'online only' installation).

Same steps as setup.bat in full mode: PyTorch (the NVIDIA GPU build if an NVIDIA card is present), then
BioCLIP 2 and MegaDetector, all into Vaanam's own Python environment, with downloads kept in the
Vaanam folder. Models (about 5 GB) download on first use or with 'Download models now'.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

from . import APP_DIR
from .capabilities import set_install_mode

CUDA_INDEX = "https://download.pytorch.org/whl/cu128"       # RTX 20-series and newer (incl. RTX 50 / Blackwell)
CUDA_OLD_INDEX = "https://download.pytorch.org/whl/cu126"   # older cards (GTX 900 / 10-series) and older drivers
XPU_INDEX = "https://download.pytorch.org/whl/xpu"      # Intel Arc and Core Ultra (Arc) graphics, PyTorch 2.5+
CPU_INDEX = "https://download.pytorch.org/whl/cpu"


def gpu_names() -> list[str]:
    """Names of the graphics adapters (Windows); [] elsewhere or on error."""
    if not sys.platform.startswith("win"):
        return []
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command",
                              "(Get-CimInstance Win32_VideoController).Name"], capture_output=True, text=True,
                             timeout=20, creationflags=0x08000000)
        return [ln.strip() for ln in out.stdout.splitlines() if ln.strip()]
    except Exception:
        return []


def nvidia_compute_capability() -> str:
    """e.g. '12.0' for an RTX 5070 Ti, '6.1' for a GTX 1080; '' if unknown."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return ""
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        out = subprocess.run([exe, "--query-gpu=compute_cap", "--format=csv,noheader"], capture_output=True,
                             text=True, timeout=20, creationflags=flags).stdout
        return out.strip().splitlines()[0].strip() if out.strip() else ""
    except Exception:
        return ""


def cuda_index() -> str:
    """The newest CUDA build for cards of compute capability 7.0+, the previous one for older cards."""
    cap = nvidia_compute_capability()
    try:
        return CUDA_INDEX if float(cap) >= 7.0 else CUDA_OLD_INDEX
    except ValueError:
        return CUDA_OLD_INDEX       # unknown (very old driver): the build that supports the most cards


def detect_gpu() -> str:
    """'nvidia' | 'intel' (Arc / Core Ultra with Arc graphics) | 'none'."""
    if shutil.which("nvidia-smi") and sys.platform != "darwin":
        return "nvidia"
    names = " | ".join(gpu_names()).lower()
    if "nvidia" in names:
        return "nvidia"
    if "intel" in names and "arc" in names:
        return "intel"
    return "none"


def _env() -> dict:
    env = dict(os.environ)
    cache = APP_DIR / ".cache"
    (cache / "tmp").mkdir(parents=True, exist_ok=True)
    env["PIP_CACHE_DIR"] = str(cache / "pip")          # keep downloads on the Vaanam drive, not C:
    env["TEMP"] = env["TMP"] = str(cache / "tmp")
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    return env


def _python() -> str:
    """The console python next to pythonw (pip output needs a real interpreter, not pythonw)."""
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):
        cand = exe[:-len("pythonw.exe")] + "python.exe"
        if os.path.exists(cand):
            return cand
    return exe


def steps(gpu=None) -> list[list[str]]:
    """gpu: 'nvidia' | 'intel' | 'none' (True / False also accepted: NVIDIA or not)."""
    if gpu is None:
        gpu = detect_gpu()
    if gpu is True:
        gpu = "nvidia"
    elif gpu is False:
        gpu = "none"
    py = _python()
    torch = [py, "-m", "pip", "install", "--upgrade", "torch", "torchvision"]
    if sys.platform.startswith("win") or sys.platform.startswith("linux"):
        index = cuda_index() if gpu == "nvidia" else {"intel": XPU_INDEX}.get(gpu, CPU_INDEX)
        torch += ["--index-url", index]
    return [torch, [py, "-m", "pip", "install", "--upgrade", "-r", str(APP_DIR / "requirements-offline.txt")]]


def install_offline(log=print, runner=None) -> bool:
    """Run the install steps, streaming pip's output to log(). Returns True on success."""
    run = runner or _run
    for cmd in steps():
        log("$ " + " ".join(os.path.basename(c) if i == 0 else c for i, c in enumerate(cmd)))
        if run(cmd, log) != 0:
            log("Installation stopped: see the messages above. Nothing in your photos was changed.")
            return False
    from .capabilities import install_mode
    set_install_mode("offline" if install_mode() == "offline" else "hybrid")
    log("Offline AI installed. Restart Vaanam to use it.")
    return True


def _run(cmd, log) -> int:
    flags = 0x08000000 if sys.platform.startswith("win") else 0     # CREATE_NO_WINDOW
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=_env(),
                         cwd=str(APP_DIR), creationflags=flags, errors="replace")
    for line in p.stdout:
        line = line.rstrip()
        if line:
            log(line)
    return p.wait()
