# Vaanam (c) 2026 Varun Marimuthu - free for personal, non-commercial use (PolyForm Noncommercial 1.0.0, see LICENSE).
"""0.19: unclear frames, countries (broad lists as a hint), learning from corrections, folder explorer,
folder alternatives, the browser's ad blocker."""
import json

from test_sorter import BOXES, FAKE, S, make_shoot, make_sorter, dest  # noqa: F401
from wildsort import countries, learning, session, settings, sorter
from wildsort.categories import UNCLEAR_FOLDER, Decision, Prediction, Taxon
from wildsort.location import Checklist
from wildsort.detector import Box


def _box(x0, y0, x1, y1, conf=0.9):
    return Box("animal", conf, x0, y0, x1, y1)


def test_subject_problem_rules():
    sure = Decision("Birds/A", "sorted", "bird", "A", "A a", 0.95)
    meh = Decision("Birds/A", "sorted", "bird", "A", "A a", 0.6)
    review = Decision("_Needs_Review", "review", "bird", confidence=0.1)
    wing = _box(0.43, 0.83, 0.9, 1.0)               # a wing along the bottom edge (the 0.18 screenshot)
    assert "cut off" in sorter.subject_problem(wing, True, meh)
    assert sorter.subject_problem(wing, True, sure) == ""            # the AI still saw it clearly
    assert sorter.subject_problem(_box(0.3, 0.3, 0.6, 0.7), True, meh) == ""   # a proper bird
    assert "speck" in sorter.subject_problem(_box(0.5, 0.5, 0.52, 0.52), True, meh)
    assert "no clear animal" in sorter.subject_problem(None, True, review)
    assert sorter.subject_problem(None, False, review) == ""                   # MegaDetector did not run
    assert sorter.subject_problem(None, True, None)                             # frame check: empty frame
    land = Decision("Not Wildlife/Landscapes", "sorted", "landscape", confidence=0.5)
    assert sorter.subject_problem(None, True, land) == ""


def test_unclear_frames_go_to_their_own_folder(tmp_path, monkeypatch):
    make_shoot(tmp_path, {"kingfisher_001.NEF": 0, "kingfisher_002.NEF": 0.3, "kingfisher_003.NEF": 0.6,
                          "kingfisher_004.NEF": 0.9}, monkeypatch)
    real = BOXES.get("kingfisher")
    try:
        BOXES["kingfisher"] = [_box(0.0, 0.8, 0.5, 1.0)]          # every frame: only a wing at the edge
        plan = make_sorter(unclear_folder=True).plan(tmp_path)
    finally:
        BOXES["kingfisher"] = real
    sure = [i for i in plan.items if i.decision.status == "sorted"]
    unclear = [i for i in plan.items if i.decision.folder == UNCLEAR_FOLDER]
    # keyframes are 93 % sure (kept); frames labelled from them get the quick check and go aside
    assert sure and unclear and len(sure) + len(unclear) == 4
    assert all(i.decision.status == "unclear" and "cut off" in i.decision.reason for i in unclear)
    assert all(i.ai is i.decision for i in plan.items)


def test_skip_and_set_destination_unclear():
    it = sorter.PlanItem(None, Decision("_Needs_Review", "review", "bird", guesses=[("A", "A a", 0.4, "bird")]))
    sorter.set_destination(it, UNCLEAR_FOLDER, S)
    assert it.decision.folder == UNCLEAR_FOLDER and it.decision.status == "unclear"
    assert it.decision.guesses                       # kept: "Wrong species?" can still offer them


def test_countries_and_migration(tmp_path, monkeypatch):
    assert countries.code("India") == "IN" and "Sri Lanka" in countries.names()
    assert countries.guess_from_text("Thattekad, Kerala") == ["India"]
    assert countries.guess_from_text("Kruger, South Africa") == ["South Africa"]
    monkeypatch.setattr(settings, "USER_SETTINGS", tmp_path / "s.json")
    (tmp_path / "s.json").write_text(json.dumps({"region_hint": "Thattekad, Kerala"}))
    assert settings.load()["countries"] == ["India"]
    (tmp_path / "s.json").write_text(json.dumps({"region_hint": "x", "countries": []}))
    assert settings.load()["countries"] == []                         # your choice wins


