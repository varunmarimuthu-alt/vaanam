# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""eBird checklists (fake eBird server), merging with iNaturalist, review edits."""
from pathlib import Path

import pytest

from wildsort import ebird, location, settings, sorter
from wildsort.categories import Decision
from wildsort.location import Checklist
from wildsort.rawfiles import RawFile

TAXONOMY = [
    {"speciesCode": "comkin1", "sciName": "Alcedo atthis", "comName": "Common Kingfisher", "category": "species"},
    {"speciesCode": "malgrh1", "sciName": "Ocyceros griseus", "comName": "Malabar Grey Hornbill", "category": "species"},
    {"speciesCode": "indrol2", "sciName": "Coracias benghalensis", "comName": "Indian Roller", "category": "species"},
    {"speciesCode": "piekin1", "sciName": "Ceryle rudis", "comName": "Pied Kingfisher", "category": "species"},
]
ROUTES = {
    "ref/region/list/country/world": [{"code": "IN", "name": "India"}, {"code": "KE", "name": "Kenya"}],
    "ref/region/list/subnational1/IN": [{"code": "IN-KA", "name": "Karnataka"}, {"code": "IN-KL", "name": "Kerala"},
                                         {"code": "IN-TN", "name": "Tamil Nadu"}, {"code": "IN-GA", "name": "Goa"},
                                         {"code": "IN-AP", "name": "Andhra Pradesh"}, {"code": "IN-TG", "name": "Telangana"},
                                         {"code": "IN-PY", "name": "Puducherry"}],
    "ref/taxonomy/ebird": TAXONOMY,
    "product/spplist/IN-KA": ["comkin1", "indrol2", "x-unknown"],
    "product/spplist/IN-KL": ["comkin1", "malgrh1"],
    "product/spplist/L123": ["malgrh1"],
    "ref/hotspot/IN-KA": [{"locId": "L123", "locName": "Nagarhole National Park", "numSpeciesAllTime": 300},
                          {"locId": "L999", "locName": "City lake", "numSpeciesAllTime": 120}],
    "ref/hotspot/geo": [{"locId": "L5", "lat": 12.0, "lng": 76.1, "subnational1Code": "IN-KA", "countryCode": "IN"}],
}


class FakeResp:
    def __init__(self, code, data):
        self.status_code, self._data = code, data

    def json(self):
        return self._data


class FakeSession:
    def __init__(self, key_ok=True):
        self.calls, self.key_ok = [], key_ok

    def get(self, url, params=None, headers=None, timeout=None):
        path = url.split("/v2/", 1)[1]
        self.calls.append(path)
        assert headers["X-eBirdApiToken"]
        if not self.key_ok:
            return FakeResp(403, {})
        if path not in ROUTES:
            return FakeResp(404, {})
        return FakeResp(200, ROUTES[path])


@pytest.fixture(autouse=True)
def cache(tmp_path, monkeypatch):
    monkeypatch.setattr(ebird, "CACHE", tmp_path / "ebird")
    monkeypatch.setattr(location, "CACHE_DIR", tmp_path / "checklists")


def test_checklist_for_state_and_park():
    eb = ebird.EBird("k", log=lambda m: None, session=FakeSession())
    c = eb.checklist(["IN-KA"], "Karnataka")
    assert set(c.species) == {"alcedo atthis", "coracias benghalensis"}
    assert c.allows("Alcedo atthis", "bird") and not c.allows("Ceryle rudis", "bird")
    assert c.allows("Panthera tigris", "mammal")          # eBird only restricts birds
    parks = eb.hotspots("IN-KA")
    assert parks[0][1] == "Nagarhole National Park" and len(parks) == 1
    assert set(eb.checklist(["L123"]).species) == {"ocyceros griseus"}


def test_preset_resolves_state_names():
    eb = ebird.EBird("k", log=lambda m: None, session=FakeSession())
    codes = eb.resolve_preset(next(p for p in ebird.PRESETS if p.startswith("India - South")))
    assert codes == ["IN-KA", "IN-KL", "IN-TN", "IN-AP", "IN-TG", "IN-GA", "IN-PY"]
    assert eb.resolve_preset("East Africa (Kenya, Tanzania, Uganda, Rwanda)") == ["KE", "TZ", "UG", "RW"]


