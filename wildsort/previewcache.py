# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Preview cache: each RAW is opened and its embedded preview decoded ONCE.

The camera's embedded JPEG (often 24-45 MP) is decoded a single time, reduced to 2560 px, rotated upright
and saved as a small JPEG in user_data/cache/previews. Burst keyframe picking, MegaDetector, the species AI,
the grid thumbnails and the viewer then all read that small file (about 10x less work) instead of re-opening
the RAW. Entries are keyed on the file's path, size and modification time, so an edited or replaced RAW is
never served from a stale preview. The cache is size-limited (oldest entries go first).
"""
from __future__ import annotations

import hashlib
import os
import threading
from pathlib import Path

from .settings import USER_DIR

SIZE = 2560                    # longest side kept: fills a 1440p screen; the pipeline uses <= 2048
QUALITY = 88
_state = {"enabled": True, "limit_gb": 4.0, "full": "reset", "dir": None}
_lock = threading.Lock()


def configure(s: dict) -> None:
    _state["enabled"] = bool(s.get("preview_cache", True))
    _state["limit_gb"] = float(s.get("preview_cache_gb", 4.0) or 0)
    _state["full"] = "oldest" if s.get("preview_cache_full") == "oldest" else "reset"


def cache_dir() -> Path:
    return Path(_state["dir"]) if _state["dir"] else Path(USER_DIR) / "cache" / "previews"


def _key(path: Path) -> str | None:
    try:
        st = os.stat(path)
    except OSError:
        return None
    raw = f"{os.path.normcase(str(Path(path).resolve()))}|{st.st_size}|{st.st_mtime_ns}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:24]


def _file(key: str) -> Path:
    return cache_dir() / key[:2] / f"{key}.jpg"


def get(path: Path):
    """(PIL image, not yet decoded; (full width, full height)) or None."""
    if not _state["enabled"]:
        return None
    key = _key(path)
    if key is None:
        return None
    f = _file(key)
    if not f.exists():
        return None
    try:
        from PIL import Image
        img = Image.open(f)
        w, h = (int(x) for x in img.info.get("comment", b"0 0").decode().split()[:2])
        return img, (w or img.width, h or img.height)
    except Exception:
        return None


def put(path: Path, img, full_size) -> None:
    """Store an upright RGB preview (any size; reduced to SIZE)."""
    if not _state["enabled"]:
        return
    key = _key(path)
    if key is None:
        return
    f = _file(key)
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        im = img if max(img.size) <= SIZE else img.copy()
        if max(im.size) > SIZE:
            im.thumbnail((SIZE, SIZE))
        tmp = f.with_name(f"{f.stem}.{threading.get_ident()}.tmp")
        im.convert("RGB").save(tmp, "JPEG", quality=QUALITY, comment=f"{full_size[0]} {full_size[1]}".encode())
        os.replace(tmp, f)
    except OSError:
        pass


def prune(limit_gb: float | None = None, mode: str | None = None) -> int:
    """Keep the cache within its limit. Runs at start-up and after a run, never during one.
    mode "reset": once the limit is passed, the whole cache is emptied and starts again.
    mode "oldest": the least recently used previews are removed until it fits.
    Returns the number of files removed."""
    limit = (limit_gb if limit_gb is not None else _state["limit_gb"]) * 2**30
    if limit <= 0:
        return 0
    mode = mode or _state["full"]
    with _lock:
        files = []
        for p in list(cache_dir().glob("*/*.jpg")) + list(cache_dir().glob("*/*.meta")):
            try:
                st = p.stat()
                files.append((st.st_atime if st.st_atime > st.st_mtime else st.st_mtime, st.st_size, p))
            except OSError:
                continue
        total = sum(f[1] for f in files)
        if total > limit and mode == "reset":
            import shutil
            shutil.rmtree(cache_dir(), ignore_errors=True)
            return len(files)
        removed = 0
        for _t, size, p in sorted(files):
            if total <= limit:
                break
            try:
                p.unlink()
                total -= size
                removed += 1
            except OSError:
                continue
        return removed


def size_bytes() -> int:
    return sum(p.stat().st_size for p in cache_dir().glob("*/*.jpg") if p.exists())


def clear() -> None:
    import shutil
    shutil.rmtree(cache_dir(), ignore_errors=True)


# ---------------------------------------------------------------- capture time / GPS cache
def get_meta(path: Path):
    """(datetime | None, (lat, lon) | None, source) stored for this exact file, or None."""
    if not _state["enabled"]:
        return None
    key = _key(path)
    if key is None:
        return None
    try:
        import json
        from datetime import datetime
        d = json.loads((cache_dir() / key[:2] / f"{key}.meta").read_text(encoding="utf-8"))
        dt = datetime.fromisoformat(d["dt"]) if d.get("dt") else None
        gps = tuple(d["gps"]) if d.get("gps") else None
        return dt, gps, d.get("src", "")
    except (OSError, ValueError, KeyError, TypeError):
        return None


def put_meta(path: Path, dt, gps, src: str) -> None:
    if not _state["enabled"]:
        return
    key = _key(path)
    if key is None:
        return
    import json
    f = cache_dir() / key[:2] / f"{key}.meta"
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{f.stem}.{threading.get_ident()}.mtmp")
        tmp.write_text(json.dumps({"dt": dt.isoformat() if dt else "", "gps": list(gps) if gps else None,
                                   "src": src}), encoding="utf-8")
        os.replace(tmp, f)
    except OSError:
        pass
