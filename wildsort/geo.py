# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Where were the photos taken? Type the region freely ("thatekad", "masai mara", "Valparai, Tamil Nadu") and
Vaanam finds the place - spelling mistakes included - with its coordinates, country and a sensible radius for
the species lists around it.

Sources: Photon (OpenStreetMap search by komoot - tolerant of typos), iNaturalist's place names, and - offline -
a close match among the places you used before and the world's countries."""
from __future__ import annotations

import difflib
import math
import re
import unicodedata

PHOTON = "https://photon.komoot.io/api/"
INAT_PLACES = "https://api.inaturalist.org/v1/places/autocomplete"
USER_AGENT = "Vaanam (wildlife photo sorter)"

# how far around a place its species list reaches (km), by the kind of place
RADIUS = {"house": 20, "street": 20, "poi": 25, "locality": 30, "district": 30, "city": 30, "town": 30,
          "village": 25, "county": 50, "state": 0, "country": 0, "region": 60}
MIN_KM, MAX_KM, DEFAULT_KM = 15, 150, 40


def norm(text: str) -> str:
    """Lower case, no accents, single spaces - for comparing names."""
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()


def _radius(kind: str, extent) -> int:
    """km around the point: from the place's own size when known, else by its kind."""
    if extent and len(extent) == 4:
        w, n, e, s = (float(x) for x in extent)
        lat = math.radians((n + s) / 2)
        dx = abs(e - w) * 111.0 * max(math.cos(lat), 0.2)
        dy = abs(n - s) * 111.0
        km = 0.5 * math.hypot(dx, dy)
        return int(max(MIN_KM, min(MAX_KM, km)))
    r = RADIUS.get(kind, DEFAULT_KM)
    return r if r else MAX_KM


def _label(p: dict) -> str:
    parts = []
    for k in ("name", "county", "state", "country"):
        v = (p.get(k) or "").strip()
        if v and norm(v) not in {norm(x) for x in parts}:
            parts.append(v)
    return ", ".join(parts)


def _photon(text: str, n: int, session) -> list[dict]:
    r = session.get(PHOTON, params={"q": text, "limit": n, "lang": "en"}, timeout=15)
    r.raise_for_status()
    out = []
    for f in r.json().get("features") or []:
        p = f.get("properties") or {}
        coords = (f.get("geometry") or {}).get("coordinates") or []
        if len(coords) < 2 or not p.get("name"):
            continue
        kind = p.get("type") or p.get("osm_value") or ""
        out.append({"name": _label(p), "short": p.get("name", ""), "lat": float(coords[1]), "lng": float(coords[0]),
                    "country": p.get("country", ""), "cc": (p.get("countrycode") or "").upper(),
                    "state": p.get("state", ""), "kind": kind,
                    "radius_km": 0 if kind == "country" else _radius(kind, p.get("extent")),
                    "source": "OpenStreetMap"})
    return out


def _inat(text: str, n: int, session) -> list[dict]:
    r = session.get(INAT_PLACES, params={"q": text, "per_page": n}, timeout=15)
    r.raise_for_status()
    out = []
    for res in r.json().get("results") or []:
        loc = res.get("location") or ""
        try:
            lat, lng = (float(x) for x in loc.split(",")[:2])
        except ValueError:
            continue
        lvl = res.get("admin_level")
        kind = {0: "country", 10: "state", 20: "county"}.get(lvl, "poi")
        name = res.get("display_name") or res.get("name") or ""
        out.append({"name": name, "short": res.get("name") or name, "lat": lat, "lng": lng,
                    "country": name.split(",")[-1].strip() if "," in name else (name if lvl == 0 else ""),
                    "cc": "", "state": "", "kind": kind,
                    "radius_km": 0 if lvl == 0 else (MAX_KM if lvl == 10 else DEFAULT_KM),
                    "source": "iNaturalist", "inat_id": int(res.get("id") or 0)})
    return out


def _session(session):
    if session is not None:
        return session
    import requests
    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    return s


def search(text: str, n: int = 8, session=None, known=()) -> list[dict]:
    """Places for what was typed, best first. Each: name, short, lat, lng, country, cc, state, kind,
    radius_km (0 = a whole country / state: its list is used), source. Typos are forgiven (Photon is fuzzy);
    offline, a close match among `known` place names is offered instead."""
    text = (text or "").strip()
    if len(text) < 3:
        return []
    session = _session(session)
    found: list[dict] = []
    failed = 0
    for fn in (_photon, _inat):
        try:
            found += fn(text, n, session)
        except Exception:
            failed += 1
    out, seen = [], set()
    for c in found:
        key = norm(c["name"])
        near = any(abs(c["lat"] - o["lat"]) < 0.05 and abs(c["lng"] - o["lng"]) < 0.05 and
                   norm(c["short"]) == norm(o["short"]) for o in out)
        if key and key not in seen and not near:
            seen.add(key)
            out.append(c)
    q = norm(text)
    # the places whose name starts with / contains what was typed first; Photon's own order after that
    out.sort(key=lambda c: (0 if norm(c["short"]).startswith(q) else 1 if q in norm(c["name"]) else 2))
    if not out and known:
        fix = correct(text, known)
        if fix:
            return [{"name": fix, "short": fix, "lat": None, "lng": None, "country": "", "cc": "", "state": "",
                     "kind": "", "radius_km": DEFAULT_KM, "source": "your places"}]
    if not out and failed == 2:
        raise ConnectionError("the place search could not be reached")   # offline - not a spelling problem
    return out[:n]


def correct(text: str, known) -> str | None:
    """The closest of `known` names to a misspelt `text` (offline), or None."""
    known = [k for k in known if k]
    by = {norm(k): k for k in known}
    hits = difflib.get_close_matches(norm(text), list(by), n=1, cutoff=0.72)
    if not hits:   # also compare with the first part of each name ("thatekad" ~ "Thattekad, Kerala, India")
        firsts = {norm(k.split(",")[0]): k for k in known}
        hits2 = difflib.get_close_matches(norm(text), list(firsts), n=1, cutoff=0.72)
        return firsts[hits2[0]] if hits2 else None
    return by[hits[0]]


def did_you_mean(text: str, cands: list[dict]) -> dict | None:
    """The best candidate when it is spelt differently from what was typed (shown as 'Did you mean ...?')."""
    if not cands:
        return None
    best = cands[0]
    q = norm(text)
    if q and (q in norm(best["name"]) or norm(best["short"]).startswith(q)):
        return None
    return best


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December"]


def season(month: int) -> list[int]:
    """The month and the ones either side of it: catches migrants arriving or leaving around the trip."""
    if not 1 <= int(month or 0) <= 12:
        return []
    m = int(month)
    return [((m - 2) % 12) + 1, m, (m % 12) + 1]


def season_label(month: int) -> str:
    ms = season(month)
    if not ms:
        return "any month"
    return f"{MONTHS[ms[0] - 1][:3]}–{MONTHS[ms[2] - 1][:3]}"
