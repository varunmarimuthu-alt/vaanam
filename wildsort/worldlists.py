# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Vaanam's species index: the species lists of the places you photograph (with the trip's month) and of
their countries, kept in user_data/cache/checklists.

They are built once when you choose a place (in the setup, "Build the species list") and refreshed once a
week, in the background when Vaanam starts. They are never deleted - not even by "Free up space" - and a
sort never waits for a download: it uses the saved lists (and the AI alone if there are none)."""
from __future__ import annotations

import json
import time

from . import location
from .location import Checklist, LocationService, area_key, load_cached

WEEK_DAYS = 7
KEEP_AREAS = 5          # the places refreshed every week: the latest you used


def age_days(key: str) -> float | None:
    from .location import _cache_path
    try:
        created = json.loads(_cache_path(key).read_text(encoding="utf-8")).get("created", 0)
    except (OSError, ValueError):
        return None
    return (time.time() - float(created or 0)) / 86400


def remember(s: dict, spec: dict) -> None:
    """Keep this place (and month) among the ones refreshed every week."""
    if not spec or spec.get("lat") is None:
        return
    keep = [spec] + [a for a in (s.get("recent_areas") or []) if a.get("lat") is not None
                     and area_key(a) != area_key(spec)]
    s["recent_areas"] = keep[:KEEP_AREAS]


def status() -> list[tuple[str, int, float | None]]:
    """(name, species, age in days) for every list in the index: your places first, then the countries."""
    rows = []
    for p in sorted(location.CACHE_DIR.glob("*.json")):
        key = p.stem
        if not key.startswith(("area_", "country_")):
            continue
        c = load_cached(key, max_age_days=0)
        if c is None:
            continue
        name = c.label
        if key.startswith("area_") and (c.info or {}).get("month"):
            name = f"{c.label} ({c.info.get('season')})"
        elif key.startswith("country_"):
            name = f"{c.label} (country)"
        rows.append((key.startswith("country_"), name, len(c), age_days(key)))
    return [(n, k, a) for _c, n, k, a in sorted(rows)]


def needs_update(s: dict, days: int = WEEK_DAYS) -> bool:
    if not s.get("recent_areas"):
        return False
    return time.time() - float(s.get("lists_updated", 0) or 0) > days * 86400


def update(s: dict, log=print, progress=None, force: bool = False, days: int = WEEK_DAYS,
           cancelled=lambda: False, service=None) -> dict:
    """Refresh the lists of your recent places (and their countries) older than `days` (all with `force`).
    A failed download keeps the saved list. Returns {"updated": n, "kept": n, "failed": [names]}."""
    svc = service or LocationService(s, log=log)
    svc.refresh = True
    result: dict = {"updated": 0, "kept": 0, "failed": []}
    specs = list(s.get("recent_areas") or [])[:KEEP_AREAS]
    for i, spec in enumerate(specs):
        if cancelled():
            return result
        key, name = area_key(spec), spec.get("place") or area_key(spec)
        if progress:
            progress(i, len(specs), f"Species lists: {name}")
        age = age_days(key)
        if not force and age is not None and age < days:
            result["kept"] += 1
            continue
        try:
            svc._mem.clear()
            svc.build_area(spec)
            result["updated"] += 1
        except Exception as e:
            log(f"Species list for {name} not updated ({e.__class__.__name__}: {e}) - the saved one is kept.")
            result["failed"].append(name)
    if progress:
        progress(len(specs), len(specs), "Species lists: done")
    if not result["failed"]:
        s["lists_updated"] = time.time()
    log(f"Species lists: {result['updated']} updated, {result['kept']} already current"
        + (f", not reachable: {', '.join(result['failed'])}" if result["failed"] else "") + ".")
    return result


def build_now(s: dict, log=print, force: bool = False) -> Checklist | None:
    """Build the list of the chosen place and month now (the setup's 'Build the species list'); a saved one
    is used unless `force` ('Build again' downloads it afresh, keeping the saved one if that fails)."""
    svc = LocationService(s, log=log)
    svc.refresh = force
    c = svc.for_place()
    spec = svc.area_spec()
    if spec is not None:
        remember(s, spec)
    return c
