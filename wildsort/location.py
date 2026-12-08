# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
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


# how expected a species is, by the list it is on (the AI's guesses are weighted with these - nothing is ruled out)
IN_SEASON = 1.0       # recorded around the place in the chosen month or the months either side (migrants too)
AREA = 0.7            # recorded around the place, at other times of the year
COUNTRY = 0.45        # recorded only elsewhere in the country (the fallback list)
AREA_MIN = 40         # fewer species than this around a remote place: look further out once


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
    weights: dict[str, float] = field(default_factory=dict)  # lower sci -> how expected it is (1 = in season there)
    info: dict = field(default_factory=dict)                 # counts per tier etc., for the log and the app

    def weight(self, scientific: str) -> float:
        """1.0 recorded there in season, AREA there at other times, COUNTRY only elsewhere in the country,
        0 on no list. Lists without tiers: 1.0 for every listed species."""
        k = binomial(scientific).lower()
        if k not in self.species:
            return 0.0
        return float(self.weights.get(k, 1.0))

    def __len__(self):
        return len(self.species)

    def allows(self, scientific: str, category: str) -> bool:
        if category not in self.categories:
            return True
        return binomial(scientific).lower() in self.species

    def to_json(self) -> dict:
        return {"key": self.key, "label": self.label, "categories": sorted(self.categories),
                "created": time.time(), "species": list(self.species.values()), "weights": self.weights,
                "info": self.info}

    @classmethod
    def from_json(cls, d: dict) -> "Checklist":
        c = cls(d["key"], d.get("label", d["key"]), set(d.get("categories", [])))
        for sci, common, cat in d.get("species", []):
            c.species[sci.lower()] = (sci, common, cat)
        c.weights = {k: float(v) for k, v in (d.get("weights") or {}).items()}
        c.info = dict(d.get("info") or {})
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
        self.refresh = False         # True: download again even if saved (the weekly refresh); saved kept on failure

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
        c.species.update(self._counts(area))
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

    WIDER = {"state": 10, "country": 0}       # iNaturalist admin levels

    def for_wider(self, level: str, text: str = "") -> Checklist | None:
        """Checklist for the state / country around the chosen place - for re-identifying the photos the
        local list could not place (vagrants, wrong area, birds missing from the small list)."""
        text = (text or self.s.get("place") or self.s.get("region_hint") or self.s.get("ebird_region_label") or "").strip()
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

    def _wider_place(self, level, text) -> tuple[int, str] | None:
        """iNaturalist's state / country (id, name) that the typed place lies in; remembered on disk."""
        hit = _PLACES.get(f"{level}|{text.lower()}")
        if hit:
            return int(hit[0]), hit[1]
        place = self.find_place(text)
        if not place:
            return None
        pid, name = place
        d = self._get(f"places/{pid}", {})
        res = (d.get("results") or [{}])[0]
        if res.get("admin_level") == self.WIDER[level]:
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
            return None
        _PLACES[f"{level}|{text.lower()}"] = [target[0], target[1]]
        _save_places()
        return target

    def _wider_lookup(self, level, text):
        target = self._wider_place(level, text)
        if target is None:
            self.log(f"No {level} found around '{text}'.")
            return None
        tid, tname = target
        key = f"wider_{level}_{tid}"
        self.log(f"Species list: {tname} (for {text}).")
        return self._resolve(key, lambda: self._download(key, tname, {"place_id": tid}))

    # ------------------------------------------------------------- the place and month of the trip
    def _counts(self, area: dict) -> dict:
        """Species recorded (research grade) in an area: lower sci -> (sci, common, category)."""
        out: dict = {}
        for cat in self.categories:
            page = 1
            while True:
                d = self._get("observations/species_counts", {
                    **area, "taxon_id": ICONIC[cat], "quality_grade": "research", "per_page": 500, "page": page})
                results = d.get("results") or []
                for r in results:
                    tx = r.get("taxon") or {}
                    if tx.get("rank") not in ("species", "subspecies", "variety", None):
                        continue
                    sci = binomial(tx.get("name", ""))
                    if " " in sci:
                        out.setdefault(sci.lower(), (sci, tx.get("preferred_common_name") or "", cat))
                total = int(d.get("total_results") or 0)
                if not results or page * 500 >= total or page >= 20:
                    break
                page += 1
        return out

    def _ebird_codes_list(self, code: str) -> dict:
        """eBird's bird list for a region code ({} without a key or when eBird cannot be reached)."""
        if not code or not self.s.get("use_ebird", True) or not self.s.get("ebird_api_key"):
            return {}
        from .ebird import EBird, EBirdError
        try:
            if self._eb is None:
                self._eb = EBird(self.s["ebird_api_key"], self.log)
            return dict(self._eb.checklist([code], code).species)
        except EBirdError as e:
            if not self._eb_warned:
                self.log(f"eBird list not used: {e}")
                self._eb_warned = True
            return {}

    def _ebird_district(self, lat, lng) -> tuple[str, str]:
        if not self.s.get("use_ebird", True) or not self.s.get("ebird_api_key"):
            return "", ""
        from .ebird import EBird, EBirdError
        try:
            if self._eb is None:
                self._eb = EBird(self.s["ebird_api_key"], self.log)
            got = self._eb.area_for_gps(lat, lng, level="district")
            return got if got else ("", "")
        except EBirdError:
            return "", ""

    def country_list(self, spec: dict) -> Checklist | None:
        """The fallback: everything recorded in the place's country (eBird's birds when there is a key)."""
        country = (spec.get("country") or "").strip()
        cc = (spec.get("cc") or "").strip().upper()
        if not country and not cc:
            return None
        key = f"country_{(cc or _slug(country)).lower()}"

        def build():
            target = self._wider_place("country", country or spec.get("place", "")) if (country or spec.get("place")) else None
            c = Checklist(key, target[1] if target else (country or cc), set(self.categories))
            if target:
                c.species.update(self._counts({"place_id": target[0]}))
            birds = self._ebird_codes_list(cc)
            c.species.update(birds)
            if not c.species:
                raise LookupError(f"no species list found for {country or cc}")
            c.info = {"country": country or cc, "ebird": bool(birds)}
            _save(c)
            self.log(f"Country list {c.label}: {len(c)} species (the fallback).")
            return c
        return self._resolve(key, build)

    def build_area(self, spec: dict) -> Checklist:
        """Species around the place: those recorded there in the trip's month and the months either side
        (residents and migrants), those recorded there at other times (and eBird's list of the district),
        and the country's list as the fallback - each weighted, nothing ruled out."""
        from .geo import season, season_label
        lat, lng = float(spec["lat"]), float(spec["lng"])
        radius = int(spec.get("radius_km") or 40)
        month = int(spec.get("month") or 0)
        key = area_key(spec)
        label = spec.get("place") or f"{lat:.2f}, {lng:.2f}"
        where = {"lat": round(lat, 4), "lng": round(lng, 4), "radius": radius}
        self.log(f"Building the species list for {label} ({radius} km around it, "
                 f"{season_label(month) if month else 'all year'})...")
        all_year = self._counts(where)
        if len(all_year) < AREA_MIN and radius < 150:        # a remote place: few records close by
            radius = min(150, int(radius * 2.5))
            where["radius"] = radius
            self.log(f"Few records close to {label} - looking {radius} km around it.")
            all_year = self._counts(where)
        months = season(month)
        in_season = self._counts({**where, "month": ",".join(str(m) for m in months)}) if months else dict(all_year)
        dcode, dname = self._ebird_district(lat, lng)
        district = self._ebird_codes_list(dcode)
        c = Checklist(key, label, set(self.categories))
        country = None
        try:
            country = self.country_list(spec)
        except Exception as e:
            self.log(f"Country list not available ({e}).")

        def add(d, w):
            for k, v in d.items():
                c.species.setdefault(k, v)
                c.weights[k] = max(c.weights.get(k, 0.0), w)
        if country is not None:
            add(country.species, COUNTRY)
        add(all_year, AREA)
        add(district, AREA)
        add(in_season, IN_SEASON)
        c.info = {"place": label, "radius_km": radius, "month": month, "season": season_label(month),
                  "in_season": len(in_season), "area": len(set(all_year) | set(district)),
                  "country": len(country) if country is not None else 0,
                  "country_name": country.label if country is not None else "",
                  "ebird_district": dname if district else "", "lat": lat, "lng": lng}
        if not c.species:
            raise LookupError(f"no species recorded around {label}")
        _save(c)
        self.log(describe(c))
        return c

    def area_spec(self) -> dict | None:
        """The typed place and month from the settings, its coordinates looked up once if needed."""
        place = (self.s.get("place") or "").strip()
        pt = [float(x) for x in (self.s.get("place_point") or [])[:2]]
        if len(pt) < 2 and place:
            from .geo import search
            hits = [h for h in search(place) if h.get("lat") is not None]
            if hits:
                h = hits[0]
                self.s.update({"place_point": [h["lat"], h["lng"]], "place_cc": h.get("cc", ""),
                               "place_country": h.get("country", ""), "place_radius_km": h.get("radius_km") or 40})
                pt = [h["lat"], h["lng"]]
        if len(pt) < 2:
            return None
        if place and not (self.s.get("place_cc") or self.s.get("place_country")):
            self._fill_country(place, pt)              # chosen without its country (older settings, place box)
        return {"place": place, "lat": pt[0], "lng": pt[1], "radius_km": int(self.s.get("place_radius_km") or 40),
                "cc": self.s.get("place_cc", ""), "country": self.s.get("place_country", ""),
                "month": int(self.s.get("trip_month") or 0)}

    def _fill_country(self, place: str, pt) -> None:
        """The country of a place known only by name and position: the nearest match of the name search."""
        from .geo import search
        try:
            hits = [h for h in search(place) if h.get("lat") is not None and (h.get("cc") or h.get("country"))]
        except Exception:
            return
        if not hits:
            return
        best = min(hits, key=lambda h: (h["lat"] - pt[0]) ** 2 + (h["lng"] - pt[1]) ** 2)
        if (best["lat"] - pt[0]) ** 2 + (best["lng"] - pt[1]) ** 2 < 4.0:     # within about 2 degrees
            self.s.update(place_cc=best.get("cc", ""), place_country=best.get("country", ""))

    def for_place(self) -> Checklist | None:
        """The species list of the chosen place and month (built once, kept in Vaanam's species index);
        the country's list if the place cannot be found; none (the AI alone) without a place."""
        if "place" in self._mem:
            return self._mem["place"]
        self._mem["place"] = None
        try:
            spec = self.area_spec()
        except Exception as e:
            self.log(f"Could not look up '{self.s.get('place')}' ({e}).")
            spec = None
        if spec is None:
            place = (self.s.get("place") or "").strip()
            if place:
                self.log(f"Could not find '{place}' - using its country's list if possible, else the AI alone.")
                try:
                    self._mem["place"] = self.for_wider("country", place)
                except Exception:
                    pass
            return self._mem["place"]
        self._mem["place"] = self._resolve(area_key(spec), lambda: self.build_area(spec))
        if self._mem["place"] is None:
            try:
                self._mem["place"] = self.country_list(spec)
            except Exception:
                pass
        return self._mem["place"]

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

    def for_area(self) -> Checklist | None:
        """Checklist for the area chosen in the app (place > countries > park point > list of places)."""
        if (self.s.get("place") or "").strip() or len(self.s.get("place_point") or []) >= 2:
            return self.for_place()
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
        # the species index (lists of your places and their countries) is refreshed weekly at startup
        # (worldlists): any saved one will do during a sort
        kept = key.startswith(("area_", "country_", "wider_"))
        c = None if self.refresh else load_cached(key, max_age_days=0 if kept else MAX_AGE_DAYS)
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
        if others is None and not use_gps and ((self.s.get("place") or "").strip()
                                               or len(self.s.get("place_point") or []) >= 2):
            return self.for_place()                  # place + month: birds and the rest, weighted, in one list
        if others is None:
            others = self.for_area()
        birds = self._ebird(gps if use_gps else None)
        if others is None and birds is None:
            return None                              # no place: the AI identifies on its own
        key = (birds.key if birds else "", others.key if others else "")
        if key not in self._merged:
            from .ebird import merge, union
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


def area_key(spec: dict) -> str:
    return (f"area_{float(spec['lat']):+.2f}_{float(spec['lng']):+.2f}_{int(spec.get('radius_km') or 40)}"
            f"_m{int(spec.get('month') or 0)}")


def describe(c: Checklist) -> str:
    """One line for the log and the app: what the list of a place holds."""
    i = c.info or {}
    if "in_season" not in i:
        return f"Species list {c.label}: {len(c)} species."
    parts = [f"{i['in_season']} recorded there in {i['season']}" if i.get("month") else f"{i['in_season']} recorded there"]
    extra = max(0, i.get("area", 0) - i["in_season"]) if i.get("month") else 0
    if extra:
        parts.append(f"{extra} more at other times of year")
    if i.get("ebird_district"):
        parts.append(f"eBird {i['ebird_district']}")
    if i.get("country"):
        parts.append(f"{i['country']} in {i.get('country_name') or 'the country'} as the fallback")
    return f"Species list for {c.label} ({i.get('radius_km', '?')} km): " + "; ".join(parts) + "."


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


_PLACES: dict = _load_places()     # typed place -> (iNaturalist id, name) of its state / country