def test_countries_drive_the_lists():
    from wildsort.location import LocationService
    svc = LocationService({"countries": ["India", "Sri Lanka"], "inat_point": [10, 76, 30]}, log=lambda m: None)
    asked = []
    svc.for_places = lambda names: asked.append(list(names)) or None
    svc.for_area()
    assert asked == [["India", "Sri Lanka"]]                          # countries beat old park points


def test_soft_list_prefers_but_never_forbids():
    from wildsort.engines.offline import soft_list
    c = Checklist("c", "India", {"bird"})
    c.species["alcedo atthis"] = ("Alcedo atthis", "Common Kingfisher", "bird")
    taxa = [Taxon("Megaceryle alcyon", "Belted Kingfisher", "bird", 0.5), Taxon("Alcedo atthis", "", "bird", 0.4)]
    note = soft_list(taxa, c)
    assert taxa[0].scientific == "Alcedo atthis" and note == ""      # the listed one wins a close call
    taxa = [Taxon("Megaceryle alcyon", "Belted Kingfisher", "bird", 0.97), Taxon("Alcedo atthis", "", "bird", 0.01)]
    note = soft_list(taxa, c)
    assert taxa[0].scientific == "Megaceryle alcyon" and "not on the India list" in note   # still possible


def _item(sci, folder, guesses=(), ai=None):
    it = sorter.PlanItem(None, Decision(folder, "sorted", "bird", sci.split()[0], sci, 0.8, guesses=list(guesses)))
    it.ai = ai or it.decision
    return it


class _Raw:
    def __init__(self, name):
        from pathlib import Path
        self.path = Path(name)


def test_learning_records_and_applies(tmp_path):
    L = learning.Learner(tmp_path)
    ai = Decision("Birds/A", "sorted", "bird", "Common Kingfisher", "Alcedo atthis", 0.7)
    items = []
    for n in range(3):
        it = _item("Pelargopsis capensis", "Birds/Stork-billed Kingfisher (Pelargopsis capensis)", ai=ai)
        it.raw = _Raw(f"k{n}.NEF")
        items.append(it)
    keep = _item("Ardea alba", "Birds/Great Egret (Ardea alba)"); keep.raw = _Raw("e.NEF")
    n, kept = L.record(items + [keep], output_dir=tmp_path / "out")
    assert (n, kept) == (3, 1)
    assert list((tmp_path / "out").rglob("Vaanam corrections *.csv"))
    assert L.summary()[0][2] == 3
    new = Decision("Birds/Common Kingfisher (Alcedo atthis)", "sorted", "bird", "Common Kingfisher",
                   "Alcedo atthis", 0.7, guesses=[("Common Kingfisher", "Alcedo atthis", 0.7, "bird"),
                                                  ("Stork-billed Kingfisher", "Pelargopsis capensis", 0.2, "bird")])
    got = L.adjust(new, lambda g: f"Birds/{g[0]} ({g[1]})")
    assert got.scientific == "Pelargopsis capensis" and "learned from your corrections" in got.reason
    lone = Decision("Birds/Common Kingfisher (Alcedo atthis)", "sorted", "bird", "Common Kingfisher",
                    "Alcedo atthis", 0.7, guesses=[("Common Kingfisher", "Alcedo atthis", 0.7, "bird")])
    got = L.adjust(lone, lambda g: "x")
    assert got.status == "review" and "corrected" in got.reason          # not trusted at 70 % any more
    sure = Decision("Birds/Common Kingfisher (Alcedo atthis)", "sorted", "bird", "Common Kingfisher",
                    "Alcedo atthis", 0.95)
    assert L.adjust(sure, lambda g: "x") is sure


def test_sorter_uses_what_it_learned(tmp_path, monkeypatch, shoot=None):
    monkeypatch.setattr(learning, "DIR", tmp_path / "learn")
    L = learning.Learner()
    ai = Decision("Birds/X", "sorted", "bird", "common kingfisher", "Alcedo atthis", 0.9)
    its = []
    for n in range(2):
        it = _item("Ceryle rudis", "Birds/Pied Kingfisher (Ceryle rudis)", ai=ai); it.raw = _Raw(f"{n}.NEF")
        its.append(it)
    L.record(its)
    (tmp_path / "s").mkdir()
    make_shoot(tmp_path / "s", {"kingfisher_001.NEF": 0}, monkeypatch)
    FAKE["kingfisher"].taxa.append(Taxon("Ceryle rudis", "pied kingfisher", "bird", 0.05))
    try:
        plan = make_sorter(learn_from_corrections=True).plan(tmp_path / "s")
    finally:
        FAKE["kingfisher"].taxa.pop()
    d = dest(plan, "kingfisher_001.NEF")
    assert d.scientific == "Ceryle rudis" and "learned" in d.reason


