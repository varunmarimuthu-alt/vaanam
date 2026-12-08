# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""0.20.3: review shows photos only - three per guess, three more on request, a typed name looked up."""
import pytest

from wildsort import refphotos


class R:
    def __init__(self, data=None, content=b""):
        self.data, self.content = data, content

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class INat:
    """iNaturalist stand-in: species 'Alcedo atthis' has `count` photos; anything else is unknown."""
    def __init__(self, count=8, down=False):
        self.count, self.down, self.images = count, down, 0

    def get(self, url, params=None, timeout=None):
        if self.down:
            raise ConnectionError("offline")
        if url == refphotos.API:
            hit = params["q"] == "Alcedo atthis"
            return R({"results": [{"id": 42, "name": "Alcedo atthis"}] if hit else []})
        if url == f"{refphotos.API}/42":
            return R({"results": [{"taxon_photos": [
                {"photo": {"medium_url": f"https://x/{i}.jpg", "attribution": f"(c) P{i}"}} for i in range(self.count)]}]})
        if url == f"{refphotos.API}/autocomplete":
            q = params["q"].lower()
            res = [{"name": "Alcedo atthis", "preferred_common_name": "Common Kingfisher", "rank": "species"},
                   {"name": "Alcedinidae", "preferred_common_name": "Kingfishers", "rank": "family"}]
            return R({"results": res if "kingfisher" in q or "alcedo" in q else []})
        self.images += 1
        return R(content=b"\xff\xd8x")


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(refphotos.time, "sleep", lambda s: None)


def test_three_then_three_more(tmp_path):
    s = INat()
    states = []
    assert refphotos.fetch_sets(["Alcedo atthis"], tmp_path, session=s, on_each=lambda *a: states.append(a)) == 1
    assert states == [("Alcedo atthis", "ok")] and s.images == 3
    assert refphotos.has_set("Alcedo atthis", tmp_path) and not refphotos.has_set("Alcedo atthis", tmp_path, 6)
    assert refphotos.fetch_sets(["Alcedo atthis"], tmp_path, session=s, n=6) == 1
    assert s.images == 6                                   # only the three new ones downloaded
    got = refphotos.cached_set("Alcedo atthis", tmp_path, n=6)
    assert len(got) == 6 and got[5][1] == "(c) P5" and got[0][1] == "(c) P0"
    assert refphotos.fetch_sets(["Alcedo atthis"], tmp_path, session=s, n=6) == 0 and s.images == 6


def test_species_with_few_photos_is_not_asked_again(tmp_path):
    s = INat(count=2)
    refphotos.fetch_sets(["Alcedo atthis"], tmp_path, session=s, n=6)
    assert refphotos.missing_sets(["Alcedo atthis"], tmp_path, n=6) == []
    states = []
    refphotos.fetch_sets(["Nowhere bird"], tmp_path, session=s, on_each=lambda *a: states.append(a))
    assert states == [("Nowhere bird", "none")] and refphotos.missing_sets(["Nowhere bird"], tmp_path) == []


def test_offline_reports_every_species_and_retries_later(tmp_path):
    states = []
    assert refphotos.fetch_sets(["Alcedo atthis", "Ceryle rudis"], tmp_path, session=INat(down=True),
                                on_each=lambda *a: states.append(a)) == 0
    assert states == [("Alcedo atthis", "offline"), ("Ceryle rudis", "offline")]
    assert refphotos.missing_sets(["Alcedo atthis", "Ceryle rudis"], tmp_path) == ["Alcedo atthis", "Ceryle rudis"]


def test_missing_keeps_the_order_given(tmp_path):
    assert refphotos.missing_sets(["B b", "A a", "B b"], tmp_path) == ["B b", "A a"]


def test_typed_name_is_looked_up(tmp_path):
    s = INat()
    assert refphotos.resolve("common kingfisher", tmp_path, session=s) == ("Alcedo atthis", "Common Kingfisher")
    assert refphotos.resolve("Common Kingfisher (Alcedo atthis)", tmp_path, session=s)[0] == "Alcedo atthis"
    assert refphotos.resolve("zzz", tmp_path, session=s) is None
    # remembered: works offline afterwards
    assert refphotos.resolve("Common Kingfisher", tmp_path, session=INat(down=True))[0] == "Alcedo atthis"
    assert refphotos.resolve("other bird", tmp_path, session=INat(down=True)) is None
