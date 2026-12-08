# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""0.18: trip report, reference photos, edit history (Ctrl+Z), progress clock, life list years / trips / map."""
import json
from datetime import datetime

from PIL import Image

from test_sorter import make_sorter, shoot  # noqa: F401  (pytest fixture)
from wildsort import lifelist, refphotos, session, tripreport
from wildsort.categories import Decision


def test_trip_report_lists_species_with_photos_and_tamil(shoot, tmp_path):  # noqa: F811
    plan = make_sorter().plan(shoot)
    out = tripreport.build(plan.items, {"region_hint": "Thattekad, Kerala"}, tmp_path / "r" / "trip.html",
                           tamil=lambda sci: "மீன்கொதி" if sci == "Alcedo atthis" else "",
                           loader=lambda p, size: Image.new("RGB", (800, 600), (40, 90, 160)))
    page = out.read_text(encoding="utf-8")
    assert "Alcedo atthis" in page and "Panthera tigris" in page
    assert "மீன்" in page                 # Tamil name shown
    assert "data:image/jpeg;base64," in page                    # best photo embedded (one file to share)
    assert "Thattekad" in page and "Varun Marimuthu" in page
    groups = dict(tripreport.species_rows(plan.items))
    kf = next(r for r in groups["bird"] if r["scientific"] == "Alcedo atthis")
    assert kf["photos"] >= 3 and kf["first"] is not None
    # unsure / not-wildlife photos are not species
    assert all(r["scientific"] for rows in groups.values() for r in rows)


def test_trip_report_survives_unreadable_pictures(shoot, tmp_path):  # noqa: F811
    plan = make_sorter().plan(shoot)

    def broken(p, size):
        raise OSError("no preview")
    page = tripreport.build(plan.items, {}, tmp_path / "t.html", loader=broken).read_text(encoding="utf-8")
    assert "Alcedo atthis" in page and "base64" not in page


class _Resp:
    def __init__(self, data=None, content=b""):
        self.data, self.content = data, content

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class _Session:
    def __init__(self):
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append(url)
        if url == refphotos.API:
            if params["q"] == "Nowhere bird":
                return _Resp({"results": []})
            return _Resp({"results": [{"name": params["q"], "default_photo": {
                "medium_url": "https://x/p.jpg", "attribution": "(c) Someone, CC BY", "license_code": "cc-by"}}]})
        return _Resp(content=b"\xff\xd8jpeg")


def test_reference_photos_download_once_and_keep_credit(tmp_path, monkeypatch):
    monkeypatch.setattr(refphotos.time, "sleep", lambda s: None)
    sess = _Session()
    assert refphotos.fetch(["Ocyceros griseus", "Nowhere bird"], tmp_path, session=sess) == 1
    pic, credit = refphotos.cached("Ocyceros griseus", tmp_path)
    assert pic is not None and pic.read_bytes().startswith(b"\xff\xd8") and "Someone" in credit
    assert refphotos.missing(["Ocyceros griseus", "Nowhere bird"], tmp_path) == []   # no photo: not asked again
    n = len(sess.calls)
    assert refphotos.fetch(["Ocyceros griseus"], tmp_path, session=sess) == 0 and len(sess.calls) == n


def test_reference_photos_offline_is_harmless(tmp_path):
    class Down:
        def get(self, *a, **k):
            raise OSError("offline")
    assert refphotos.fetch(["Ocyceros griseus"], tmp_path, session=Down()) == 0
    assert refphotos.cached("Ocyceros griseus", tmp_path) == (None, "")


class _It:
    def __init__(self, folder):
        self.decision = Decision(folder, "sorted", "bird", "A", "B c", 0.9)
        self.focus, self.best = "", False


def test_edit_history_undoes_newest_first():
    h = session.EditHistory(limit=2)
    a, b = _It("Birds/A"), _It("Birds/B")
    h.push([a], "first"); a.decision = Decision("Birds/X", "sorted"); a.focus = "reject"
    h.push([a, b], "second"); a.decision = Decision("Birds/Y", "sorted"); b.best = True
    items, label = h.undo()
    assert label == "second" and a.decision.folder == "Birds/X" and a.focus == "reject" and not b.best
    items, label = h.undo()
    assert label == "first" and a.decision.folder == "Birds/A" and a.focus == ""
    assert h.undo() == ([], "")
    for i in range(5):
        h.push([a], str(i))
    assert len(h) == 2                       # only the last `limit` edits are kept


def test_progress_clock_speed_and_time_left():
    t = iter([0.0, 0.0, 10.0, 20.0, 21.0]).__next__
    c = session.ProgressClock(clock=t)
    c.update(0, 100, "Identifying")
    c.update(0, 100, "Identifying")
    c.update(20, 100, "Identifying")              # 2 photos / s
    assert abs(c.rate - 2.0) < 1e-6
    assert c.eta_seconds(20, 100) == 40
    txt = c.text(20, 100)
    assert "2.0 photos/s" in txt and "40 s left" in txt and "20 / 100" in txt
    c.update(5, 50, "Copying")                    # a new stage starts its own clock
    assert c.rate == 0 and "about" not in c.text(5, 50) and "elapsed" in c.text(5, 50)
    assert session.fmt_duration(3725) == "1 h 02 min" and session.fmt_duration(95) == "1 min 35 s"
    assert session.stage_of("Identifying 5 of 10") == "Identifying"


def test_life_list_years_trips_and_map(tmp_path):
    ll = lifelist.LifeList(tmp_path / "ll.json")
    S = lifelist.Sighting
    ll.sightings = {
        "1": S("1", "Alcedo atthis", "Common Kingfisher", "bird", "2025-12-30T07:00:00", 10.1, 76.6, "Thattekad",
               "", "p1", "o1", "run1"),
        "2": S("2", "Panthera tigris", "Tiger", "mammal", "2026-01-03T07:00:00", None, None, "Corbett", "", "p2",
               "o2", "run2"),
        "3": S("3", "Alcedo atthis", "Common Kingfisher", "bird", "2026-01-04T07:00:00", 29.5, 78.9, "Corbett",
               "", "p3", "o3", "run2"),
    }
    assert ll.years() == ["2026", "2025"]
    assert [r["scientific"] for r in ll.species(year="2025")] == ["Alcedo atthis"]
    assert len(ll.species(run="run2")) == 2 and ll.counts(run="run2") == {"mammal": 1, "bird": 1}
    trips = ll.trips()
    assert trips[0][0] == "run2" and "Corbett" in trips[0][1] and "2 species" in trips[0][1]
    assert ll.known() == {"alcedo atthis", "panthera tigris"}
    pts = ll.map_points()
    assert len(pts) == 2                           # the sighting without coordinates is left off the map
    page = ll.write_map(tmp_path / "m.html").read_text(encoding="utf-8")
    data = json.loads(page.split("var pts=")[1].split(";")[0])
    assert {round(p["lat"], 1) for p in data} == {10.1, 29.5}
    assert "leaflet" in page and "Varun Marimuthu" in page


def test_trip_report_dates(shoot, tmp_path):  # noqa: F811
    plan = make_sorter().plan(shoot)
    page = tripreport.build(plan.items, {}, tmp_path / "t.html", loader=lambda p, s: Image.new("RGB", (10, 10)))
    assert datetime(2026, 11, 1).strftime("%d %b %Y") in page.read_text(encoding="utf-8")
