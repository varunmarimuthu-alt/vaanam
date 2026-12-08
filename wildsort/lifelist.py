# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Life list: every species you have photographed, when and where - and export to your eBird account.

Optional (off by default; Output > "Add sightings to my life list"). When on, every sorted photo with a
species name becomes a *sighting* (species, date and time, GPS or the chosen area, photo path), stored in
user_data/lifelist.json. Undo last sort removes that run's sightings again.

eBird export: eBird's public API cannot submit sightings, so Vaanam writes the official
**eBird Record Format** CSV (one row per species per checklist, no header row, month/day/year dates,
"X" = present but not counted, Incidental protocol) that you upload at eBird > Submit > Import Data.
Sightings are grouped into one checklist per date and place; the bird numbers are asked for at export.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from .settings import USER_DIR

STORE = "lifelist.json"
EBIRD_HELP = "https://support.ebird.org/support/solutions/articles/48000907878"
EBIRD_SUBMIT = "https://ebird.org/submit"
MAX_FILE_BYTES = 950_000        # eBird's limit is 1 MB per file; stay safely below it
LIFE_GROUPS = ("bird", "mammal", "reptile", "amphibian")
_REGION = re.compile(r"^([A-Z]{2})(?:-([A-Z0-9]{1,3}))?$")


@dataclass
class Sighting:
    id: str                       # stable id of the original photo (re-sorting it never duplicates)
    scientific: str
    common: str
    category: str                 # bird | mammal | reptile | amphibian
    taken: str                    # ISO date-time of the photo ("" if unknown)
    lat: float | None = None
    lon: float | None = None
    place: str = ""               # area label when there is no GPS, e.g. "Nagarhole National Park"
    region: str = ""              # eBird region code if known, e.g. "IN-KA"
    photo: str = ""               # where the (sorted) photo is
    original: str = ""
    run: str = ""                 # the sort run that added it (for Undo)
    exported: str = ""            # date it went into an eBird export file

    @property
    def date(self) -> str:
        return self.taken[:10] if self.taken else ""


def photo_id(path) -> str:
    p = os.path.normcase(str(Path(path).resolve()))
    return hashlib.sha1(p.encode("utf-8")).hexdigest()[:16]


