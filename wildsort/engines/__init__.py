# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Recognition engines. Add a new engine by subclassing Engine and registering it here."""
from __future__ import annotations

from .base import Engine


_offline_cache: dict = {}


def create(name: str, settings: dict, log=print) -> Engine:
    name = (name or "offline").lower()
    if name == "offline":
        # loading the models takes a while, so keep them loaded between runs in the app
        from .offline import OfflineEngine
        key = (settings.get("device"), settings.get("scene_model"))   # species lists are applied per photo
        eng = _offline_cache.get(key)
        if eng is None:
            _offline_cache.clear()
            eng = _offline_cache[key] = OfflineEngine(settings, log)
        eng.settings, eng.log = settings, log
        return eng
    if name in ("gemini", "claude"):
        from .cloud import CloudEngine
        return CloudEngine(name, settings, log)
    raise ValueError(f"Unknown engine: {name}")


ENGINE_CHOICES = [
    ("offline", "Offline - BioCLIP 2 on this PC (free, private)"),
    ("hybrid", "Smart Hybrid - local on everything, cloud only for the unsure ~5-10%"),
    ("gemini", "Cloud - Google Gemini (API key needed)"),
    ("claude", "Cloud - Anthropic Claude (API key needed)"),
]
