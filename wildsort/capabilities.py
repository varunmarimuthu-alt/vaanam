# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""What this installation can do: offline AI installed? which cloud AI has a key? install mode?"""
from __future__ import annotations

import importlib
import importlib.util

from .settings import USER_DIR

OFFLINE_MODULES = ("torch", "bioclip")      # MegaDetector is checked separately (it is optional within offline)
MODE_FILE = "install_mode.txt"              # written by setup.bat / setup.sh / the in-app installer


def _has(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def offline_available() -> bool:
    importlib.invalidate_caches()
    return all(_has(m) for m in OFFLINE_MODULES)


def megadetector_available() -> bool:
    importlib.invalidate_caches()
    return _has("megadetector") or _has("PytorchWildlife")


MODES = {   # installation types offered by the install manager
    "hybrid": "Hybrid - offline AI on this PC + cloud AI when you add a key",
    "offline": "Offline only - everything on this PC, nothing is sent to the internet for identification",
    "online": "Online only - cloud AI (Gemini or Claude) only, small download",
}


def install_mode() -> str:
    """'hybrid', 'offline' or 'online' (chosen at install time). 'full' (before 0.13) means hybrid."""
    try:
        mode = (USER_DIR / MODE_FILE).read_text(encoding="utf-8").strip().lower()
    except OSError:
        mode = ""
    if mode == "full":
        mode = "hybrid"
    if mode not in MODES:
        mode = "hybrid" if offline_available() else "online"
    return mode


def cloud_allowed() -> bool:
    """False in an offline-only installation: no photo is ever sent to a cloud AI."""
    return install_mode() != "offline"


def set_install_mode(mode: str) -> None:
    USER_DIR.mkdir(parents=True, exist_ok=True)
    (USER_DIR / MODE_FILE).write_text(mode, encoding="utf-8")


def cloud_provider(s: dict) -> str:
    """The cloud AI to use: the preferred one if it has a key, else whichever has a key, else ''."""
    if not cloud_allowed():
        return ""
    preferred = s.get("hybrid_cloud", "gemini")
    for p in (preferred, "gemini", "claude"):
        if s.get(f"{p}_api_key"):
            return p
    return ""
