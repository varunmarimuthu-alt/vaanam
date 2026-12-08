# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Reference photos of look-alike species (from iNaturalist), shown next to the AI's guesses so you can tell
similar species apart quickly. Downloaded once per species into user_data/refphotos, with the photographer's
attribution and licence kept beside each picture."""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .settings import USER_DIR

DIR = USER_DIR / "refphotos"
API = "https://api.inaturalist.org/v1/taxa"
USER_AGENT = "Vaanam (wildlife photo sorter)"


def _slug(scientific: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", scientific.strip().lower()).strip("_")


def cached(scientific: str, folder: Path | None = None) -> tuple[Path | None, str]:
    """(picture, attribution) if downloaded before, else (None, "")."""
    d = Path(folder) if folder else DIR
    if not scientific:
        return None, ""
    pic = d / f"{_slug(scientific)}.jpg"
    meta = d / f"{_slug(scientific)}.json"
    if pic.exists():
        try:
            return pic, json.loads(meta.read_text(encoding="utf-8")).get("attribution", "")
        except (OSError, ValueError):
            return pic, ""
    return None, ""


def missing(scientifics, folder: Path | None = None) -> list[str]:
    d = Path(folder) if folder else DIR
    out = []
    for s in scientifics:
        if s and not (d / f"{_slug(s)}.jpg").exists() and not (d / f"{_slug(s)}.none").exists():
            out.append(s)
    return sorted(set(out))


def fetch(scientifics, folder: Path | None = None, session=None) -> int:
    """Download a reference photo for each species not cached yet. Returns how many were added."""
    d = Path(folder) if folder else DIR
    todo = missing(scientifics, d)
    if not todo:
        return 0
    if session is None:
        import requests
        session = requests.Session()
        session.headers["User-Agent"] = USER_AGENT
    d.mkdir(parents=True, exist_ok=True)
    added = 0
    for sci in todo:
        try:
            r = session.get(API, params={"q": sci, "rank": "species,subspecies", "per_page": 5}, timeout=30)
            r.raise_for_status()
            photo = None
            for t in r.json().get("results") or []:
                if (t.get("name") or "").lower() == sci.lower():
                    photo = t.get("default_photo") or None
                    break
            if not photo or not (photo.get("medium_url") or photo.get("url")):
                (d / f"{_slug(sci)}.none").write_text("", encoding="utf-8")
                continue
            img = session.get(photo.get("medium_url") or photo["url"], timeout=30)
            img.raise_for_status()
            (d / f"{_slug(sci)}.jpg").write_bytes(img.content)
            (d / f"{_slug(sci)}.json").write_text(json.dumps({
                "attribution": photo.get("attribution") or "", "license": photo.get("license_code") or "",
                "source": "iNaturalist"}), encoding="utf-8")
            added += 1
            time.sleep(1.0)            # iNaturalist asks for about one request per second
        except Exception:
            break                      # offline or rate limited: try again next time
    return added


# ---------------------------------------------------------------- photos of each guess (review)
# Up to MAX_PHOTOS pictures per species: 3 at first, 3 more with "More photos". Kept in user_data/refphotos as
# <slug>_1.jpg ... with <slug>.set.json = {"credits": [...], "available": how many iNaturalist has}.

MAX_PHOTOS = 6


def _set_info(d: Path, slug: str) -> dict | None:
    try:
        return json.loads((d / f"{slug}.set.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def cached_set(scientific: str, folder: Path | None = None, n: int = 3) -> list[tuple[Path, str]]:
    """Up to n reference photos [(picture, credit)] already downloaded for this species."""
    d = Path(folder) if folder else DIR
    if not scientific:
        return []
    slug = _slug(scientific)
    credits = (_set_info(d, slug) or {}).get("credits", [])
    out = []
    for i in range(n):
        p = d / f"{slug}_{i + 1}.jpg"
        if p.exists():
            out.append((p, credits[i] if i < len(credits) else ""))
    if not out:
        pic, credit = cached(scientific, d)
        if pic is not None:
            out.append((pic, credit))
    return out


def has_set(scientific: str, folder: Path | None = None, n: int = 3) -> bool:
    """True when n photos are here - or all that iNaturalist has, if it has fewer (0 for an unknown name)."""
    d = Path(folder) if folder else DIR
    info = _set_info(d, _slug(scientific))
    if info is None:
        return False
    have = sum(1 for i in range(n) if (d / f"{_slug(scientific)}_{i + 1}.jpg").exists())
    return have >= n or have >= int(info.get("available", n if n <= 3 else 99))


def missing_sets(scientifics, folder: Path | None = None, n: int = 3) -> list[str]:
    """Species without their n photos yet, in the order given (the nearest photo's first)."""
    return [s for s in dict.fromkeys(scientifics) if s and not has_set(s, folder, n)]


def fetch_sets(scientifics, folder: Path | None = None, session=None, n: int = 3, on_each=None) -> int:
    """Download up to n representative photos (iNaturalist's chosen photos of the taxon) per species, in the
    order given; photos already here are kept. on_each(scientific, state) after every species, state being
    "ok", "none" (iNaturalist has no photo of it) or "offline". Returns how many species got new photos."""
    d = Path(folder) if folder else DIR
    n = max(1, min(int(n), MAX_PHOTOS))
    todo = [s for s in dict.fromkeys(scientifics) if s and not has_set(s, d, n)]
    if not todo:
        return 0
    if session is None:
        import requests
        session = requests.Session()
        session.headers["User-Agent"] = USER_AGENT
    d.mkdir(parents=True, exist_ok=True)
    added = 0
    for k, sci in enumerate(todo):
        try:
            r = session.get(API, params={"q": sci, "rank": "species,subspecies", "per_page": 5}, timeout=30)
            r.raise_for_status()
            tid = next((t.get("id") for t in r.json().get("results") or []
                        if (t.get("name") or "").lower() == sci.lower()), None)
            photos = []
            if tid:
                r = session.get(f"{API}/{tid}", timeout=30)
                r.raise_for_status()
                res = (r.json().get("results") or [{}])[0]
                photos = [tp.get("photo") or {} for tp in res.get("taxon_photos") or []]
                photos = [ph for ph in photos if ph.get("medium_url") or ph.get("url")]
                if not photos and res.get("default_photo"):
                    photos = [res["default_photo"]]
            slug = _slug(sci)
            credits = list((_set_info(d, slug) or {}).get("credits", []))
            got = 0
            for i, ph in enumerate(photos[:n]):
                pic = d / f"{slug}_{i + 1}.jpg"
                if not pic.exists():
                    img = session.get(ph.get("medium_url") or ph["url"], timeout=30)
                    img.raise_for_status()
                    pic.write_bytes(img.content)
                    got += 1
                    time.sleep(0.5)
                while len(credits) <= i:
                    credits.append("")
                credits[i] = ph.get("attribution") or credits[i]
            (d / f"{slug}.set.json").write_text(json.dumps({"credits": credits, "available": len(photos),
                                                            "source": "iNaturalist"}), encoding="utf-8")
            added += bool(got)
            if on_each:
                on_each(sci, "ok" if photos else "none")
            if k + 1 < len(todo):
                time.sleep(1.0)        # iNaturalist asks for about one request per second
        except Exception:
            if on_each:                # offline or rate limited: the rest are tried again next time
                for s in todo[k:]:
                    on_each(s, "offline")
            break
    return added


# ---------------------------------------------------------------- a name you typed -> the species

def resolve(query: str, folder: Path | None = None, session=None) -> tuple[str, str] | None:
    """(scientific, common) for a typed name - English, scientific or 'Common (Scientific)' - using
    iNaturalist's name search; remembered in names.json. None if nothing matches (or offline)."""
    q = (query or "").strip()
    if not q:
        return None
    if "(" in q and q.endswith(")"):
        q = q[q.rfind("(") + 1:-1].strip() or q
    d = Path(folder) if folder else DIR
    memo_file = d / "names.json"
    try:
        memo = json.loads(memo_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        memo = {}
    key = q.lower()
    if key in memo:
        hit = memo[key]
        return (hit[0], hit[1]) if hit else None
    if session is None:
        import requests
        session = requests.Session()
        session.headers["User-Agent"] = USER_AGENT
    try:
        r = session.get(f"{API}/autocomplete", params={"q": q, "per_page": 10}, timeout=30)
        r.raise_for_status()
        results = [t for t in r.json().get("results") or [] if t.get("rank") in ("species", "subspecies")]
    except Exception:
        return None                    # offline: not remembered, asked again next time
    best = next((t for t in results if (t.get("name") or "").lower() == key
                 or (t.get("preferred_common_name") or "").lower() == key), results[0] if results else None)
    hit = [best["name"], best.get("preferred_common_name") or ""] if best else None
    memo[key] = hit
    try:
        d.mkdir(parents=True, exist_ok=True)
        memo_file.write_text(json.dumps(memo, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return (hit[0], hit[1]) if hit else None
