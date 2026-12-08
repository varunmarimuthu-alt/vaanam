# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""eBird bird checklists for the offline BioCLIP 2 engine.

Uses the eBird API 2.0 (free personal key from https://ebird.org/api/keygen):
  * ref/region/list/{country|subnational1|subnational2}/{parent}  - countries, states, districts
  * ref/hotspot/{region}, ref/hotspot/geo                            - hotspots / national parks, GPS lookup
  * product/spplist/{region or hotspot}                              - every species ever recorded there
  * ref/taxonomy/ebird                                               - species code -> scientific + common name
Everything downloaded is cached in user_data/ebird, so checklists keep working offline.
"""
from __future__ import annotations

import json
import re
import time

from .location import Checklist, binomial
from .settings import USER_DIR

API = "https://api.ebird.org/v2"
CACHE = USER_DIR / "ebird"
KEY_URL = "https://ebird.org/api/keygen"
PARK_WORDS = re.compile(r"national park|\bnp\b|sanctuary|tiger reserve|wildlife|reserve|biosphere|forest|wetland|"
                        r"bird park|ramsar|conservation area|game reserve", re.I)

# Rough areas to choose from: label -> (eBird regions, text for cloud/iNaturalist).
# Regions are "CC" (country) or ("CC", [state names]); state names are matched against
# eBird's own state list at run time, so codes never go stale.
PRESETS: dict[str, tuple[list, str]] = {
    "India - South (Karnataka, Kerala, Tamil Nadu, Andhra, Telangana, Goa)": (
        [("IN", ["Karnataka", "Kerala", "Tamil Nadu", "Andhra Pradesh", "Telangana", "Goa", "Puducherry"])], "South India"),
    "India - Western Ghats states": (
        [("IN", ["Karnataka", "Kerala", "Tamil Nadu", "Goa", "Maharashtra"])], "Western Ghats, India"),
    "India - Central (MP, Maharashtra, Chhattisgarh)": (
        [("IN", ["Madhya Pradesh", "Maharashtra", "Chhattisgarh"])], "Central India"),
    "India - North & West (Rajasthan, Gujarat, UP, Delhi, Haryana, Punjab)": (
        [("IN", ["Rajasthan", "Gujarat", "Uttar Pradesh", "Delhi", "Haryana", "Punjab"])], "North India"),
    "India - Himalaya (Uttarakhand, Himachal, J&K, Ladakh, Sikkim)": (
        [("IN", ["Uttarakhand", "Himachal Pradesh", "Jammu and Kashmir", "Ladakh", "Sikkim"])], "Indian Himalaya"),
    "India - Northeast": (
        [("IN", ["Assam", "Arunachal Pradesh", "Meghalaya", "Manipur", "Mizoram", "Nagaland", "Tripura"])],
        "Northeast India"),
    "India - East (West Bengal, Odisha, Bihar, Jharkhand, Andamans)": (
        [("IN", ["West Bengal", "Odisha", "Bihar", "Jharkhand", "Andaman and Nicobar Islands"])], "East India"),
    "India - whole country": (["IN"], "India"),
    "Sri Lanka": (["LK"], "Sri Lanka"),
    "Nepal and Bhutan": (["NP", "BT"], "Nepal and Bhutan"),
    "East Africa (Kenya, Tanzania, Uganda, Rwanda)": (["KE", "TZ", "UG", "RW"], "East Africa"),
    "Southern Africa (South Africa, Botswana, Namibia, Zambia, Zimbabwe)": (
        ["ZA", "BW", "NA", "ZM", "ZW"], "Southern Africa"),
    "Southeast Asia (Thailand, Malaysia, Indonesia, Vietnam, Philippines)": (
        ["TH", "MY", "ID", "VN", "PH"], "Southeast Asia"),
    "China and Japan": (["CN", "JP"], "East Asia"),
    "Europe (UK, France, Spain, Germany, Italy, Netherlands)": (
        ["GB", "FR", "ES", "DE", "IT", "NL"], "Western Europe"),
    "North America (USA, Canada)": (["US", "CA"], "North America"),
    "Central America (Mexico, Costa Rica, Panama)": (["MX", "CR", "PA"], "Central America"),
    "South America (Brazil, Colombia, Ecuador, Peru, Argentina)": (
        ["BR", "CO", "EC", "PE", "AR"], "South America"),
    "Australia and New Zealand": (["AU", "NZ"], "Australia and New Zealand"),
}


class EBirdError(Exception):
    pass


def _norm(s: str) -> str:
    return re.sub(r"[^a-z]", "", s.lower().replace("&", "and"))


class EBird:
    def __init__(self, key: str, log=print, session=None):
        self.key = (key or "").strip()
        self.log = log
        self._session = session
        if not self.key:
            raise EBirdError(f"No eBird API key. Get a free one at {KEY_URL} and paste it in the checklist panel.")

    # ------------------------------------------------------------ http + cache
    def _get(self, path: str, params: dict | None = None):
        if self._session is None:
            import requests
            self._session = requests.Session()
        params = dict(params or {})
        params.setdefault("fmt", "json")
        for attempt in range(4):
            try:
                r = self._session.get(f"{API}/{path}", params=params,
                                      headers={"X-eBirdApiToken": self.key}, timeout=60)
            except Exception as e:
                if attempt == 3:
                    raise EBirdError(f"cannot reach eBird: {e}")
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code in (401, 403):
                raise EBirdError("eBird rejected the API key. Check it, or get a new one at " + KEY_URL)
            if r.status_code == 404 or r.status_code == 400:
                raise EBirdError(f"eBird does not know '{path.split('/')[-1]}'")
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(2 * (attempt + 1))
                continue
            return r.json()
        raise EBirdError("eBird is busy; try again in a minute")

    def _cached(self, name: str, max_age_days: float, fetch):
        CACHE.mkdir(parents=True, exist_ok=True)
        p = CACHE / f"{re.sub(r'[^A-Za-z0-9_.-]+', '_', name)}.json"
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if time.time() - d["t"] < max_age_days * 86400:
                return d["data"]
        except (OSError, ValueError, KeyError):
            d = None
        try:
            data = fetch()
        except EBirdError:
            if d is not None:  # offline: an old copy beats nothing
                self.log(f"eBird unreachable; using saved copy of {name}.")
                return d["data"]
            raise
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps({"t": time.time(), "data": data}), encoding="utf-8")
        tmp.replace(p)
        return data

    # ------------------------------------------------------------ regions
    def countries(self) -> list[tuple[str, str]]:
        d = self._cached("countries", 365, lambda: self._get("ref/region/list/country/world"))
        return sorted(((r["code"], r["name"]) for r in d), key=lambda x: x[1])

    def subregions(self, parent: str, level: str = "subnational1") -> list[tuple[str, str]]:
        def fetch():
            try:
                return self._get(f"ref/region/list/{level}/{parent}")
            except EBirdError:
                return []  # countries without states/districts
        d = self._cached(f"{level}_{parent}", 365, fetch)
        return sorted(((r["code"], r["name"]) for r in d), key=lambda x: x[1])

    def hotspots(self, region: str, parks_only: bool = True) -> list[tuple]:
        """(locId, name, species count, lat, lng) for hotspots in a state/district, parks first."""
        d = self._cached(f"hotspots_{region}", 60, lambda: self._get(f"ref/hotspot/{region}"))
        out = [(h["locId"], h.get("locName", h["locId"]), int(h.get("numSpeciesAllTime") or 0),
                h.get("lat"), h.get("lng")) for h in d]
        if parks_only:
            parks = [h for h in out if PARK_WORDS.search(h[1])]
            out = parks or out
        return sorted(out, key=lambda h: -h[2])

    def region_for_gps(self, lat: float, lon: float) -> tuple[str, str] | None:
        """State (subnational1) of the nearest eBird hotspot, e.g. ('IN-KA', 'IN-KA')."""
        def fetch():
            for dist in (50, 500):
                d = self._get("ref/hotspot/geo", {"lat": f"{lat:.3f}", "lng": f"{lon:.3f}", "dist": dist})
                if d:
                    h = min(d, key=lambda h: (h.get("lat", lat) - lat) ** 2 + (h.get("lng", lon) - lon) ** 2)
                    return h.get("subnational1Code") or h.get("countryCode") or ""
            return ""
        code = self._cached(f"gps_{lat:.1f}_{lon:.1f}", 365, fetch)
        return (code, code) if code else None

    def area_for_gps(self, lat: float, lon: float, level: str = "district") -> tuple[str, str] | None:
        """The eBird region around a point, from its nearest hotspot: level "district" (county) or
        "country" - (code, label), e.g. ('IN-KL-ER', 'Ernakulam') or ('IN', 'IN')."""
        def fetch():
            for dist in (30, 100, 500):
                d = self._get("ref/hotspot/geo", {"lat": f"{lat:.3f}", "lng": f"{lon:.3f}", "dist": dist})
                if d:
                    h = min(d, key=lambda h: (h.get("lat", lat) - lat) ** 2 + (h.get("lng", lon) - lon) ** 2)
                    sub = h.get("subnational2Code") or h.get("subnational1Code") or ""
                    return [sub, h.get("subnational2Name") or h.get("subnational1Name") or sub,
                            h.get("countryCode") or ""]
            return ["", "", ""]
        got = self._cached(f"area2_{lat:.2f}_{lon:.2f}", 365, fetch) or ["", "", ""]
        if level == "country":
            return (got[2], got[2]) if len(got) > 2 and got[2] else None
        return (got[0], got[1] or got[0]) if got[0] else None

    def resolve_preset(self, label: str) -> list[str]:
        regions, _text = PRESETS[label]
        codes: list[str] = []
        for r in regions:
            if isinstance(r, str):
                codes.append(r)
                continue
            country, names = r
            states = {_norm(n): c for c, n in self.subregions(country)}
            for name in names:
                c = states.get(_norm(name)) or next((c for n, c in states.items() if _norm(name) in n), None)
                if c:
                    codes.append(c)
                else:
                    self.log(f"eBird has no state called '{name}' - skipped.")
        return codes

    # ------------------------------------------------------------ species
    def taxonomy(self) -> dict[str, tuple[str, str]]:
        """speciesCode -> (scientific name, common name). ~11,000 species, cached for 6 months."""
        d = self._cached("taxonomy", 180, lambda: self._get("ref/taxonomy/ebird", {"cat": "species,issf"}))
        return {t["speciesCode"]: (t["sciName"], t.get("comName", "")) for t in d if t.get("sciName")}

    def species_codes(self, region: str) -> list[str]:
        return self._cached(f"spplist_{region}", 30, lambda: self._get(f"product/spplist/{region}"))

    def checklist(self, codes: list[str], label: str = "") -> Checklist:
        """One checklist covering every species recorded in any of the regions/hotspots."""
        if not codes:
            raise EBirdError("No eBird region chosen.")
        tax = self.taxonomy()
        key = "ebird_" + "_".join(sorted(codes))[:80]
        c = Checklist(key, label or ", ".join(codes), {"bird"})
        failed = []
        for code in codes:
            try:
                spp = self.species_codes(code)
            except EBirdError as e:
                if "API key" in str(e):
                    raise
                failed.append(code)
                self.log(f"eBird: no species list for {code} ({e}) - skipped.")
                continue
            for sp in spp:
                if sp in tax:
                    sci, common = tax[sp]
                    sci = binomial(sci)
                    if " " in sci:
                        c.species.setdefault(sci.lower(), (sci, common, "bird"))
        if not c.species:
            raise EBirdError(f"eBird returned no species for {label or codes}.")
        return c


# country names for the rough-area presets (used to look up iNaturalist mammal lists without an eBird key)
COUNTRY_NAMES = {
    "IN": "India", "LK": "Sri Lanka", "NP": "Nepal", "BT": "Bhutan", "KE": "Kenya", "TZ": "Tanzania",
    "UG": "Uganda", "RW": "Rwanda", "ZA": "South Africa", "BW": "Botswana", "NA": "Namibia", "ZM": "Zambia",
    "ZW": "Zimbabwe", "TH": "Thailand", "MY": "Malaysia", "ID": "Indonesia", "VN": "Vietnam", "PH": "Philippines",
    "CN": "China", "JP": "Japan", "GB": "United Kingdom", "FR": "France", "ES": "Spain", "DE": "Germany",
    "IT": "Italy", "NL": "Netherlands", "US": "United States", "CA": "Canada", "MX": "Mexico",
    "CR": "Costa Rica", "PA": "Panama", "BR": "Brazil", "CO": "Colombia", "EC": "Ecuador", "PE": "Peru",
    "AR": "Argentina", "AU": "Australia", "NZ": "New Zealand",
}


def preset_place_names(label: str) -> list[str]:
    """Place names for a preset, for iNaturalist (mammals, reptiles, amphibians)."""
    regions, _text = PRESETS[label]
    names: list[str] = []
    for r in regions:
        if isinstance(r, str):
            names.append(COUNTRY_NAMES.get(r, r))
        else:
            names += list(r[1])
    return names


def merge(birds: Checklist | None, others: Checklist | None) -> Checklist | None:
    """eBird for birds + iNaturalist (or anything else) for mammals, reptiles, amphibians."""
    if birds is None:
        return others
    if others is None:
        return birds
    m = Checklist(f"{birds.key}+{others.key}", f"{birds.label} + {others.label}",
                  set(birds.categories) | set(others.categories))
    m.species.update({k: v for k, v in others.species.items() if v[2] != "bird"})
    m.species.update(birds.species)
    return m


def union(birds: Checklist | None, others: Checklist | None) -> Checklist | None:
    """Everything on either list (eBird's birds and iNaturalist's continent list) - the larger, the better."""
    if birds is None or others is None:
        return birds or others
    m = Checklist(f"{birds.key}|{others.key}", f"{birds.label} + {others.label}",
                  set(birds.categories) | set(others.categories))
    m.species.update(others.species)
    m.species.update(birds.species)
    return m


# ---------------------------------------------------------------- picked areas (used by the app)

def apply_selection(s: dict, sel: dict | None) -> None:
    """Store a picked area in settings (no network needed; codes resolve when sorting)."""
    if not sel:
        return
    if "preset" in sel:
        s["ebird_preset"] = sel["preset"]
        s["ebird_regions"] = []
        s["ebird_region_label"] = sel["preset"]
        s["region_hint"] = PRESETS[sel["preset"]][1]
    else:
        s["ebird_preset"] = ""
        s["ebird_regions"] = list(sel["codes"])
        s["ebird_region_label"] = sel["label"]
        s["region_hint"] = sel["label"].split(" / ")[-1] if sel["label"] else s.get("region_hint", "")
    s["inat_places"] = list(sel.get("inat_places") or [])
    s["inat_point"] = list(sel.get("inat_point") or [])


def download_checklists(s: dict, sel: dict, log=lambda m: None):
    """Birds from eBird (if a key is set) + mammals, reptiles, amphibians (and birds without a key)
    from iNaturalist, for the picked area. Returns (birds, others, sel)."""
    from .location import LocationService
    s2 = dict(s)
    apply_selection(s2, sel)
    birds = None
    if s2.get("ebird_api_key") and s2.get("use_ebird", True):
        eb = EBird(s2["ebird_api_key"], log=log)
        if "preset" in sel:
            codes, label = eb.resolve_preset(sel["preset"]), sel["preset"]
        else:
            codes, label = sel["codes"], sel["label"]
        birds = eb.checklist(codes, label)
    others = LocationService(s2, log).for_area()
    if birds is None and others is None:
        raise EBirdError("could not download any checklist - check the internet connection")
    return birds, others, sel


def checklist_summary(label: str, birds, others) -> str:
    cats: dict[str, int] = {}
    for _sci, _common, cat in (others.species.values() if others else []):
        cats[cat] = cats.get(cat, 0) + 1
    parts = []
    if birds is not None:
        parts.append(f"{len(birds)} birds (eBird)")
    elif cats.get("bird"):
        parts.append(f"{cats['bird']} birds (iNaturalist)")
    if cats.get("mammal"):
        parts.append(f"{cats['mammal']} mammals")
    ra = cats.get("reptile", 0) + cats.get("amphibian", 0)
    if ra:
        parts.append(f"{ra} reptiles & amphibians")
    if others is None:
        parts.append("mammal list unavailable (iNaturalist unreachable)")
    return f"Active area: {label} – " + ", ".join(parts) + ". Saved for offline use."
