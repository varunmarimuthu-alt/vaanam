# Vaanam (c) 2026 Varun Marimuthu - free for personal, non-commercial use (PolyForm Noncommercial 1.0.0, see LICENSE).
"""Location-aware filtering: which species can actually occur where the photo was taken.

A checklist is built from iNaturalist research-grade observations - either for a region
you type ("Karnataka", "South India", "Kruger National Park") or for the area around a
photo's GPS position - and cached in user_data/checklists, so after the first download
it also works offline. Birds, mammals, reptiles and amphibians are restricted to the
checklist; insects, plants etc. are not (checklists for those are too incomplete).
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from .settings import USER_DIR

CACHE_DIR = USER_DIR / "checklists"
API = "https://api.inaturalist.org/v1"
ICONIC = {"bird": 3, "mammal": 40151, "reptile": 26036, "amphibian": 20978}
MAX_AGE_DAYS = 180
USER_AGENT = "Vaanam (wildlife photo sorter)"


CONTINENTS = {97389: "South America", 97391: "Europe", 97392: "Africa", 97393: "Oceania",
              97394: "North America", 97395: "Asia"}       # iNaturalist place ids


def _load_places() -> dict:
    try:
        return json.loads((CACHE_DIR / "places.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_places() -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        (CACHE_DIR / "places.json").write_text(json.dumps(_PLACES), encoding="utf-8")
    except OSError:
        pass


@dataclass
class Checklist:
    key: str
    label: str
    categories: set[str] = field(default_factory=set)   # which groups are restricted
    species: dict[str, tuple[str, str, str]] = field(default_factory=dict)  # lower sci -> (sci, common, category)

    def __len__(self):
        return len(self.species)

    def allows(self, scientific: str, category: str) -> bool:
        if category not in self.categories:
            return True
        return binomial(scientific).lower() in self.species

    def to_json(self) -> dict:
        return {"key": self.key, "label": self.label, "categories": sorted(self.categories),
                "created": time.time(), "species": list(self.species.values())}

    @classmethod
    def from_json(cls, d: dict) -> "Checklist":
        c = cls(d["key"], d.get("label", d["key"]), set(d.get("categories", [])))
        for sci, common, cat in d.get("species", []):
            c.species[sci.lower()] = (sci, common, cat)
        return c


def binomial(name: str) -> str:
    """'Corvus splendens protegatus' -> 'Corvus splendens'."""
    return " ".join(name.split()[:2])


def gps_cell(lat: float, lon: float) -> tuple[str, float, float]:
    """Photos within the same ~1 degree cell share one checklist."""
    clat, clon = round(lat), round(lon)
    return f"gps_{clat:+d}_{clon:+d}", float(clat), float(clon)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:60] or "region"


def _cache_path(key: str) -> Path:
    return CACHE_DIR / f"{key}.json"


def load_cached(key: str, max_age_days: int = MAX_AGE_DAYS) -> Checklist | None:
    p = _cache_path(key)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if max_age_days and time.time() - d.get("created", 0) > max_age_days * 86400:
        return None
    return Checklist.from_json(d)


def _save(c: Checklist) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    p = _cache_path(c.key)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(c.to_json()), encoding="utf-8")
    tmp.replace(p)                   # never half-written while a sort reads it


class LocationService:
    def __init__(self, settings: dict, log=print):
        self.s = settings
        self.log = log
        self.categories = [c for c in settings.get("checklist_taxa", list(ICONIC)) if c in ICONIC]
        self._mem: dict[str, Checklist | None] = {}
        self._merged: dict[tuple, Checklist | None] = {}
        self._session = None
        self._eb = None
        self._eb_warned = False

    # ------------------------------------------------------------- network
    def _get(self, path: str, params: dict) -> dict:
        import requests
        if self._session is None:
            self._session = requests.Session()
            self._session.headers["User-Agent"] = USER_AGENT
        for attempt in range(4):
            r = self._session.get(f"{API}/{path}", params=params, timeout=30)
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(2 * (attempt + 1))
                continue
            r.raise_for_status()
            time.sleep(1.0)  # iNaturalist asks for about 1 request per second
            return r.json()
        r.raise_for_status()
        return {}

    def place_info(self, text: str) -> dict | None:
        """The best iNaturalist place for a typed name: id, name, lat, lng."""
        res = self._get("places/autocomplete", {"q": text, "per_page": 5}).get("results") or []
        return _place_dict(res[0]) if res else None

    def find_place(self, text: str) -> tuple[int, str] | None:
        d = self._get("places/autocomplete", {"q": text, "per_page": 5})
        res = d.get("results") or []
        if not res:
            return None
        return int(res[0]["id"]), res[0].get("display_name") or res[0].get("name") or text

    def _download(self, key: str, label: str, area: dict) -> Checklist:
        c = Checklist(key, label, set(self.categories))
        for cat in self.categories:
            page = 1
            while True:
                d = self._get("observations/species_counts", {
                    **area, "taxon_id": ICONIC[cat], "quality_grade": "research",
                    "per_page": 500, "page": page})
                results = d.get("results") or []
                for r in results:
                    t = r.get("taxon") or {}
                    if t.get("rank") not in ("species", "subspecies", "variety", None):
                        continue
                    sci = binomial(t.get("name", ""))
                    if " " in sci:
                        c.species.setdefault(sci.lower(), (sci, t.get("preferred_common_name") or "", cat))
                total = int(d.get("total_results") or 0)
                if not results or page * 500 >= total or page >= 20:
                    break
                page += 1
        _save(c)
        self.log(f"Checklist '{label}': {len(c)} species (birds, mammals, reptiles, amphibians).")
        return c

    # ------------------------------------------------------------- public
    def for_region(self, text: str) -> Checklist | None:
        text = (text or "").strip()
        if not text:
            return None
        key = f"region_{_slug(text)}"
        return self._resolve(key, lambda: self._region_download(key, text))

    def _region_download(self, key, text):
        place = self.find_place(text)
        if not place:
            self.log(f"Region '{text}' not found on iNaturalist; no species filter for it.")
            return None
        pid, name = place
        self.log(f"Building species checklist for {name} (one-time download)...")
        return self._download(key, name, {"place_id": pid})

    WIDER = {"state": 10, "country": 0, "continent": -10}       # iNaturalist admin levels

    def for_wider(self, level: str, text: str = "") -> Checklist | None:
        """Checklist for the state / country around the chosen place - for re-identifying the photos the
        local list could not place (vagrants, wrong area, birds missing from the small list)."""
        text = (text or self.s.get("region_hint") or self.s.get("ebird_region_label") or "").strip()
        if not text or level not in self.WIDER:
            return None
        memo = ("wider", level, text.lower())
        if memo in self._mem:                       # once per run - not once per photo
            return self._mem[memo]
        target = _PLACES.get(f"{level}|{text.lower()}")    # remembered on disk: no network next time
        if target:
            tid, tname = int(target[0]), target[1]
            key = f"wider_{level}_{tid}"
            self._mem[memo] = self._resolve(key, lambda: self._download(key, tname, {"place_id": tid}))
            return self._mem[memo]
        self._mem[memo] = None
        self._mem[memo] = c = self._wider_lookup(level, text)
        return c

    def _wider_lookup(self, level, text):
        place = self.find_place(text)
        if not place:
            self.log(f"Region '{text}' not found on iNaturalist.")
            return None
        pid, name = place
        d = self._get(f"places/{pid}", {})
        res = (d.get("results") or [{}])[0]
        cont = [i for i in [pid, *(res.get("ancestor_place_ids") or [])] if i in CONTINENTS]
        if level == "continent" and cont:
            target = (cont[0], CONTINENTS[cont[0]])
        elif res.get("admin_level") == self.WIDER[level]:
            target = (pid, res.get("display_name") or res.get("name") or name)
        else:
            ids = [i for i in (res.get("ancestor_place_ids") or []) if i != pid]
            target = None
            if ids:
                anc = self._get("places/" + ",".join(str(i) for i in ids), {}).get("results") or []
                for a in anc:
                    if a.get("admin_level") == self.WIDER[level]:
                        target = (int(a["id"]), a.get("display_name") or a.get("name") or "")
                        break
            if target is None:
                self.log(f"No {level} found around '{name}'.")
                return None
        tid, tname = target
        _PLACES[f"{level}|{text.lower()}"] = [tid, tname]
        _save_places()
        key = f"wider_{level}_{tid}"
        self.log(f"Species list: {tname} (for {text}).")
        return self._resolve(key, lambda: self._download(key, tname, {"place_id": tid}))

    def for_gps(self, lat: float, lon: float) -> Checklist | None:
        key, clat, clon = gps_cell(lat, lon)
        radius = int(self.s.get("gps_radius_km", 150))
        label = f"{clat:.0f}, {clon:.0f} (+{radius} km)"

        def dl():
            self.log(f"Building species checklist around GPS {label} (one-time download)...")
            return self._download(key, label, {"lat": clat, "lng": clon, "radius": radius})
        return self._resolve(key, dl)

    def for_point(self, lat: float, lon: float, radius_km: float, label: str = "") -> Checklist | None:
        """Mammals etc. recorded within radius_km of a point (e.g. a national park hotspot)."""
        key = f"pt_{lat:+.2f}_{lon:+.2f}_{int(radius_km)}"
        label = label or f"{lat:.2f}, {lon:.2f} (+{int(radius_km)} km)"

        def dl():
            self.log(f"Building mammal / reptile / amphibian checklist for {label} (one-time download)...")
            return self._download(key, label, {"lat": lat, "lng": lon, "radius": int(radius_km)})
        return self._resolve(key, dl)

    def for_places(self, names: list[str]) -> Checklist | None:
        """Union of the checklists of several places (e.g. the states of 'India - South')."""
        parts = [c for c in (self.for_region(n) for n in names if n) if c is not None]
        if not parts:
            return None
        if len(parts) == 1:
            return parts[0]
        u = Checklist("places_" + "_".join(sorted(c.key for c in parts))[:90], " + ".join(c.label for c in parts),
                      set().union(*(c.categories for c in parts)))
        for c in parts:
            for k, v in c.species.items():
                u.species.setdefault(k, v)
        return u

    def _place_point(self) -> list:
        pt = [float(x) for x in (self.s.get("place_point") or [])[:2]]
        if len(pt) == 2:
            return pt
        info = self.place_info(self.s.get("place", ""))
        if info and info.get("lat") is not None:
            self.s["place_point"] = [info["lat"], info["lng"]]
            self.s["place_id"] = info["id"]
            return self.s["place_point"]
        return []

    def for_place(self) -> Checklist | None:
        """The chosen place (e.g. Thattekad): its whole continent's list (Asia; Masai Mara -> Africa,
        Pantanal -> South America) - a big list, used only as a hint. Falls back to the country."""
        place = (self.s.get("place") or "").strip()
        if not place:
            return None
        for level in ("continent", "country"):
            try:
                c = self.for_wider(level, place)
            except Exception as e:
                self.log(f"The {level} list for {place} is not available ({e}).")
                c = None
            if c is not None:
                return c
        from .worldlists import world
        w = world()
        if w is not None:
            self.log(f"Could not place '{place}' - using the world list as the hint.")
        return w

    def birds_near_place(self) -> Checklist | None:
        """Birds recorded around the place itself (no eBird key): iNaturalist, 50 km around it."""
        try:
            pt = self._place_point() if self.s.get("place") else []
        except Exception:
            pt = []
        return self.for_point(pt[0], pt[1], 50, self.s.get("place", "")) if pt else None

    def for_area(self) -> Checklist | None:
        """Checklist for the area chosen in the app (place > countries > park point > list of places)."""
        if (self.s.get("place") or "").strip():
            if "area" not in self._mem:
                self._mem["area"] = self.for_place()
            return self._mem["area"]
        countries = [c for c in (self.s.get("countries") or []) if c]
        if countries:                          # 0.19: whole countries - broad lists, used as a hint
            return self.for_places(countries)
        pt = self.s.get("inat_point") or []
        if len(pt) >= 2:
            radius = pt[2] if len(pt) > 2 else 30
            return self.for_point(float(pt[0]), float(pt[1]), float(radius), self.s.get("ebird_region_label", ""))
        names = self.s.get("inat_places") or []
        if names:
            return self.for_places(list(names))
        return self.for_region(self.s.get("region_hint", ""))

    def _resolve(self, key, download) -> Checklist | None:
        if key in self._mem:
            return self._mem[key]
        # continent and world lists are refreshed weekly at startup (worldlists): any saved one will do
        kept = key.startswith("wider_continent_") or key in ("world_all", "ebird_world")
        c = load_cached(key, max_age_days=0 if kept else MAX_AGE_DAYS)
        if c is None:
            try:
                c = download()
            except Exception as e:
                stale = load_cached(key, max_age_days=0)
                if stale:
                    self.log(f"Could not refresh checklist ({e}); using the saved one.")
                    c = stale
                else:
                    self.log(f"Could not download species checklist ({e}). Continuing without a location filter.")
                    c = None
        self._mem[key] = c
        return c

    def for_photo(self, gps) -> Checklist | None:
        """Checklist for one photo: eBird for birds (if a key is set), iNaturalist for the rest.
        GPS beats the chosen region; the chosen region covers photos without GPS."""
        use_gps = bool(gps) and self.s.get("use_gps", False)
        others = None
        if use_gps:
            others = self.for_gps(*gps)
            if others is not None and len(others) < 20:
                others = None
        if others is None:
            others = self.for_area()
        birds = self._ebird(gps if use_gps else None)
        if others is None and birds is None:
            from .worldlists import world            # no place: the saved world list is the hint
            return world()
        key = (birds.key if birds else "", others.key if others else "")
        if key not in self._merged:
            from .ebird import merge, union
            # a chosen place: the big continent list AND eBird's country list together (larger is better)
            self._merged[key] = union(birds, others) if (self.s.get("place") and not use_gps) else merge(birds, others)
        return self._merged[key]

    def _ebird(self, gps) -> Checklist | None:
        if not self.s.get("use_ebird", True) or not self.s.get("ebird_api_key"):
            return None
        from .ebird import EBird, EBirdError
        try:
            if self._eb is None:
                self._eb = EBird(self.s["ebird_api_key"], self.log)
            if gps:
                found = self._eb.region_for_gps(*gps)
                if found:
                    codes, label = [found[0]], f"eBird {found[0]} (from GPS)"
                else:
                    codes, label = [], ""
            elif self.s.get("place"):            # eBird's list for the whole country of the place
                if "eb_place" not in self._mem:
                    try:
                        pt = self._place_point()
                    except Exception:
                        pt = []
                    self._mem["eb_place"] = self._eb.area_for_gps(*pt, level="country") if pt else None
                found = self._mem["eb_place"]
                codes, label = ([found[0]], f"eBird {found[1]}") if found else ([], "")
            elif self.s.get("countries"):
                from .countries import code
                codes = [code(c) for c in self.s["countries"] if code(c)]
                label = ", ".join(self.s["countries"])
            else:
                codes, label = list(self.s.get("ebird_regions") or []), self.s.get("ebird_region_label", "")
                if not codes and self.s.get("ebird_preset"):
                    from .ebird import PRESETS
                    if self.s["ebird_preset"] in PRESETS:
                        codes, label = self._eb.resolve_preset(self.s["ebird_preset"]), self.s["ebird_preset"]
            if not codes:
                return None
            mkey = "eb:" + ",".join(sorted(codes))
            if mkey not in self._mem:
                self._mem[mkey] = self._eb.checklist(codes, label)
                self.log(f"eBird checklist '{label}': {len(self._mem[mkey])} bird species.")
            return self._mem[mkey]
        except EBirdError as e:
            if not self._eb_warned:
                self.log(f"eBird checklist not used: {e}")
                self._eb_warned = True
            return None


_CAT_WORDS = {
    "bird": "bird", "birds": "bird", "aves": "bird", "mammal": "mammal", "mammals": "mammal", "mammalia": "mammal",
    "reptile": "reptile", "reptiles": "reptile", "reptilia": "reptile", "amphibian": "amphibian",
    "amphibians": "amphibian", "amphibia": "amphibian",
}


def manual_checklist(path: str) -> Checklist | None:
    """Your own regional list. Either a .txt with one scientific name per line, or a CSV with the columns
    common_name,scientific_name,category (category = bird / mammal / reptile / amphibian). Common names
    from the CSV are used for the folder names. Groups present in the list are restricted to it;
    other groups (e.g. insects) are not."""
    if not path:
        return None
    p = Path(path)
    if not p.is_absolute():
        p = USER_DIR / p
    try:
        text = p.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return None
    try:   # the file's age is part of the key, so editing the list takes effect without a restart
        stamp = int(p.stat().st_mtime)
    except OSError:
        stamp = 0
    c = Checklist(f"file_{_slug(p.stem)}_{stamp}", p.name, set())
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    head = lines[0].lower() if lines else ""
    if "scientific_name" in head or p.suffix.lower() == ".csv":
        import csv
        rows = csv.DictReader(lines) if "scientific_name" in head else \
            csv.DictReader(lines, fieldnames=["common_name", "scientific_name", "category"])
        for r in rows:
            r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if isinstance(v, str)}
            sci = binomial(r.get("scientific_name", ""))
            if " " not in sci:
                continue
            cat = _CAT_WORDS.get(r.get("category", "").lower(), "")
            c.species[sci.lower()] = (sci, r.get("common_name", ""), cat)
            if cat:
                c.categories.add(cat)
    else:
        for ln in lines:
            sci = binomial(ln.strip())
            if " " in sci:
                c.species[sci.lower()] = (sci, "", "")
    if not c.categories:
        c.categories = {"bird", "mammal"}
    return c if len(c) else None


def _place_dict(r: dict) -> dict:
    lat = lng = None
    loc = r.get("location") or ""
    if "," in loc:
        try:
            lat, lng = (float(x) for x in loc.split(",")[:2])
        except ValueError:
            lat = lng = None
    return {"id": int(r.get("id") or 0), "name": r.get("display_name") or r.get("name") or "",
            "lat": lat, "lng": lng, "admin_level": r.get("admin_level")}


def autocomplete(text: str, n: int = 8, session=None) -> list[dict]:
    """Places matching what you have typed so far (iNaturalist), for the place box's suggestions."""
    text = (text or "").strip()
    if len(text) < 3:
        return []
    if session is None:
        import requests
        session = requests.Session()
        session.headers["User-Agent"] = USER_AGENT
    r = session.get(f"{API}/places/autocomplete", params={"q": text, "per_page": n}, timeout=15)
    r.raise_for_status()
    out, seen = [], set()
    for res in r.json().get("results") or []:
        d = _place_dict(res)
        if d["name"] and d["name"] not in seen:
            seen.add(d["name"])
            out.append(d)
    return out


_PLACES: dict = _load_places()     # typed place -> (iNaturalist id, name) of its continent / country
