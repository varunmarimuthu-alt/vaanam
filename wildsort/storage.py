# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""How much disk space Vaanam uses, part by part - and freeing it.

The photos of each guess downloaded for review are temporary: they are deleted after Finalise (and with
"Delete review photos"). The species index (the species lists, eBird data, Tamil names) is never deleted."""
from __future__ import annotations

import shutil
from pathlib import Path

from .settings import APP_DIR, USER_DIR


def _size(path: Path) -> int:
    path = Path(path)
    if not path.exists():
        return 0
    if path.is_file():
        return path.stat().st_size
    total = 0
    for p in path.rglob("*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            pass
    return total


def parts() -> list[tuple[str, str, list[Path], bool]]:
    """(key, name, paths, can be freed). Species index first: it is kept for good."""
    from . import previewcache
    u = Path(USER_DIR)
    return [
        ("index", "Species index (lists of your places, eBird, Tamil names) - always kept",
         [u / "checklists", u / "ebird", u / "names", u / "learning"], False),
        ("review", "Photos of each guess, downloaded for review", [u / "refphotos"], True),
        ("previews", "Preview cache (thumbnails of your RAWs)", [previewcache.cache_dir()], True),
        ("models", "Offline AI models (BioCLIP, MegaDetector)", [u / "models", Path(APP_DIR) / ".cache"], False),
        ("logs", "Error logs", [u / "Error logs", u / "logs"], False),
    ]


def usage() -> dict:
    """{"parts": [(key, name, bytes, can_free)], "total": bytes}. Reads the disk: run it in the background."""
    rows, seen = [], set()
    for key, name, paths, free in parts():
        n = 0
        for p in paths:
            rp = str(Path(p).resolve())
            if rp in seen:
                continue
            seen.add(rp)
            n += _size(p)
        rows.append((key, name, n, free))
    return {"parts": rows, "total": sum(r[2] for r in rows)}


def human(n: float) -> str:
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("bytes", "KB") else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def clear_review_photos(folder: Path | None = None) -> int:
    """Delete the downloaded photos of each guess (they come back from iNaturalist when needed).
    The name look-ups (names.json) stay. Returns the bytes freed."""
    d = Path(folder) if folder else Path(USER_DIR) / "refphotos"
    if not d.exists():
        return 0
    freed = 0
    for p in d.iterdir():
        if p.is_file() and p.name != "names.json" and p.suffix.lower() in (".jpg", ".json", ".none", ".jpeg", ".png"):
            try:
                freed += p.stat().st_size
                p.unlink()
            except OSError:
                pass
    return freed


def clear_previews() -> int:
    from . import previewcache
    d = previewcache.cache_dir()
    n = _size(d)
    shutil.rmtree(d, ignore_errors=True)
    return n