def test_folder_tree_and_navigation():
    items = [_item("Alcedo atthis", "Birds/Common Kingfisher (Alcedo atthis)"),
             _item("Alcedo atthis", "Birds/Common Kingfisher (Alcedo atthis)/Sharp"),
             _item("Panthera tigris", "Mammals/Tiger (Panthera tigris)")]
    items.append(sorter.PlanItem(None, Decision("_Needs_Review", "review")))
    items.append(sorter.PlanItem(None, Decision("_Needs_Review/_Unreadable", "unreadable")))
    items.append(sorter.PlanItem(None, Decision("", "pending")))
    tree = session.folder_tree(items, lambda f: sorter.base_folder(f, S))
    assert session.children(tree, "") == ["_Needs_Review", "Birds", "Mammals"]
    assert len(tree["Birds/Common Kingfisher (Alcedo atthis)"]) == 2
    assert session.is_leaf(tree, "Birds/Common Kingfisher (Alcedo atthis)")
    assert not session.is_leaf(tree, "Birds") and session.is_leaf(tree, "_Needs_Review")
    nav = session.NavHistory()
    for p in ("", "Birds", "Birds/X"):
        nav.go(p)
    assert nav.go_back() == "Birds" and nav.go_back() == "" and nav.go_back() is None
    assert nav.go_forward() == "Birds"
    nav.go("Mammals"); assert nav.go_forward() is None
    assert session.NavHistory.up("Birds/X") == "Birds" and session.NavHistory.up("Birds") == ""


def test_folder_alternatives_skip_the_current_species():
    g = [("Common Kingfisher", "Alcedo atthis", 0.6, "bird"), ("Pied Kingfisher", "Ceryle rudis", 0.3, "bird"),
         ("Stork-billed Kingfisher", "Pelargopsis capensis", 0.1, "bird")]
    items = [_item("Alcedo atthis", "Birds/K", g), _item("Alcedo atthis", "Birds/K", g[:2])]
    alts = session.folder_alternatives(items, 3)
    assert [a[1] for a in alts] == ["Ceryle rudis", "Pelargopsis capensis"]
    assert abs(sum(a[2] for a in alts) - 1.0) < 1e-6
    more = session.folder_alternatives(items, 3, extra=[("Black-capped Kingfisher", "Halcyon pileata", 1.5, "bird")])
    assert more[0][1] == "Halcyon pileata"


def test_ad_blocker_hosts():
    from importlib import util
    import sys
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent / "qtstub"))
    try:
        spec = util.find_spec("wildsort.gui_browser")
        assert spec is not None
        import wildsort.gui_browser as b
    finally:
        sys.path.pop(0)
    assert b.blocked("securepubads.g.doubleclick.net") and b.blocked("ads.example.com", {"example.com"})
    assert not b.blocked("www.inaturalist.org") and not b.blocked("duckduckgo.com")
    url = b.search_url(1, "Common Kingfisher", "Alcedo atthis")
    assert "inaturalist.org" in url and "Alcedo+atthis" in url


def test_prediction_note_kept_for_off_list_winner():
    s = make_sorter()
    p = Prediction(scene={"bird": 0.9}, taxa=[Taxon("Megaceryle alcyon", "belted kingfisher", "bird", 0.95)],
                   note="not on the India list - please check")
    d = s._decide(p)
    assert d.status == "sorted" and "not on the India list" in d.reason


