# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Life list and eBird Record Format export (0.9)."""
import csv
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from wildsort import lifelist, settings, sorter
from wildsort.categories import Decision
from wildsort.rawfiles import RawFile

T0 = datetime(2026, 11, 1, 7, 30, 0)


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(lifelist, "USER_DIR", tmp_path / "user_data")


def item(name, folder, common, sci, cat="bird", minutes=0, gps=(12.0001, 76.1001)):
    rf = RawFile(Path("/shoot") / name, taken=T0 + timedelta(minutes=minutes), gps=gps)
    return sorter.PlanItem(rf, Decision(folder, "sorted", cat, common, sci, 0.9))


def sample():
    return [
        (item("a.NEF", "Birds/Indian Grey Hornbill (Ocyceros birostris)", "Indian Grey Hornbill", "Ocyceros birostris"), "/out/a.NEF"),
        (item("b.NEF", "Birds/Indian Grey Hornbill (Ocyceros birostris)", "Indian Grey Hornbill", "Ocyceros birostris", minutes=5), "/out/b.NEF"),
        (item("c.NEF", "Birds/Common Kingfisher (Alcedo atthis)", "Common Kingfisher", "Alcedo atthis", minutes=9), "/out/c.NEF"),
        (item("d.NEF", "Mammals/Tiger (Panthera tigris)", "Tiger", "Panthera tigris", "mammal", minutes=60), "/out/d.NEF"),
        (sorter.PlanItem(RawFile(Path("/shoot/e.NEF"), taken=T0), Decision("_Needs_Review", "review")), "/out/e.NEF"),
    ]


def test_record_species_and_undo():
    ll = lifelist.LifeList()
    assert ll.record(sample(), dict(settings.DEFAULTS, use_gps=True), run="2026-11-01 08-00-00") == 4   # review photo ignored
    rows = ll.species()
    assert [r["common"] for r in rows] == ["Indian Grey Hornbill", "Common Kingfisher", "Tiger"]
    hb = rows[0]
    assert hb["photos"] == 2 and hb["first"] == "2026-11-01" and hb["first_place"] == "12.000, 76.100"
    assert lifelist.LifeList().counts() == {"bird": 2, "mammal": 1}             # saved and re-loaded
    ll.record(sample(), dict(settings.DEFAULTS, use_gps=True), run="again")                     # same photos: no duplicates
    assert len(ll.sightings) == 4
    assert lifelist.LifeList().remove_run("again") == 4


def test_area_used_when_no_gps():
    s = dict(settings.DEFAULTS, use_gps=True, ebird_region_label="Nagarhole National Park", inat_point=[12.0, 76.1, 30],
             ebird_regions=["IN-KA"])
    ll = lifelist.LifeList()
    ll.record([(item("x.NEF", "Birds/A (Alcedo atthis)", "Common Kingfisher", "Alcedo atthis", gps=None), "/o/x")],
              s, run="r")
    sx = next(iter(ll.sightings.values()))
    assert (sx.lat, sx.lon, sx.place, sx.region) == (12.0, 76.1, "Nagarhole National Park", "IN-KA")


def test_ebird_checklists_and_record_format(tmp_path):
    ll = lifelist.LifeList()
    s = dict(settings.DEFAULTS, use_gps=True, ebird_regions=["IN-KA"])
    ll.record(sample(), s, run="r")
    cls = ll.ebird_checklists()
    assert len(cls) == 1                                                  # mammals are not sent to eBird
    c = cls[0]
    assert c["date"] == "2026-11-01" and c["time"] == "07:30" and len(c["species"]) == 2
    c["species"][1]["count"] = 3                                          # numbers asked at export
    files = lifelist.write_ebird_files(cls, tmp_path)
    rows = list(csv.reader(files[0].read_text(encoding="utf-8").splitlines()))
    assert len(rows) == 2 and all(len(r) == 19 for r in rows)            # no header row, 19 columns
    hb = next(r for r in rows if r[0] == "Indian Grey Hornbill")
    assert hb[1:4] == ["Ocyceros", "birostris", "3"] and hb[8] == "11/01/2026"
    assert hb[10:13] == ["KA", "IN", "Incidental"] and hb[15] == "N" and hb[6].startswith("12.0")
    kf = next(r for r in rows if r[0] == "Common Kingfisher")
    assert kf[3] == "X"                                                   # present, not counted
    ll.mark_exported(cls)
    assert lifelist.LifeList().ebird_checklists() == []                   # only new sightings by default
    assert len(lifelist.LifeList().ebird_checklists(only_new=False)) == 1


def test_checklists_split_by_place_and_date():
    ll = lifelist.LifeList()
    pairs = [(item("a.NEF", "Birds/X", "Common Kingfisher", "Alcedo atthis"), "/o/a"),
             (item("b.NEF", "Birds/X", "Common Kingfisher", "Alcedo atthis", gps=(12.5, 76.1)), "/o/b"),
             (item("c.NEF", "Birds/X", "Common Kingfisher", "Alcedo atthis", minutes=60 * 24), "/o/c")]
    ll.record(pairs, dict(settings.DEFAULTS, use_gps=True), run="r")
    assert len(ll.ebird_checklists()) == 3
    assert len(ll.ebird_checklists(date_from="2026-11-02")) == 1


def test_large_exports_split_under_one_megabyte(tmp_path, monkeypatch):
    monkeypatch.setattr(lifelist, "MAX_FILE_BYTES", 400)
    cls = [{"date": f"2026-11-{d:02d}", "time": "07:00", "place": "P", "lat": None, "lon": None, "region": "",
            "species": [{"common": "Common Kingfisher", "scientific": "Alcedo atthis", "photos": 1, "ids": [],
                         "count": 0}] * 2} for d in range(1, 8)]
    files = lifelist.write_ebird_files(cls, tmp_path)
    assert len(files) > 1 and all(f.stat().st_size <= 400 for f in files)
    assert sum(len(f.read_text().splitlines()) for f in files) == 14     # nothing lost, no checklist split


def test_life_list_csv(tmp_path):
    ll = lifelist.LifeList()
    ll.record(sample(), dict(settings.DEFAULTS, use_gps=True), run="r")
    rows = list(csv.reader(open(ll.export_csv(tmp_path / "life.csv"), encoding="utf-8-sig")))
    assert rows[0][:3] == ["#", "common name", "scientific name"] and len(rows) == 4


def test_sort_run_records_and_undo_removes(tmp_path, monkeypatch):
    import test_sorter as ts
    shoot = tmp_path / "shoot"
    shoot.mkdir()
    ts.make_shoot(shoot, {"kingfisher_001.NEF": 0, "tiger_100.NEF": 100, "meh_200.NEF": 200}, monkeypatch)
    s = ts.make_sorter(transfer="copy", output_subfolder="Vaanam Sorted", life_list=True)
    s.apply(s.plan(shoot))
    ll = lifelist.LifeList()
    assert {r["scientific"] for r in ll.species()} == {"Alcedo atthis", "Panthera tigris"}
    assert all("Vaanam Sorted" in x.photo for x in ll.sightings.values())
    sorter.undo(shoot / "Vaanam Sorted", log=lambda m: None)
    assert lifelist.LifeList().sightings == {}
    s2 = ts.make_sorter(transfer="copy", output_subfolder="Vaanam Sorted")     # option off: nothing recorded
    s2.apply(s2.plan(shoot))
    assert lifelist.LifeList().sightings == {}