def test_cache_works_offline():
    s1 = FakeSession()
    ebird.EBird("k", log=lambda m: None, session=s1).checklist(["IN-KA"])
    s2 = FakeSession()
    ebird.EBird("k", log=lambda m: None, session=s2).checklist(["IN-KA"])
    assert s2.calls == []                                   # everything came from the cache


def test_bad_key_message():
    eb = ebird.EBird("bad", log=lambda m: None, session=FakeSession(key_ok=False))
    with pytest.raises(ebird.EBirdError, match="rejected the API key"):
        eb.countries()
    with pytest.raises(ebird.EBirdError, match="free"):
        ebird.EBird("", log=lambda m: None)


def test_gps_finds_state():
    eb = ebird.EBird("k", log=lambda m: None, session=FakeSession())
    assert eb.region_for_gps(12.05, 76.1) == ("IN-KA", "IN-KA")


def test_merge_ebird_birds_with_inat_rest():
    inat = Checklist("inat", "iNat", {"bird", "mammal"})
    inat.species["ceryle rudis"] = ("Ceryle rudis", "Pied Kingfisher", "bird")
    inat.species["panthera tigris"] = ("Panthera tigris", "Tiger", "mammal")
    eb = Checklist("eb", "eBird", {"bird"})
    eb.species["alcedo atthis"] = ("Alcedo atthis", "Common Kingfisher", "bird")
    m = ebird.merge(eb, inat)
    assert m.allows("Alcedo atthis", "bird") and not m.allows("Ceryle rudis", "bird")
    assert m.allows("Panthera tigris", "mammal") and not m.allows("Panthera leo", "mammal")


def test_location_service_uses_ebird_preset(monkeypatch):
    s = dict(settings.DEFAULTS, ebird_api_key="k", use_gps=True,
             ebird_preset=next(p for p in ebird.PRESETS if p.startswith("India - South")))
    svc = location.LocationService(s, log=lambda m: None)
    monkeypatch.setattr(svc, "for_region", lambda text: None)    # no iNaturalist in tests
    fake = FakeSession()
    real = ebird.EBird.__init__
    monkeypatch.setattr(ebird.EBird, "__init__", lambda self, key, log=print, session=None: real(self, key, log, fake))
    c = svc.for_photo(None)
    assert c is not None and {"alcedo atthis", "ocyceros griseus"} <= set(c.species)
    c2 = svc.for_photo((12.0, 76.0))                              # GPS -> Karnataka only
    assert "ocyceros griseus" not in c2.species and "alcedo atthis" in c2.species


# ------------------------------------------------------------------ review edits

def item(folder="Birds/Tiger (Panthera tigris)", focus=""):
    it = sorter.PlanItem(RawFile(Path("/x/a.NEF")), Decision(folder, "sorted", "bird", "", "", 0.6, "ai"))
    it.focus = focus
    return it


def test_set_destination_parses_species():
    it = item()
    sorter.set_destination(it, "Birds/Malabar Grey Hornbill (Ocyceros griseus)", settings.DEFAULTS)
    d = it.decision
    assert (d.folder, d.category, d.common, d.scientific, d.engine) == (
        "Birds/Malabar Grey Hornbill (Ocyceros griseus)", "bird", "Malabar Grey Hornbill", "Ocyceros griseus", "you")
    sorter.set_destination(it, "Other Nature/Insects & Spiders", settings.DEFAULTS)
    assert it.decision.category == "insect"
    sorter.set_destination(it, "Mammals/Panthera tigris", settings.DEFAULTS)
    assert it.decision.scientific == "Panthera tigris"
    sorter.set_destination(it, 'Birds/Bad: "name"?', settings.DEFAULTS)
    assert it.decision.folder == "Birds/Bad name"