def test_tamil_names_from_wikidata_and_old_misses_retried(tmp_path):
    from wildsort import tamil
    p = tmp_path / "tamil.json"
    p.write_text(json.dumps({"meta": {}, "names": {"alcedo atthis": "", "ardea alba": "பெரிய வெள்ளைக் கொக்கு"}}),
                 encoding="utf-8")
    tn = tamil.TamilNames(p)
    assert tn.missing(["Alcedo atthis", "Ardea alba"]) == ["Alcedo atthis"]   # 0.18's "none found" is asked again

    class R:
        status_code = 200

        def __init__(self, data):
            self.data = data

        def raise_for_status(self):
            pass

        def json(self):
            return self.data

    class Sess:
        def __init__(self):
            self.urls = []

        def get(self, url, params=None, headers=None, timeout=None):
            self.urls.append(url)
            if url == tamil.WIKIDATA_URL:
                assert '"Alcedo atthis"' in params["query"]
                return R({"results": {"bindings": [
                    {"n": {"value": "Alcedo atthis"}, "l": {"value": "சிறிய மீன்கொத்தி"}}]}})
            return R({"results": [{"name": "Ceryle rudis", "preferred_common_name": "Pied Kingfisher",
                                   "names": [{"name": "கரும்புள்ளி மீன்கொத்தி", "lexicon": "Tamil"}]}]})
    s = Sess()
    assert tn.fetch(["Alcedo atthis", "Ceryle rudis"], session=s) == 2
    assert tn.get("Alcedo atthis") == "சிறிய மீன்கொத்தி"
    assert tn.get("Ceryle rudis") == "கரும்புள்ளி மீன்கொத்தி"           # from iNaturalist's other names
    assert tamil.TamilNames(p).get("Alcedo atthis")                     # saved


def test_shot_summary_words():
    class I:
        def __init__(self, b):
            self.burst = b
    assert session.shot_summary([I(1), I(1), I(2), I(2), I(0)]) == "5 photos: 2 bursts + 1 single shot"
    assert session.shot_summary([I(0)]) == "1 photo"
    assert session.shot_summary([I(3), I(3)]) == "2 photos: 1 burst"


def test_place_uses_the_whole_continent_once_per_run():
    from wildsort.location import LocationService
    svc = LocationService({"place": "Thattekad", "place_point": [10.12, 76.68]}, log=lambda m: None)
    asked = []
    svc.for_wider = lambda level, text="": asked.append((level, text)) or Checklist("asia", "Asia", {"bird"})
    for _ in range(50):                         # 0.19.2 looked the place up again for every photo
        assert svc.for_photo(None).label == "Asia"
    assert asked == [("continent", "Thattekad")]


def test_continent_found_from_the_place_ancestors(tmp_path, monkeypatch):
    from wildsort import location
    monkeypatch.setattr(location, "_PLACES", {})
    monkeypatch.setattr(location, "_save_places", lambda: None)
    svc = location.LocationService({"place": "Masai Mara"}, log=lambda m: None)
    calls = []

    def get(path, params):
        calls.append(path)
        if path == "places/autocomplete":
            return {"results": [{"id": 5, "display_name": "Masai Mara, KE"}]}
        if path == "places/5":
            return {"results": [{"id": 5, "admin_level": None, "ancestor_place_ids": [97392, 7042, 5]}]}
        raise AssertionError(path)
    svc._get = get
    got = []
    svc._resolve = lambda key, fn: got.append(key) or Checklist(key, "Africa", {"bird"})
    assert svc.for_wider("continent", "Masai Mara").label == "Africa" and got == ["wider_continent_97392"]
    assert location._PLACES["continent|masai mara"] == [97392, "Africa"]
    n = len(calls)
    svc2 = location.LocationService({"place": "Masai Mara"}, log=lambda m: None)
    svc2._get = get
    svc2._resolve = lambda key, fn: Checklist(key, "Africa", {"bird"})
    svc2.for_wider("continent", "Masai Mara")
    assert len(calls) == n                     # remembered: no network the next time


def test_lists_never_stop_the_run(tmp_path, monkeypatch):
    make_shoot(tmp_path, {"kingfisher_001.NEF": 0}, monkeypatch)

    class Broken:
        def __init__(self, *a):
            pass

        def for_photo(self, gps):
            raise ConnectionError("offline")
    s = sorter.Sorter({**S, "engine": "offline", "write_xmp": False, "place": "Thattekad"}, log=print,
                      engine_factory=lambda n, s, log: __import__("test_sorter").FakeEngine(s, log),
                      detector_factory=__import__("test_sorter").FakeDetector, location_factory=Broken)
    plan = s.plan(tmp_path)
    assert dest(plan, "kingfisher_001.NEF").status == "sorted"     # identified without a list


