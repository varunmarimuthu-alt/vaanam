# Vaanam (c) 2026 Varun Marimuthu - free for personal, non-commercial use (PolyForm Noncommercial 1.0.0, see LICENSE).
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


# ---------------------------------------------------------------- three photos per species (review)

def cached_set(scientific: str, folder: Path | None = None, n: int = 3) -> list[tuple[Path, str]]:
    """Up to n reference photos [(picture, credit)] already downloaded for this species."""
    d = Path(folder) if folder else DIR
    if not scientific:
        return []
    slug = _slug(scientific)
    try:
        credits = json.loads((d / f"{slug}.set.json").read_text(encoding="utf-8")).get("credits", [])
    except (OSError, ValueError):
        credits = []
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


def missing_sets(scientifics, folder: Path | None = None) -> list[str]:
    d = Path(folder) if folder else DIR
    return sorted({s for s in scientifics if s and not (d / f"{_slug(s)}.set.json").exists()})


def fetch_sets(scientifics, folder: Path | None = None, session=None, n: int = 3) -> int:
    """Download n representative photos (iNaturalist's chosen photos of the taxon) per species, once.
    Returns how many species were added."""
    d = Path(folder) if folder else DIR
    todo = missing_sets(scientifics, d)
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
            tid = next((t.get("id") for t in r.json().get("results") or []
                        if (t.get("name") or "").lower() == sci.lower()), None)
            photos = []
            if tid:
                r = session.get(f"{API}/{tid}", timeout=30)
                r.raise_for_status()
                res = (r.json().get("results") or [{}])[0]
                for tp in res.get("taxon_photos") or []:
                    ph = tp.get("photo") or {}
                    if ph.get("medium_url") or ph.get("url"):
                        photos.append(ph)
                    if len(photos) >= n:
                        break
                if not photos and res.get("default_photo"):
                    photos.append(res["default_photo"])
            slug = _slug(sci)
            credits = []
            for i, ph in enumerate(photos[:n]):
                img = session.get(ph.get("medium_url") or ph["url"], timeout=30)
                img.raise_for_status()
                (d / f"{slug}_{i + 1}.jpg").write_bytes(img.content)
                credits.append(ph.get("attribution") or "")
                time.sleep(0.5)
            (d / f"{slug}.set.json").write_text(json.dumps({"credits": credits, "source": "iNaturalist"}),
                                                encoding="utf-8")
            added += bool(credits)
            time.sleep(1.0)            # iNaturalist asks for about one request per second
        except Exception:
            break                      # offline or rate limited: try again next time
    return added