def test_focus_subfolder_follows_the_photo():
    s = dict(settings.DEFAULTS, culling=True)
    it = item("Birds/Tiger (Panthera tigris)/Culled", focus="reject")
    sorter.set_destination(it, "Birds/Indian Roller (Coracias benghalensis)", s)
    assert it.decision.folder == "Birds/Indian Roller (Coracias benghalensis)/Culled"
    sorter.set_focus(it, "keeper", s)
    assert it.decision.folder == "Birds/Indian Roller (Coracias benghalensis)/Sharp" and it.focus == "keeper"
    sorter.set_focus(it, "reject", s)
    assert it.decision.folder.endswith("/Culled")
    sorter.set_destination(it, "Birds/Indian Roller (Coracias benghalensis)/Sharp", s)   # typed with subfolder
    assert it.decision.folder == "Birds/Indian Roller (Coracias benghalensis)/Culled"    # focus still decides
    sorter.set_destination(it, "Needs Review", s)
    assert it.decision.status == "review" and it.focus == ""
    assert sorter.base_folder("Birds/X (Y z)/Rejects") == "Birds/X (Y z)"              # 0.2-0.5 folder name


def test_flag_mode_keeps_species_folder():
    s = dict(settings.DEFAULTS, culling=True, cull_mode="flag")
    it = item("Birds/Tiger (Panthera tigris)")
    sorter.set_focus(it, "reject", s)
    assert it.decision.folder == "Birds/Tiger (Panthera tigris)" and it.focus == "reject"


def test_location_known(monkeypatch, tmp_path):
    files = [RawFile(tmp_path / "a.NEF")]
    monkeypatch.setattr(sorter.rawfiles, "read_metadata", lambda p: (None, None, ""))
    assert not sorter.location_known(dict(settings.DEFAULTS), files)
    assert sorter.location_known(dict(settings.DEFAULTS, ebird_preset="Sri Lanka"), files)
    monkeypatch.setattr(sorter.rawfiles, "read_metadata", lambda p: (None, (7.0, 80.0), ""))
    assert not sorter.location_known(dict(settings.DEFAULTS), files)     # photo GPS is ignored by default
    assert sorter.location_known(dict(settings.DEFAULTS, use_gps=True), files)


def test_runs_without_console(monkeypatch, tmp_path):
    """pythonw.exe (desktop shortcut) has no stdout/stderr; downloads must not crash."""
    import sys
    from wildsort import _console
    monkeypatch.setattr(settings, "USER_DIR", tmp_path)
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    _console.ensure_streams()
    sys.stderr.write("progress 10%\r")   # what tqdm / huggingface_hub do
    print("hello")
    sys.stderr.flush()
    assert "hello" in (tmp_path / "logs" / "wildsort.log").read_text(encoding="utf-8")


# ------------------------------------------------------------------ mammals from iNaturalist (0.5)

INAT = {  # iconic taxon id -> species in a fake place
    3: [("Alcedo atthis", "Common Kingfisher")],
    40151: [("Panthera tigris", "Tiger"), ("Axis axis", "Chital"), ("Elephas maximus", "Asian Elephant")],
    26036: [("Naja naja", "Spectacled Cobra")],
    20978: [],
}


def fake_inat(calls):
    def _get(path, params):
        calls.append((path, dict(params)))
        if path == "places/autocomplete":
            return {"results": [{"id": 100 + len(params["q"]), "display_name": params["q"] + ", IN"}]}
        rows = INAT[params["taxon_id"]]
        if params.get("place_id") == 110:      # "Tamil Nadu" (100 + 10 letters): a shorter list
            rows = rows[:1]
        return {"total_results": len(rows),
                "results": [{"taxon": {"name": n, "rank": "species", "preferred_common_name": c}} for n, c in rows]}
    return _get


def test_preset_place_names():
    south = next(p for p in ebird.PRESETS if p.startswith("India - South"))
    assert ebird.preset_place_names(south)[:2] == ["Karnataka", "Kerala"]
    assert ebird.preset_place_names("East Africa (Kenya, Tanzania, Uganda, Rwanda)") == ["Kenya", "Tanzania", "Uganda", "Rwanda"]