def test_ebird_country_list_for_the_place(monkeypatch):
    from wildsort import ebird
    from wildsort.location import LocationService
    svc = LocationService({"place": "Thattekad", "place_point": [10.12, 76.68], "ebird_api_key": "k"},
                          log=lambda m: None)

    class EB:
        def __init__(self, *a):
            pass

        def area_for_gps(self, lat, lon, level="district"):
            return ("IN", "IN") if level == "country" else ("IN-KL-ER", "Ernakulam")

        def checklist(self, codes, label):
            c = Checklist("eb", label, {"bird"})
            c.codes = codes
            return c
    monkeypatch.setattr(ebird, "EBird", EB)
    assert svc._ebird(None).codes == ["IN"]
    big = ebird.union(Checklist("a", "A", {"bird"}), Checklist("b", "B", {"bird", "mammal"}))
    assert big.categories == {"bird", "mammal"}


def test_place_autocomplete_parsing():
    from wildsort.location import autocomplete

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"results": [{"id": 7, "display_name": "Thattekad Bird Sanctuary, IN-KL, IN",
                                 "location": "10.13,76.70", "admin_level": None},
                                {"id": 8, "name": "Thattekad", "location": ""}]}

    class S:
        def get(self, *a, **k):
            return R()
    got = autocomplete("Thatt", session=S())
    assert got[0] == {"id": 7, "name": "Thattekad Bird Sanctuary, IN-KL, IN", "lat": 10.13, "lng": 76.70,
                      "admin_level": None}
    assert got[1]["lat"] is None and autocomplete("Th", session=S()) == []


def test_place_migrates_from_the_old_typed_region(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "USER_SETTINGS", tmp_path / "s.json")
    (tmp_path / "s.json").write_text(json.dumps({"region_hint": "Thattekad, Kerala"}))
    assert settings.load()["place"] == "Thattekad, Kerala"


def test_world_lists_download_once_and_refresh_weekly(tmp_path, monkeypatch):
    from wildsort import location, worldlists
    monkeypatch.setattr(location, "CACHE_DIR", tmp_path / "cache")
    calls = []

    def fake_download(self, key, label, area):
        calls.append(label)
        c = Checklist(key, label, {"bird", "mammal"})
        c.species[f"{label.lower()} bird"] = (f"{label} bird", "", "bird")
        location._save(c)
        return c
    monkeypatch.setattr(location.LocationService, "_download", fake_download)
    s = {}
    assert worldlists.needs_update(s)
    res = worldlists.update(s, log=lambda m: None)
    assert res["updated"] == 6 and sorted(calls) == sorted(location.CONTINENTS.values())
    assert len(worldlists.world()) == 6 and s["lists_updated"] > 0
    assert not worldlists.needs_update(s)
    calls.clear()
    worldlists.update(s, log=lambda m: None)            # within the week: nothing downloaded again
    assert calls == []
    s["lists_updated"] -= 8 * 86400                       # a week later: due again at startup
    assert worldlists.needs_update(s)
    names = [r[0] for r in worldlists.status()]
    assert "Asia" in names and "World (all continents)" in names

    def offline(self, key, label, area):
        raise ConnectionError("offline")
    monkeypatch.setattr(location.LocationService, "_download", offline)
    res = worldlists.update(s, log=lambda m: None, force=True)
    assert len(res["failed"]) == 6 and len(worldlists.world()) == 6    # the saved lists are kept