class LifeList:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else Path(USER_DIR) / STORE
        self.sightings: dict[str, Sighting] = {}
        self.load()

    # ------------------------------------------------------------ storage
    def load(self) -> None:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        fields = set(Sighting.__dataclass_fields__)
        for row in data.get("sightings", []):
            try:
                s = Sighting(**{k: v for k, v in row.items() if k in fields})
            except TypeError:
                continue
            self.sightings[s.id] = s

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": 1, "sightings": [asdict(s) for s in self.sightings.values()]},
                                  indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    # ------------------------------------------------------------ recording
    def record(self, items_and_paths, s: dict, run: str) -> int:
        """Add sightings for sorted photos. items_and_paths: [(PlanItem, path where the photo now is)]."""
        place = s.get("place") or s.get("ebird_region_label") or s.get("region_hint") or ""
        point = s.get("place_point") or s.get("inat_point") or []
        codes = [c for c in (s.get("ebird_regions") or []) if _REGION.match(c)]
        region = codes[0] if len(codes) == 1 else ""
        added = 0
        for it, where in items_and_paths:
            d = it.decision
            if d.status != "sorted" or d.category not in LIFE_GROUPS or not (d.scientific or d.common):
                continue
            sid = photo_id(it.raw.path)
            lat = lon = None
            gps = it.raw.gps if s.get("use_gps", False) else None   # the location you supplied wins
            if gps:
                lat, lon = gps
            elif len(point) >= 2:
                lat, lon = float(point[0]), float(point[1])
            old = self.sightings.get(sid)
            self.sightings[sid] = Sighting(
                sid, d.scientific, d.common, d.category,
                it.raw.taken.isoformat(timespec="seconds") if it.raw.taken else "",
                lat, lon, "" if gps else place, region, str(where), str(it.raw.path), run,
                old.exported if old else "")
            added += 0 if old else 1
        self.save()
        return added

    def remove_run(self, run: str) -> int:
        gone = [k for k, v in self.sightings.items() if v.run == run]
        for k in gone:
            del self.sightings[k]
        if gone:
            self.save()
        return len(gone)

    # ------------------------------------------------------------ views
    def _select(self, group: str = "", year: str = "", run: str = ""):
        for s in self.sightings.values():
            if group and s.category != group:
                continue
            if year and not (s.taken or "").startswith(year):
                continue
            if run and s.run != run:
                continue
            yield s

    def species(self, group: str = "", year: str = "", run: str = "") -> list[dict]:
        """One row per species: first / last seen, places, photos, days seen (optionally one year or one trip)."""
        by: dict[str, list[Sighting]] = defaultdict(list)
        for s in self._select(group, year, run):
            by[(s.scientific or s.common).lower()].append(s)
        rows = []
        for _k, ss in by.items():
            ss.sort(key=lambda x: x.taken or "9999")
            first, last = ss[0], ss[-1]
            places = []
            for x in ss:
                p = _place_label(x)
                if p and p not in places:
                    places.append(p)
            rows.append({
                "common": next((x.common for x in ss if x.common), ""),
                "scientific": next((x.scientific for x in ss if x.scientific), ""),
                "category": first.category, "first": first.date, "first_place": _place_label(first),
                "last": last.date, "photos": len(ss), "days": len({x.date for x in ss if x.date}),
                "places": places, "photo": first.photo, "first_taken": first.taken,
            })
        rows.sort(key=lambda r: (r["first_taken"] or "9999", r["common"] or r["scientific"]))   # order first seen
        return rows

    def years(self) -> list[str]:
        return sorted({s.taken[:4] for s in self.sightings.values() if len(s.taken or "") >= 4}, reverse=True)

    def trips(self) -> list[tuple[str, str]]:
        """[(run, "Place, 03-05 Jan 2026 (12 species)")], newest first - one per sort run."""
        by: dict[str, list[Sighting]] = defaultdict(list)
        for s in self.sightings.values():
            if s.run:
                by[s.run].append(s)
        out = []
        for run, ss in by.items():
            dates = sorted(x.date for x in ss if x.date)
            place = next((_place_label(x) for x in ss if _place_label(x)), "")
            when = ""
            if dates:
                when = dates[0] if dates[0] == dates[-1] else f"{dates[0]} to {dates[-1]}"
            n = len({(x.scientific or x.common).lower() for x in ss})
            out.append((dates[-1] if dates else "", run, ", ".join(p for p in (place, when) if p) + f" ({n} species)"))
        out.sort(reverse=True)
        return [(run, label) for _d, run, label in out]

    def known(self) -> set[str]:
        """Lower-case scientific (or common) names already on the life list."""
        return {(s.scientific or s.common).lower() for s in self.sightings.values() if s.scientific or s.common}

    def map_points(self, group: str = "", year: str = "", run: str = "") -> list[dict]:
        """One point per place with coordinates: lat, lon, label, species names, photos."""
        pts: dict[tuple, dict] = {}
        for s in self._select(group, year, run):
            if s.lat is None or s.lon is None:
                continue
            key = (round(s.lat, 3), round(s.lon, 3))
            p = pts.setdefault(key, {"lat": s.lat, "lon": s.lon, "label": _place_label(s), "species": set(),
                                     "photos": 0, "first": s.date})
            p["species"].add(s.common or s.scientific)
            p["photos"] += 1
            p["first"] = min(p["first"] or s.date, s.date or p["first"])
        out = []
        for p in pts.values():
            p["species"] = sorted(p["species"])
            out.append(p)
        return out

    def write_map(self, path: Path, group: str = "", year: str = "", run: str = "") -> Path:
        """A web page with your sightings on a map (OpenStreetMap; needs internet to show the map tiles)."""
        import html as _h
        import json as _j
        pts = self.map_points(group, year, run)
        data = [{"lat": p["lat"], "lon": p["lon"],
                 "html": f"<b>{_h.escape(p['label'] or 'Sighting')}</b><br>{len(p['species'])} species, "
                         f"{p['photos']} photos<br>" + _h.escape(", ".join(p["species"][:40]))} for p in pts]
        page = (
            "<!DOCTYPE html><html><head><meta charset='utf-8'><title>Vaanam - sightings map</title>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'>"
            "<link rel='stylesheet' href='https://unpkg.com/leaflet@1.9.4/dist/leaflet.css'>"
            "<script src='https://unpkg.com/leaflet@1.9.4/dist/leaflet.js'></script>"
            "<style>html,body,#m{height:100%;margin:0;font-family:'Segoe UI',sans-serif}"
            "#t{position:absolute;z-index:999;top:10px;left:56px;background:#0b2a52;color:#fff;padding:6px 12px;"
            "border-radius:6px}</style></head><body><div id='t'>Vaanam &middot; " + str(len(pts)) +
            " places</div><div id='m'></div><script>"
            "var pts=" + _j.dumps(data) + ";"
            "var m=L.map('m');L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',"
            "{maxZoom:18,attribution:'&copy; OpenStreetMap contributors'}).addTo(m);"
            "var b=[];pts.forEach(function(p){L.circleMarker([p.lat,p.lon],{radius:8,color:'#1f7fd1',"
            "fillOpacity:.7}).addTo(m).bindPopup(p.html);b.push([p.lat,p.lon]);});"
            "if(b.length){m.fitBounds(b,{padding:[40,40],maxZoom:11});}else{m.setView([20,78],4);}"
            "</script><div style='display:none'>&copy; 2026 Varun Marimuthu</div></body></html>")
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(page, encoding="utf-8")
        return path

    def counts(self, year: str = "", run: str = "") -> dict[str, int]:
        c: dict[str, int] = {}
        for r in self.species("", year, run):
            c[r["category"]] = c.get(r["category"], 0) + 1
        return c

    def export_csv(self, path: Path) -> Path:
        """The life list as a normal spreadsheet (with a header row)."""
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["#", "common name", "scientific name", "group", "first seen", "first place", "last seen",
                        "days seen", "photos", "all places"])
            for n, r in enumerate(self.species(), 1):
                w.writerow([n, r["common"], r["scientific"], r["category"], r["first"], r["first_place"], r["last"],
                            r["days"], r["photos"], " | ".join(r["places"])])
        return path

    # ------------------------------------------------------------ eBird
    def ebird_checklists(self, only_new: bool = True, date_from: str = "", date_to: str = "") -> list[dict]:
        """Bird sightings grouped as eBird would: one checklist per date and place (GPS within ~1 km, or
        the same area label). Each checklist: date, start time, place, lat/lon, region, species rows."""
        groups: dict[tuple, list[Sighting]] = defaultdict(list)
        for s in self.sightings.values():
            if s.category != "bird" or not s.date:
                continue
            if only_new and s.exported:
                continue
            if (date_from and s.date < date_from) or (date_to and s.date > date_to):
                continue
            where = (round(s.lat, 2), round(s.lon, 2)) if s.lat is not None else (s.place or "unknown place")
            groups[(s.date, where)].append(s)
        out = []
        for (date, where), ss in sorted(groups.items(), key=lambda kv: (kv[0][0], str(kv[0][1]))):
            ss.sort(key=lambda x: x.taken)
            with_gps = [x for x in ss if x.lat is not None]
            lat = sum(x.lat for x in with_gps) / len(with_gps) if with_gps else None
            lon = sum(x.lon for x in with_gps) / len(with_gps) if with_gps else None
            species: dict[str, dict] = {}
            for x in ss:
                k = (x.scientific or x.common).lower()
                row = species.setdefault(k, {"common": x.common, "scientific": x.scientific, "photos": 0,
                                             "ids": [], "count": 0})
                row["photos"] += 1
                row["ids"].append(x.id)
            label = ss[0].place or (f"Vaanam {lat:.4f}, {lon:.4f}" if lat is not None else "Unknown place")
            out.append({"date": date, "time": ss[0].taken[11:16] if len(ss[0].taken) >= 16 else "",
                        "place": label, "lat": lat, "lon": lon,
                        "region": next((x.region for x in ss if x.region), ""),
                        "species": sorted(species.values(), key=lambda r: r["common"] or r["scientific"])})
        return out

    def mark_exported(self, checklists: list[dict]) -> None:
        today = datetime.now().strftime("%Y-%m-%d")
        for c in checklists:
            for row in c["species"]:
                for sid in row["ids"]:
                    if sid in self.sightings:
                        self.sightings[sid].exported = today
        self.save()