def test_mammals_for_park_point_and_places():
    calls = []
    s = dict(settings.DEFAULTS, inat_point=[12.0, 76.1, 30], ebird_region_label="Nagarhole NP")
    svc = location.LocationService(s, log=lambda m: None)
    svc._get = fake_inat(calls)
    c = svc.for_area()
    assert c.allows("Panthera tigris", "mammal") and not c.allows("Panthera leo", "mammal")
    assert any(p.get("radius") == 30 and p.get("lat") == 12.0 for _path, p in calls)
    calls.clear()
    s2 = dict(settings.DEFAULTS, inat_places=["Karnataka", "Kerala"])
    svc2 = location.LocationService(s2, log=lambda m: None)
    svc2._get = fake_inat(calls)
    u = svc2.for_area()
    assert {"panthera tigris", "naja naja", "alcedo atthis"} <= set(u.species)
    assert sum(1 for path, _p in calls if path == "places/autocomplete") == 2


def test_download_checklists_birds_and_mammals(monkeypatch):
    south = next(p for p in ebird.PRESETS if p.startswith("India - South"))
    sel = {"preset": south, "inat_places": ["Karnataka"], "inat_point": []}
    fake = FakeSession()
    real = ebird.EBird.__init__
    monkeypatch.setattr(ebird.EBird, "__init__", lambda self, key, log=print, session=None: real(self, key, log, fake))
    monkeypatch.setattr(location.LocationService, "_get", lambda self, path, params: fake_inat([])(path, params))
    birds, others, _ = ebird.download_checklists(dict(settings.DEFAULTS, ebird_api_key="k"), sel)
    assert "ocyceros griseus" in birds.species and "panthera tigris" in others.species
    text = ebird.checklist_summary(south, birds, others)
    assert "birds (eBird)" in text and "3 mammals" in text and "1 reptiles & amphibians" in text
    # without an eBird key, birds come from iNaturalist too
    birds2, others2, _ = ebird.download_checklists(dict(settings.DEFAULTS), sel)
    assert birds2 is None and "1 birds (iNaturalist)" in ebird.checklist_summary("x", birds2, others2)


def test_apply_selection_stores_mammal_area():
    s = dict(settings.DEFAULTS)
    ebird.apply_selection(s, {"codes": ["L123"], "label": "India / Karnataka / Nagarhole National Park",
                              "inat_places": [], "inat_point": [12.0, 76.1, 30]})
    assert s["ebird_regions"] == ["L123"] and s["inat_point"] == [12.0, 76.1, 30] and s["inat_places"] == []
    assert s["region_hint"] == "Nagarhole National Park"


def test_photo_without_gps_gets_birds_and_mammals(monkeypatch):
    s = dict(settings.DEFAULTS, ebird_api_key="k", ebird_regions=["IN-KA"], ebird_region_label="Karnataka",
             inat_places=["Karnataka"])
    svc = location.LocationService(s, log=lambda m: None)
    svc._get = fake_inat([])
    fake = FakeSession()
    real = ebird.EBird.__init__
    monkeypatch.setattr(ebird.EBird, "__init__", lambda self, key, log=print, session=None: real(self, key, log, fake))
    c = svc.for_photo(None)
    assert c.allows("Coracias benghalensis", "bird")            # eBird birds
    assert c.allows("Axis axis", "mammal") and not c.allows("Panthera leo", "mammal")   # iNat mammals
    assert not c.allows("Ocyceros griseus", "bird")             # not on the Karnataka eBird list


# ------------------------------------------------------------------ API key check (0.6)

def test_key_check_reports_each_key():
    from wildsort import keys

    class S:
        def get(self, url, headers=None, timeout=None):
            ok = headers.get("X-eBirdApiToken") == "good" or headers.get("x-goog-api-key") == "good"
            return FakeResp(200 if ok else 401, {})
    res = keys.test_keys({"ebird_api_key": "good", "gemini_api_key": "bad", "claude_api_key": ""}, session=S())
    assert res["ebird"] == "ok" and "rejected" in res["gemini"] and "claude" not in res


def test_new_defaults():
    assert settings.DEFAULTS["culling"] is False and settings.DEFAULTS["welcome_done"] is False
    assert settings.DEFAULTS["cull_sharp_folder"] == "Sharp" and settings.DEFAULTS["cull_reject_folder"] == "Culled"


