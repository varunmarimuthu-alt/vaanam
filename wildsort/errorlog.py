# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""The error log: always on, one file per day in user_data/Error logs.

It records what the app did (the Activity log), every warning and error, Python errors that were not
caught (in any thread), Qt's own warnings, and - via faulthandler - the Python stack of a hard crash
(a crash inside a native library such as a graphics driver, LibRaw or PyTorch), which normally leaves
no trace at all. A start marker tells the next start that Vaanam did not close normally, so it can say
so and point you to the log. Logs older than 60 days are removed."""
from __future__ import annotations

import faulthandler
import logging
import os
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from .settings import USER_DIR

DIR = USER_DIR / "Error logs"
KEEP_DAYS = 60
MARKER = USER_DIR / "running.json"
log = logging.getLogger("vaanam")
_crash_file = None
_ready = False


_name = "vaanam"


def today_file(name: str = "") -> Path:
    return DIR / f"{name or _name}-{datetime.now():%Y-%m-%d}.log"


def crash_file(name: str = "") -> Path:
    n = name or _name
    return DIR / ("hard-crashes.log" if n == "vaanam" else f"hard-crashes-{n}.log")


def setup(version: str = "", name: str = "vaanam") -> Path:
    """Start the error log (safe to call more than once). `name`: vaanam (the window) or worker."""
    global _crash_file, _ready, _name
    if _ready:
        return today_file()
    _name = name
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        cutoff = time.time() - KEEP_DAYS * 86400
        for p in [*DIR.glob("vaanam-*.log"), *DIR.glob("worker-*.log")]:
            try:
                if p.stat().st_mtime < cutoff:
                    p.unlink()
            except OSError:
                pass
        h = logging.FileHandler(today_file(), encoding="utf-8", errors="replace")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(threadName)s: %(message)s"))
        log.addHandler(h)
        log.setLevel(logging.INFO)
        log.propagate = False
        _crash_file = open(crash_file(), "a", encoding="utf-8", buffering=1)
        _crash_file.write(f"\n--- start {datetime.now():%Y-%m-%d %H:%M:%S} Vaanam {version} pid {os.getpid()} ---\n")
        faulthandler.enable(file=_crash_file, all_threads=True)      # stacks of hard crashes
    except OSError:
        return today_file()
    sys.excepthook = _excepthook
    threading.excepthook = lambda a: _excepthook(a.exc_type, a.exc_value, a.exc_traceback, a.thread)
    log.info("Vaanam %s %s started (Python %s, %s)", version, "worker" if name == "worker" else "window",
             sys.version.split()[0], sys.platform)
    _ready = True
    return today_file()


def _excepthook(etype, value, tb, thread=None):
    import traceback
    text = "".join(traceback.format_exception(etype, value, tb))
    log.error("Uncaught error%s:\n%s", f" in thread {thread.name}" if thread else "", text)
    try:
        sys.__stderr__ and sys.__stderr__.write(text)
    except Exception:
        pass


def qt_message_handler(mode, context, message):
    """Qt's own warnings (installed with qInstallMessageHandler)."""
    name = str(mode).split(".")[-1].lower()
    level = logging.ERROR if ("critical" in name or "fatal" in name) else \
        (logging.WARNING if "warning" in name else logging.INFO)
    if level >= logging.WARNING:
        log.log(level, "Qt: %s", message)


def activity(msg: str) -> None:
    """A line of the Activity log (errors are marked)."""
    low = str(msg).lower()
    bad = any(w in low for w in ("error", "failed", "traceback", "could not", "exception"))
    log.log(logging.WARNING if bad else logging.INFO, "%s", msg)


# ---------------------------------------------------------------- did the last run end normally?

def mark_running(version: str = "") -> dict | None:
    """Write the start marker. Returns the previous marker if Vaanam did not close normally."""
    import json
    prev = None
    try:
        prev = json.loads(MARKER.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        prev = None
    try:
        MARKER.parent.mkdir(parents=True, exist_ok=True)
        MARKER.write_text(json.dumps({"pid": os.getpid(), "started": time.time(), "version": version,
                                      "exe": sys.executable}), encoding="utf-8")
    except OSError:
        pass
    return prev


def restore_marker(prev: dict) -> None:
    """Leave the marker of the Vaanam that is still running (this start was cancelled)."""
    import json
    try:
        MARKER.write_text(json.dumps(prev), encoding="utf-8")
    except OSError:
        pass


def mark_closed() -> None:
    try:
        MARKER.unlink()
    except OSError:
        pass
    log.info("Vaanam closed normally.")


def pid_alive(pid: int) -> bool:
    """Is that process still running (and a Python)? Never sends it a signal."""
    if not pid or pid == os.getpid():
        return False
    if sys.platform.startswith("win"):
        import ctypes
        from ctypes import wintypes
        k = ctypes.windll.kernel32
        h = k.OpenProcess(0x1000, False, int(pid))          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            code = wintypes.DWORD()
            if not k.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != 259:   # STILL_ACTIVE
                return False
            buf = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(1024)
            if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return "python" in Path(buf.value).name.lower()
            return True
        finally:
            k.CloseHandle(h)
    try:
        exe = os.readlink(f"/proc/{int(pid)}/exe")
        return "python" in Path(exe).name.lower()
    except OSError:
        return False


def end_process(pid: int) -> bool:
    """Close a stuck earlier Vaanam (and the helper processes it started)."""
    import subprocess
    try:
        if sys.platform.startswith("win"):
            r = subprocess.run(["taskkill", "/PID", str(int(pid)), "/T", "/F"], capture_output=True, timeout=30,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return r.returncode == 0
        os.kill(int(pid), 15)
        return True
    except Exception as e:
        log.warning("Could not close the earlier Vaanam (pid %s): %s", pid, e)
        return False


def end_orphan_browsers(app_dir: Path) -> int:
    """Chromium helper processes (QtWebEngineProcess) left behind by 0.19's built-in browser."""
    if not sys.platform.startswith("win"):
        return 0
    import subprocess
    ps = ("Get-Process QtWebEngineProcess -ErrorAction SilentlyContinue | Where-Object { $_.Path -like '"
          + str(app_dir).replace("'", "''") + "*' } | ForEach-Object { Stop-Process -Id $_.Id -Force; 1 }")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                           timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        n = len([x for x in (r.stdout or "").split() if x.strip() == "1"])
        if n:
            log.info("Closed %s leftover browser helper process(es).", n)
        return n
    except Exception:
        return 0


def last_crash_text(max_chars: int = 3000, name: str = "vaanam", latest: bool = False) -> str:
    """The end of the hard-crash log (for the message after a crash)."""
    try:
        t = crash_file(name).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    parts = t.split("\n--- start ")
    prev = parts[-1] if latest else (parts[-2] if len(parts) >= 2 else "")
    body = prev.split("\n", 1)[1].strip() if "\n" in prev else ""
    return body[-max_chars:]
