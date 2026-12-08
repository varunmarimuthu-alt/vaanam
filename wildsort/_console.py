# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Make the app safe to run without a console window.

The desktop shortcut starts Vaanam with pythonw.exe, which has no console, so
sys.stdout and sys.stderr are None. Libraries that print progress bars (Hugging Face
model downloads, MegaDetector, tqdm) then crash with
"'NoneType' object has no attribute 'write'". Point those streams at a log file instead.
"""
from __future__ import annotations

import os
import sys


def ensure_streams() -> None:
    # quieter downloads; the app shows its own status messages
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    os.environ.setdefault("TQDM_DISABLE", "1")
    if sys.stdout is not None and sys.stderr is not None:
        return
    stream = None
    try:
        from .settings import USER_DIR
        logs = USER_DIR / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        log = logs / "wildsort.log"
        try:   # keep the log small: start a new one past 5 MB (previous one kept as wildsort.old.log)
            if log.stat().st_size > 5 * 2**20:
                os.replace(log, logs / "wildsort.old.log")
        except OSError:
            pass
        stream = open(log, "a", encoding="utf-8", buffering=1, errors="replace")
    except OSError:
        stream = open(os.devnull, "w", encoding="utf-8")
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream
