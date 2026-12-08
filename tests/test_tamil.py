# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Tamil names are shown in the app only, from real sources, in Tamil script."""
import json

from wildsort import tamil


class Resp:
    def __init__(self, data, code=200):
        self.data, self.status_code = data, code

    def json(self):
        return self.data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class Session:
    def __init__(self):
        self.calls = []

    def get(self, url, params=None, headers=None, timeout=None):
        self.calls.append((url, dict(params or {})))
        if "ebird" in url:
            assert params["locale"] == "ta" and headers["X-eBirdApiToken"] == "k"
            return Resp([{"sciName": "Alcedo atthis", "comName": "மீன்கொத்தி"},
                         {"sciName": "Ocyceros griseus", "comName": "Malabar Gray Hornbill"}])   # English: ignored
        q = params["q"]
        if q == "Panthera tigris":
            return Resp({"results": [{"name": "Panthera tigris", "preferred_common_name": "புலி"}]})
        return Resp({"results": [{"name": q, "preferred_common_name": "Some English Name"}]})


def test_sources_and_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(tamil.time, "sleep", lambda s: None)
    t = tamil.TamilNames(tmp_path / "tamil.json")
    sess = Session()
    found = t.fetch(["Alcedo atthis", "Panthera tigris", "Ocyceros griseus"], ebird_key="k", session=sess)
    assert found == 2
    assert t.get("alcedo atthis") == "மீன்கொத்தி"
    assert t.get("Panthera tigris") == "புலி"
    assert t.get("Ocyceros griseus") == ""                       # no Tamil-script name: nothing shown
    saved = json.loads((tmp_path / "tamil.json").read_text(encoding="utf-8"))
    assert "ocyceros griseus" in saved["names"]                  # remembered as "none found"
    again = tamil.TamilNames(tmp_path / "tamil.json")
    sess2 = Session()
    assert again.fetch(["Alcedo atthis", "Ocyceros griseus"], ebird_key="k", session=sess2) == 0
    assert sess2.calls == []                                     # nothing looked up twice


def test_offline_is_harmless(tmp_path):
    class Down:
        def get(self, *a, **k):
            raise OSError("no network")
    t = tamil.TamilNames(tmp_path / "tamil.json")
    assert t.fetch(["Alcedo atthis"], session=Down()) == 0
    assert t.missing(["Alcedo atthis"]) == ["Alcedo atthis"]    # tried again next time


def test_tamil_never_reaches_folder_names(shoot_free=None):
    from wildsort.categories import Taxon, species_folder
    assert all(ord(c) < 0x0B80 or ord(c) > 0x0BFF
               for c in species_folder(Taxon("Alcedo atthis", "Common Kingfisher", "bird"), "common_sci"))
