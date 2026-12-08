# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Vaanam - camera-agnostic wildlife RAW photo sorter."""
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
try:
    __version__ = (APP_DIR / "VERSION").read_text(encoding="utf-8").strip()
except OSError:
    __version__ = "0.0.0"


def _quiet_third_party() -> None:
    """Hide harmless library warnings that look alarming in the setup window and the log."""
    import logging
    import os
    import warnings
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")   # Windows without Developer Mode: fine
    warnings.filterwarnings("ignore", message=".*cache-system uses symlinks.*")
    warnings.filterwarnings("ignore", message=".*unauthenticated requests to the HF Hub.*")
    for name in ("torch.utils.flop_counter",          # "triton not found" (Triton is Linux-only; not used)
                 "huggingface_hub.utils._http", "huggingface_hub.file_download"):
        logging.getLogger(name).setLevel(logging.ERROR)


_quiet_third_party()