def test_manual_flags_without_focus_check_make_no_subfolders():
    it = item("Birds/Tiger (Panthera tigris)")
    sorter.set_focus(it, "reject", dict(settings.DEFAULTS))              # focus check off (default)
    assert it.decision.folder == "Birds/Tiger (Panthera tigris)" and it.focus == "reject"
    sorter.set_focus(it, "reject", dict(settings.DEFAULTS, culling=True))
    assert it.decision.folder == "Birds/Tiger (Panthera tigris)/Culled"
    sorter.set_focus(it, "keeper", dict(settings.DEFAULTS, culling=True))
    assert it.decision.folder == "Birds/Tiger (Panthera tigris)/Sharp"


# ------------------------------------------------------------------ CSV lists, top-3 guesses (0.7)

def test_csv_regional_list(tmp_path):
    p = tmp_path / "kabini.csv"
    p.write_text("common_name,scientific_name,category\nIndian Grey Hornbill,Ocyceros birostris,bird\n"
                 "Chital,Axis axis,mammal\nbad row,,bird\n", encoding="utf-8")
    c = location.manual_checklist(str(p))
    assert c.species["axis axis"] == ("Axis axis", "Chital", "mammal")
    assert c.categories == {"bird", "mammal"} and len(c) == 2
    assert not c.allows("Cervus elaphus", "mammal") and c.allows("Naja naja", "reptile")
    t = tmp_path / "list.txt"
    t.write_text("# comment\nAlcedo atthis\n")
    assert location.manual_checklist(str(t)).categories == {"bird", "mammal"}


def test_top3_guesses_and_quick_accept():
    from wildsort.categories import Prediction, Taxon
    pred = Prediction(scene={"bird": 0.6}, taxa=[
        Taxon("Ocyceros birostris", "Indian Grey Hornbill", "bird", 0.41),
        Taxon("Ocyceros griseus", "Malabar Grey Hornbill", "bird", 0.33),
        Taxon("Ocyceros birostris", "dup", "bird", 0.1),
        Taxon("Anthracoceros coronatus", "Malabar Pied Hornbill", "bird", 0.12)])
    g = sorter.top_guesses(pred)
    assert [x[1] for x in g] == ["Ocyceros birostris", "Ocyceros griseus", "Anthracoceros coronatus"]
    it = item("_Needs_Review")
    sorter.accept_guess(it, 1, g[1], settings.DEFAULTS)
    d = it.decision
    assert d.folder == "Birds/Malabar Grey Hornbill (Ocyceros griseus)" and d.status == "sorted"
    assert d.scientific == "Ocyceros griseus" and "guess #2" in d.reason
    insect = ("Lime Swallowtail", "Papilio demoleus", 0.5, "insect")
    sorter.accept_guess(it, 0, insect, settings.DEFAULTS)
    assert it.decision.folder == "Other Nature/Insects & Spiders" and it.decision.common == "Lime Swallowtail"


def test_cloud_returns_three_guesses():
    from wildsort.engines.cloud import CloudEngine
    p = CloudEngine.parse('{"category":"bird","common_name":"Indian Grey Hornbill","scientific_name":'
                          '"Ocyceros birostris","confidence":0.7,"alternatives":[{"common_name":"Malabar Grey Hornbill",'
                          '"scientific_name":"Ocyceros griseus","confidence":0.9},"junk",{"confidence":"x"}]}', "gemini")
    g = sorter.top_guesses(p)
    assert len(g) == 2 and g[1][1] == "Ocyceros griseus" and g[1][2] <= 0.7   # alternative never outranks the pick


def test_megadetector_v6_result_parsing():
    from types import SimpleNamespace
    from wildsort.detector import parse_v6
    det = SimpleNamespace(xyxy=[[100, 50, 300, 250], [0, 0, 10, 10], [500, 0, 640, 480]],
                          confidence=[0.92, 0.05, 0.81], class_id=[0, 0, 1])
    boxes = parse_v6({"detections": det}, 640, 480)
    assert [b.kind for b in boxes] == ["animal", "person"]             # low-confidence box dropped
    a = boxes[0]
    assert abs(a.x0 - 100 / 640) < 1e-9 and abs(a.y1 - 250 / 480) < 1e-9
    assert parse_v6({"detections": {"xyxy": [[0.1, 0.1, 0.5, 0.5]], "confidence": [0.9], "class_id": [2]}},
                    640, 480)[0].kind == "vehicle"
    assert parse_v6({}, 10, 10) == []
