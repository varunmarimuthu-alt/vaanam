# Vaanam (c) 2026 Varun Marimuthu - free for personal, non-commercial use (PolyForm Noncommercial 1.0.0, see LICENSE).
"""The world's species lists, kept inside Vaanam.

Every continent's list (birds, mammals, reptiles, amphibians - from iNaturalist research-grade sightings)
is downloaded once and kept in user_data/cache/checklists, together with a combined world list and, with an
eBird key, eBird's world bird list. They are refreshed once a week, in the background when Vaanam starts.
A sort never downloads lists: it uses the saved ones (and works without them if there are none yet)."""
from __future__ import annotations

import time

from .location import CONTINENTS, Checklist, LocationService, _save, load_cached

WEEK_DAYS = 7
WORLD_KEY = "world_all"
EBIRD_WORLD_KEY = "ebird_world"


def continent_key(pid: int) -> str:
    return f"wider_continent_{pid}"


def age_days(key: str) -> float | None:
    c = load_cached(key, max_age_days=0)
    if c is None:
        return None
    import json

    from .location import _cache_path
    try:
        created = json.loads(_cache_path(key).read_text(encoding="utf-8")).get("created", 0)
    except (OSError, ValueError):
        return None
    return (time.time() - float(created or 0)) / 86400


def status() -> list[tuple[str, int, float | None]]:
    """(name, species, age in days or None) for every list."""
    out = []
    for pid, name in sorted(CONTINENTS.items(), key=lambda x: x[1]):
        c = load_cached(continent_key(pid), max_age_days=0)
        out.append((name, len(c) if c else 0, age_days(continent_key(pid))))
    for key, name in ((EBIRD_WORLD_KEY, "eBird world birds"), (WORLD_KEY, "World (all continents)")):
        c = load_cached(key, max_age_days=0)
        out.append((name, len(c) if c else 0, age_days(key)))
    return out


def needs_update(s: dict, days: int = WEEK_DAYS) -> bool:
    last = float(s.get("lists_updated", 0) or 0)
    if time.time() - last > days * 86400:
        return True
    return load_cached(WORLD_KEY, max_age_days=0) is None


def world() -> Checklist | None:
    """The combined world list (any age) - the hint when no place is chosen or it cannot be placed."""
    return load_cached(WORLD_KEY, max_age_days=0)


def continent(pid: int) -> Checklist | None:
    return load_cached(continent_key(pid), max_age_days=0)


def update(s: dict, log=print, progress=None, force: bool = False, days: int = WEEK_DAYS,
           cancelled=lambda: False) -> dict:
    """Download (or refresh) every continent's list, eBird's world birds and the combined world list.
    Lists younger than `days` are kept as they are unless `force`. A failed download keeps the old list.
    Returns {"updated": n, "kept": n, "failed": [names]}."""
    svc = LocationService(s, log=log)
    result: dict = {"updated": 0, "kept": 0, "failed": []}
    todo = sorted(CONTINENTS.items(), key=lambda x: x[1])
    total = len(todo) + 2
    lists = []
    for i, (pid, name) in enumerate(todo):
        if cancelled():
            return result
        key = continent_key(pid)
        age = age_days(key)
        if progress:
            progress(i, total, f"Species lists: {name}")
        if not force and age is not None and age < days:
            result["kept"] += 1
        else:
            try:
                svc._download(key, name, {"place_id": pid})
                result["updated"] += 1
            except Exception as e:
                log(f"Species list for {name} not updated ({e.__class__.__name__}: {e}) - the saved one is kept.")
                result["failed"].append(name)
        c = load_cached(key, max_age_days=0)
        if c is not None:
            lists.append(c)
    if progress:
        progress(len(todo), total, "Species lists: eBird world birds")
    if s.get("ebird_api_key") and not cancelled():
        age = age_days(EBIRD_WORLD_KEY)
        if force or age is None or age >= days:
            try:
                from .ebird import EBird
                eb = EBird(s["ebird_api_key"], log=log)
                tax = eb.taxonomy()
                c = Checklist(EBIRD_WORLD_KEY, "eBird world birds", {"bird"})
                for sci, common in tax.values():
                    parts = sci.split()
                    if len(parts) >= 2:
                        b = " ".join(parts[:2])
                        c.species.setdefault(b.lower(), (b, common, "bird"))
                _save(c)
                result["updated"] += 1
            except Exception as e:
                log(f"eBird world bird list not updated ({e}).")
                result["failed"].append("eBird world birds")
    eb_world = load_cached(EBIRD_WORLD_KEY, max_age_days=0)
    if eb_world is not None:
        lists.append(eb_world)
    if lists:
        w = Checklist(WORLD_KEY, "World", set().union(*(c.categories for c in lists)))
        for c in lists:
            for k, v in c.species.items():
                w.species.setdefault(k, v)
        _save(w)
    if progress:
        progress(total, total, "Species lists: done")
    if not result["failed"]:
        s["lists_updated"] = time.time()
    log(f"Species lists: {result['updated']} updated, {result['kept']} already current"
        + (f", not reachable: {', '.join(result['failed'])}" if result["failed"] else "")
        + (f". World list: {len(world())} species." if world() else "."))
    return result
