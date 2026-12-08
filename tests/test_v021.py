# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""0.21: the place typed freely (spelling forgiven), lists of the place in the trip's month (migrants too),
the country as the fallback and the AI after that - no continents; the species index refreshed weekly and
never deleted; disk space and the review photos."""
import json

import pytest

from wildsort import geo, location, storage, worldlists
from wildsort.categories import Taxon
from wildsort.engines.offline import soft_list
from wildsort.location import AREA, COUNTRY, IN_SEASON, Checklist, LocationService


class R:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class Web:
    """Photon finds 'thatekad' (a typo); iNaturalist knows nothing of it."""
    def __init__(self):
        self.asked = []

    def get(self, url, params=None, timeout=None):
        self.asked.append((url, dict(params or {})))
        if url == geo.PHOTON:
            if "thatekad" in params["q"].lower() or "thattekad" in params["q"].lower():
                return R({"features": [{"geometry": {"coordinates": [76.68, 10.13]},
                                        "properties": {"name": "Thattekad Bird Sanctuary", "state": "Kerala",
                                                       "country": "India", "countrycode": "IN",
                                                       "type": "locality", "extent": [76.6, 10.2, 76.75, 10.05]}}]})
            return R({"features": []})
        return R({"results": []})


def test_typo_finds_the_place_and_offers_did_you_mean():
    w = Web()
    hits = geo.search("Thatekad", session=w)
    assert hits and hits[0]["short"] == "Thattekad Bird Sanctuary" and hits[0]["cc"] == "IN"
    assert hits[0]["country"] == "India" and 15 <= hits[0]["radius_km"] <= 150
    assert hits[0]["name"] == "Thattekad Bird Sanctuary, Kerala, India"
    assert geo.did_you_mean("Thatekad", hits)["short"] == "Thattekad Bird Sanctuary"
    assert geo.did_you_mean("Thattekad", hits) is None                  # spelt right: no question


def test_offline_correction_from_known_places():
    known = ["Thattekad, Kerala, India", "Masai Mara, Kenya", "Valparai"]

    class Down:
        def get(self, *a, **k):
            raise ConnectionError("offline")
    with pytest.raises(ConnectionError):                          # offline: said so, not "check spelling"
        geo.search("Masia Mara", session=Down())
    hits = geo.search("Masia Mara", session=Down(), known=known)
    assert hits and hits[0]["name"] == "Masai Mara, Kenya"
    assert geo.correct("thatekad", known) == "Thattekad, Kerala, India"
    assert geo.correct("zzzz", known) is None


def test_season_includes_the_months_either_side():
    assert geo.season(1) == [12, 1, 2] and geo.season(12) == [11, 12, 1] and geo.season(0) == []
    assert geo.season_label(3) == "Feb–Apr"


def _svc(tmp_path, monkeypatch, s=None):
    monkeypatch.setattr(location, "CACHE_DIR", tmp_path / "lists")
    monkeypatch.setattr(location, "_PLACES", {})
    monkeypatch.setattr(location, "_save_places", lambda: None)
    s = s or {"place": "Thattekad Bird Sanctuary, Kerala, India", "place_point": [10.13, 76.68],
              "place_cc": "IN", "place_country": "India", "place_radius_km": 30, "trip_month": 1}
    svc = LocationService(s, log=lambda m: None)
    svc.categories = ["bird"]
    calls = []

    def get(path, params):
        calls.append((path, dict(params)))
        if path == "places/autocomplete":
            return {"results": [{"id": 6681, "display_name": "India", "admin_level": 0}]}
        if path == "places/6681":
            return {"results": [{"id": 6681, "admin_level": 0, "display_name": "India"}]}
        if path == "observations/species_counts":
            if params.get("place_id") == 6681:                    # the country
                names = ["Alcedo atthis", "Pavo cristatus", "Grus grus", "Ocyceros griseus"]
            elif params.get("month"):                             # around the place, Dec-Feb
                names = ["Alcedo atthis", "Grus grus"]             # a winter migrant
            else:                                                 # around the place, all year
                names = ["Alcedo atthis", "Grus grus", "Ocyceros griseus"] + [f"Filler bird{i}" for i in range(45)]
            return {"results": [{"taxon": {"name": n, "rank": "species"}} for n in names],
                    "total_results": len(names)}
        raise AssertionError(path)
    svc._get = get
    return svc, calls


def test_place_list_weights_season_area_country(tmp_path, monkeypatch):
    svc, calls = _svc(tmp_path, monkeypatch)
    c = svc.for_photo(None)
    assert c.key == "area_+10.13_+76.68_30_m1"
    assert c.weight("Alcedo atthis") == IN_SEASON and c.weight("Grus grus") == IN_SEASON      # migrant in season
    assert c.weight("Ocyceros griseus") == AREA                     # recorded there, not in Dec-Feb
    assert c.weight("Pavo cristatus") == COUNTRY                    # only elsewhere in India
    assert c.weight("Haliaeetus leucocephalus") == 0.0
    month_calls = [p for path, p in calls if path == "observations/species_counts" and p.get("month")]
    assert month_calls and month_calls[0]["month"] == "12,1,2" and month_calls[0]["radius"] == 30
    assert c.info["season"] == "Dec–Feb" and c.info["country_name"] == "India"
    assert "recorded there in Dec–Feb" in location.describe(c)
    n = len(calls)
    for _ in range(30):                          # once per run, not once per photo
        assert svc.for_photo(None) is c
    assert len(calls) == n
    svc2 = LocationService(dict(svc.s), log=lambda m: None)    # next run: saved, no network
    svc2._get = lambda *a: (_ for _ in ()).throw(AssertionError("no network during a sort"))
    assert svc2.for_photo(None).weight("Grus grus") == IN_SEASON


def test_no_continent_or_world_list_anywhere():
    assert not hasattr(location, "CONTINENTS")
    assert "continent" not in LocationService.WIDER
    assert LocationService({}, log=lambda m: None).for_photo(None) is None    # no place: the AI alone


def test_remote_place_looks_further_out(tmp_path, monkeypatch):
    svc, calls = _svc(tmp_path, monkeypatch)
    real = svc._get

    def sparse(path, params):
        if path == "observations/species_counts" and "lat" in params and params["radius"] == 30:
            return {"results": [{"taxon": {"name": "Alcedo atthis", "rank": "species"}}], "total_results": 1}
        return real(path, params)
    svc._get = sparse
    c = svc.for_photo(None)
    assert c.info["radius_km"] == 75


def _taxa(*pairs):
    return [Taxon(sci, sci, "bird", score) for sci, score in pairs]


def test_soft_list_prefers_the_season_then_the_area_then_the_country():
    c = Checklist("area", "Thattekad", {"bird"})
    for sci, w in (("A in", IN_SEASON), ("B area", AREA), ("C country", COUNTRY)):
        c.species[sci.lower()] = (sci, "", "bird"); c.weights[sci.lower()] = w
    c.info = {"month": 1, "season": "Dec–Feb", "in_season": 1, "country_name": "India"}
    t = _taxa(("C country", 0.40), ("A in", 0.35))
    assert soft_list(t, c) == "" and t[0].scientific == "A in"
    t = _taxa(("D nowhere", 0.5), ("C country", 0.3))
    assert soft_list(t, c) == "" or t[0].scientific == "C country"
    t = _taxa(("B area", 0.9), ("A in", 0.05))
    assert "not usually in Dec–Feb" in soft_list(t, c)
    t = _taxa(("C country", 0.9), ("A in", 0.02))
    assert "only elsewhere in India" in soft_list(t, c)
    t = _taxa(("D nowhere", 0.95), ("A in", 0.01))
    assert "not on the Thattekad list" in soft_list(t, c)        # strong evidence still wins: the AI decides


def test_weekly_refresh_of_the_species_index_keeps_saved_lists(tmp_path, monkeypatch):
    svc, calls = _svc(tmp_path, monkeypatch)
    s = svc.s
    svc.for_photo(None)
    worldlists.remember(s, svc.area_spec())
    assert len(s["recent_areas"]) == 1 and worldlists.needs_update(s)
    n = len(calls)
    res = worldlists.update(s, log=lambda m: None, service=svc)
    assert res == {"updated": 0, "kept": 1, "failed": []}          # less than a week old: kept
    assert len(calls) == n and not worldlists.needs_update(s)
    res = worldlists.update(s, log=lambda m: None, service=svc, force=True)
    assert res["updated"] == 1 and len(calls) > n
    names = [r[0] for r in worldlists.status()]
    assert any("Thattekad" in x and "Dec–Feb" in x for x in names) and "India (country)" in names

    svc._get = lambda *a: (_ for _ in ()).throw(ConnectionError("offline"))
    res = worldlists.update(s, log=lambda m: None, service=svc, force=True)
    assert res["failed"] and location.load_cached("area_+10.13_+76.68_30_m1", max_age_days=0) is not None


def test_storage_counts_and_frees_only_review_photos(tmp_path, monkeypatch):
    monkeypatch.setattr(storage, "USER_DIR", tmp_path)
    monkeypatch.setattr(storage, "APP_DIR", tmp_path / "app")
    from wildsort import previewcache
    monkeypatch.setattr(previewcache, "cache_dir", lambda: tmp_path / "cache" / "previews")
    (tmp_path / "checklists").mkdir(); (tmp_path / "checklists" / "area_x.json").write_text("x" * 1000)
    rp = tmp_path / "refphotos"; rp.mkdir()
    for n in ("alcedo_atthis_1.jpg", "alcedo_atthis.set.json", "nowhere.none"):
        (rp / n).write_text("y" * 500)
    (rp / "names.json").write_text("{}")
    u = storage.usage()
    by = {k: n for k, _name, n, _f in u["parts"]}
    assert by["index"] == 1000 and by["review"] == 1502 and u["total"] >= 2502
    assert storage.clear_review_photos(rp) == 1500
    assert [p.name for p in rp.iterdir()] == ["names.json"]
    assert (tmp_path / "checklists" / "area_x.json").exists()        # the species index is never deleted
    assert storage.human(1536) == "2 KB" and storage.human(5 * 1024 ** 3) == "5.0 GB"


def test_month_goes_to_the_cloud_ai_too(tmp_path, monkeypatch):
    from tests.test_sorter import make_sorter
    s = make_sorter()
    s.s.update({"place": "Thattekad", "trip_month": 3, "location_filter": False})
    s._locations([type("F", (), {"path": tmp_path / "a.NEF", "gps": None})()])
    assert s._region[str(tmp_path / "a.NEF")] == "Thattekad, in March"


@pytest.mark.parametrize("text", ["", "ab"])
def test_short_text_is_not_searched(text):
    assert geo.search(text, session=Web()) == []


def test_saved_list_round_trip_keeps_weights(tmp_path, monkeypatch):
    monkeypatch.setattr(location, "CACHE_DIR", tmp_path)
    c = Checklist("area_k", "Here", {"bird"}); c.species["a b"] = ("A b", "", "bird"); c.weights["a b"] = AREA
    c.info = {"month": 2}
    location._save(c)
    d = location.load_cached("area_k", max_age_days=0)
    assert d.weight("A b") == AREA and d.info["month"] == 2
    assert json.loads((tmp_path / "area_k.json").read_text())["weights"] == {"a b": AREA}


def test_place_without_its_country_finds_it_again(tmp_path, monkeypatch):
    """A place chosen in the old place box: its country is looked up, never the previous place's."""
    s = {"place": "Masai Mara", "place_point": [-1.5, 35.1], "place_cc": "", "place_country": "", "trip_month": 8}
    svc, _calls = _svc(tmp_path, monkeypatch, s)
    hits = [{"name": "Maasai Mara, Narok, Kenya", "short": "Maasai Mara", "lat": -1.49, "lng": 35.14, "cc": "KE",
             "country": "Kenya"},
            {"name": "Mara, Tanzania", "short": "Mara", "lat": -1.8, "lng": 34.0, "cc": "TZ", "country": "Tanzania"}]
    monkeypatch.setattr(geo, "search", lambda text, **k: hits)
    spec = svc.area_spec()
    assert spec["cc"] == "KE" and spec["country"] == "Kenya" and s["place_cc"] == "KE"