def fill_regions(checklists: list[dict], ebird_key: str, log=lambda m: None) -> int:
    """Look up the eBird state code (e.g. IN-KA) for checklists that have GPS but no region yet,
    so eBird's import does not ask you to map each place. Needs an eBird key; results are cached."""
    if not ebird_key:
        return 0
    from .ebird import EBird, EBirdError
    try:
        eb = EBird(ebird_key, log=log)
    except EBirdError:
        return 0
    n = 0
    for c in checklists:
        if c.get("region") or c.get("lat") is None:
            continue
        try:
            found = eb.region_for_gps(c["lat"], c["lon"])
        except Exception as e:
            log(f"eBird region lookup failed: {e}")
            break
        if found and _REGION.match(found[0]):
            c["region"] = found[0]
            n += 1
    return n


def _place_label(s: Sighting) -> str:
    if s.place:
        return s.place
    if s.lat is not None:
        return f"{s.lat:.3f}, {s.lon:.3f}"
    return ""


def ebird_rows(checklists: list[dict], comments: str = "Photographed; sorted with Vaanam") -> list[list[str]]:
    """eBird Record Format rows (19 columns): Common Name, Genus, Species, Number, Species Comments,
    Location Name, Latitude, Longitude, Date (MM/DD/YYYY), Start Time, State/Province, Country Code,
    Protocol, Number of Observers, Duration, All observations reported?, Effort Distance Miles,
    Effort area acres, Submission Comments."""
    rows = []
    for c in checklists:
        y, m, d = c["date"].split("-")
        date = f"{m}/{d}/{y}"
        mt = _REGION.match(c.get("region") or "")
        country, state = (mt.group(1), mt.group(2) or "") if mt else ("", "")
        for r in c["species"]:
            genus, _, epithet = (r["scientific"] or "").partition(" ")
            count = str(int(r["count"])) if r.get("count") else "X"
            rows.append([
                r["common"], genus, epithet, count, f"{r['photos']} photo(s)", c["place"][:255],
                f"{c['lat']:.6f}" if c["lat"] is not None else "", f"{c['lon']:.6f}" if c["lon"] is not None else "",
                date, c.get("time", ""), state, country, "Incidental", "1", "", "N", "", "", comments])
    return rows


def write_ebird_files(checklists: list[dict], folder: Path, stem: str = "Vaanam eBird import") -> list[Path]:
    """Write the eBird Record Format CSV(s): no header row, each file under eBird's 1 MB limit.
    A checklist is never split across two files."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    files, buf, size = [], [], 0

    def flush():
        nonlocal buf, size
        if not buf:
            return
        p = folder / (f"{stem}.csv" if not files and not pending_more() else f"{stem} part {len(files) + 1}.csv")
        p.write_bytes("".join(buf).encode("utf-8"))   # bytes: rows already end in \r\n (text mode would double it on Windows)
        files.append(p)
        buf, size = [], 0

    blocks = []
    for c in checklists:
        s = io.StringIO()
        csv.writer(s, lineterminator="\r\n").writerows(ebird_rows([c]))
        blocks.append(s.getvalue())
    total = sum(len(b.encode("utf-8")) for b in blocks)

    def pending_more():
        return total > MAX_FILE_BYTES

    for b in blocks:
        n = len(b.encode("utf-8"))
        if buf and size + n > MAX_FILE_BYTES:
            flush()
        buf.append(b)
        size += n
    flush()
    return files