def test_sort_uses_saved_continent_list_without_downloading(tmp_path, monkeypatch):
    from wildsort import location
    monkeypatch.setattr(location, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(location, "_PLACES", {"continent|thattekad": [97395, "Asia"]})
    old = Checklist("wider_continent_97395", "Asia", {"bird"})
    old.species["alcedo atthis"] = ("Alcedo atthis", "", "bird")
    location._save(old)
    p = location._cache_path(old.key)
    d = json.loads(p.read_text()); d["created"] = 0; p.write_text(json.dumps(d))   # very old: still used
    svc = location.LocationService({"place": "Thattekad"}, log=lambda m: None)
    svc._get = lambda *a: (_ for _ in ()).throw(AssertionError("no network during a sort"))
    assert svc.for_photo(None).label == "Asia"


def test_no_place_uses_the_world_list(tmp_path, monkeypatch):
    from wildsort import location
    monkeypatch.setattr(location, "CACHE_DIR", tmp_path / "cache")
    w = Checklist("world_all", "World", {"bird"}); w.species["a b"] = ("A b", "", "bird")
    location._save(w)
    svc = location.LocationService({}, log=lambda m: None)
    assert svc.for_photo(None).label == "World"


def test_error_log_and_crash_marker(tmp_path, monkeypatch):
    from wildsort import errorlog
    monkeypatch.setattr(errorlog, "DIR", tmp_path / "Error logs")
    monkeypatch.setattr(errorlog, "MARKER", tmp_path / "running.json")
    monkeypatch.setattr(errorlog, "_ready", False)
    import faulthandler
    import logging
    import sys
    import threading
    hooks = (sys.excepthook, threading.excepthook)
    try:
        path = errorlog.setup("test")
        errorlog.activity("Cloud check failed: error 429")
        errorlog.activity("Identifying 1 of 10")
        try:
            raise ValueError("boom")
        except ValueError:
            errorlog._excepthook(*sys.exc_info())
        for h in errorlog.log.handlers:
            h.flush()
        text = path.read_text(encoding="utf-8")
        assert "WARNING" in text and "Cloud check failed" in text and "ValueError: boom" in text
        assert errorlog.mark_running() is None                    # first start
        prev = errorlog.mark_running()                            # started again without closing: a crash
        assert prev and prev["pid"]
        errorlog.mark_closed()
        assert errorlog.mark_running() is None
        assert not errorlog.pid_alive(0) and not errorlog.pid_alive(__import__("os").getpid())
        errorlog.crash_file().write_text("\n--- start A ---\nFatal Python error: Segmentation fault\n  File x\n"
                                         "\n--- start B ---\n", encoding="utf-8")
        assert "Segmentation fault" in errorlog.last_crash_text()
    finally:
        faulthandler.disable()
        for h in list(errorlog.log.handlers):
            errorlog.log.removeHandler(h); h.close()
        if errorlog._crash_file:
            errorlog._crash_file.close()
        sys.excepthook, threading.excepthook = hooks
        logging.getLogger("vaanam")


def test_three_reference_photos_per_species(tmp_path, monkeypatch):
    from wildsort import refphotos
    monkeypatch.setattr(refphotos.time, "sleep", lambda s: None)

    class R:
        def __init__(self, data=None, content=b""):
            self.data, self.content = data, content

        def raise_for_status(self):
            pass

        def json(self):
            return self.data

    class S:
        def get(self, url, params=None, timeout=None):
            if url == refphotos.API:
                return R({"results": [{"id": 42, "name": params["q"]}]})
            if url == f"{refphotos.API}/42":
                return R({"results": [{"taxon_photos": [
                    {"photo": {"medium_url": f"https://x/{i}.jpg", "attribution": f"(c) P{i}"}} for i in range(5)]}]})
            return R(content=b"\xff\xd8x")
    assert refphotos.fetch_sets(["Alcedo atthis"], tmp_path, session=S()) == 1
    got = refphotos.cached_set("Alcedo atthis", tmp_path)
    assert len(got) == 3 and got[2][1] == "(c) P2"
    assert refphotos.missing_sets(["Alcedo atthis"], tmp_path) == []


def test_updates_and_problem_reports():
    from wildsort import updates

    class R:
        def __init__(self, code, data=None):
            self.status_code, self.data = code, data

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(self.status_code)

        def json(self):
            return self.data

    class S:
        def __init__(self, r):
            self.r = r

        def get(self, *a, **k):
            return self.r
    assert updates.latest(S(R(404))) == {"private": True}
    got = updates.latest(S(R(200, {"tag_name": "v0.21.0", "html_url": "u", "body": "notes"})))
    assert got["version"] == "0.21.0" and updates.is_newer("0.21.0", "0.20.0")
    assert not updates.is_newer("0.20.0", "0.20.0") and updates.is_newer("0.20.10", "0.20.9")
    url = updates.issue_url("0.20.0", "x" * 20000)
    assert url.startswith("https://github.com/varunmarimuthu-alt/vaanam/issues/new?") and len(url) <= 7500
