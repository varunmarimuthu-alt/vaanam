# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Run with:  python -m pytest tests -q
Uses fake recognition / detector / checklist services, so no AI models, rawpy, GPU or
internet are needed. XMP writing, sharpness maths, bursts, moves and undo are real."""
from datetime import datetime, timedelta
from pathlib import Path
import json

import numpy as np
import pytest
from PIL import Image, ImageFilter

from wildsort import categories, rawfiles, settings, sharpness, sorter, xmp
from wildsort.categories import Prediction, Taxon, decide
from wildsort.detector import Box
from wildsort.engines.base import Engine
from wildsort.engines.cloud import CloudEngine
from wildsort.location import Checklist

S = dict(settings.DEFAULTS, output_subfolder="", transfer="move", performance_mode="full",
         unclear_folder=False, learn_from_corrections=False)  # most tests: move, in place
T0 = datetime(2026, 11, 1, 7, 30, 0)
KF = "Birds/Common Kingfisher (Alcedo atthis)"

FAKE = {
    "kingfisher": Prediction(scene={"bird": 0.9}, taxa=[Taxon("Alcedo atthis", "common kingfisher", "bird", 0.93)]),
    "tiger": Prediction(scene={"mammal": 0.8}, taxa=[Taxon("Panthera tigris", "tiger", "mammal", 0.88)]),
    "blurbird": Prediction(scene={"bird": 0.6}, taxa=[Taxon("Alcedo atthis", "common kingfisher", "bird", 0.3)]),
    "butterfly": Prediction(scene={"insect": 0.8}, taxa=[Taxon("Papilio demoleus", "lime swallowtail", "insect", 0.4)]),
    "flower": Prediction(scene={"plant": 0.85}),
    "people": Prediction(scene={"person": 0.9}),
    "hills": Prediction(scene={"landscape": 0.8}),
    "tinybird": Prediction(scene={"landscape": 0.6}, taxa=[Taxon("Milvus migrans", "black kite", "bird", 0.82)]),
    "speck": Prediction(scene={"landscape": 0.8}, taxa=[Taxon("Milvus migrans", "black kite", "bird", 0.2)]),
    "meh": Prediction(scene={"landscape": 0.35, "bird": 0.3}),
    "snake": Prediction(scene={"reptile": 0.7}, taxa=[Taxon("Naja naja", "spectacled cobra", "reptile", 0.6)]),
    "hornbill": Prediction(scene={"bird": 0.9}, taxa=[Taxon("Ocyceros birostris", "indian grey hornbill", "bird", 0.9)]),
}
BOXES = {  # what the fake MegaDetector finds
    "speck": [Box("animal", 0.8, 0.45, 0.45, 0.5, 0.5)],
    "kingfisher": [Box("animal", 0.9, 0.3, 0.3, 0.6, 0.6)],
    "hornbill": [Box("animal", 0.9, 0.2, 0.2, 0.7, 0.7)],
    "jeep": [Box("vehicle", 0.9, 0.1, 0.1, 0.9, 0.9)],
}


def token(path) -> str:
    return Path(path).stem.split("_")[0].lower()


class FakeEngine(Engine):
    name = "fake"
    calls: list = []

    def predict(self, jobs):
        out = {}
        for j in jobs:
            FakeEngine.calls.append(j)
            p = FAKE.get(token(j.key), Prediction())
            out[j.key] = Prediction(dict(p.scene), [Taxon(**vars(t)) for t in p.taxa], "fake")
        return out


class FakeDetector:
    def __init__(self, s, log):
        pass

    def detect(self, img):
        return list(BOXES.get(img.info.get("token", ""), []))


class FakeLocations:
    asked: list = []

    def __init__(self, s, log):
        self.s = s

    def for_photo(self, gps):
        FakeLocations.asked.append(gps)
        c = Checklist("region_test", "Test region", {"bird", "mammal"})
        c.species["alcedo atthis"] = ("Alcedo atthis", "Common Kingfisher", "bird")
        return c


def textured(sharp: bool, size=(400, 300), seed=0) -> Image.Image:
    rng = np.random.default_rng(seed)
    img = Image.fromarray((rng.random((size[1], size[0])) * 255).astype("uint8")).convert("RGB")
    return img if sharp else img.filter(ImageFilter.GaussianBlur(4))


def make_shoot(folder: Path, frames: dict, monkeypatch, gps=None):
    """frames: name -> seconds after T0 (None = no timestamp)."""
    times = {}
    for n, sec in frames.items():
        (folder / n).write_bytes(b"raw")
        times[n] = T0 + timedelta(seconds=sec) if sec is not None else None

    def preview(path, size=2048):
        if "corrupt" in path.name:
            raise OSError("bad file")
        img = textured("soft" not in path.name, seed=hash(path.name) % 1000)
        img.info["token"] = token(path)
        return img

    monkeypatch.setattr(rawfiles, "load_preview", preview)
    monkeypatch.setattr(rawfiles, "quick_thumb", lambda p, size=640: preview(p))
    monkeypatch.setattr(rawfiles, "load_region", lambda p, box, target=768, fallback=None: preview(p))
    monkeypatch.setattr(rawfiles, "read_metadata", lambda p: (times.get(p.name), gps, "exif"))
    return folder


@pytest.fixture
def shoot(tmp_path, monkeypatch):
    """A mixed-brand shoot: one 4-frame kingfisher burst, singles 30 s apart, JPEGs, sidecars."""
    FakeEngine.calls = []
    names = {
        "kingfisher_001.NEF": 0.0, "kingfisher_002.NEF": 0.1, "blurbird_003.NEF": 0.2, "kingfisher_004.nef": 0.3,
        "tiger_010.CR3": 30, "butterfly_020.ARW": 60, "flower_030.RAF": 90, "people_040.ORF": 120,
        "hills_050.RW2": 150, "tinybird_060.DNG": 180, "meh_070.PEF": 210, "snake_080.NEF": 240,
        "corrupt_090.CR2": 270,
    }
    make_shoot(tmp_path, names, monkeypatch)
    (tmp_path / "kingfisher_001.xmp").write_text("x")
    (tmp_path / "tiger_010.CR3.xmp").write_text("x")
    (tmp_path / "kingfisher_001.JPG").write_bytes(b"jpg")
    (tmp_path / "holiday.jpg").write_bytes(b"jpg")
    (tmp_path / "notes.txt").write_text("hi")
    return tmp_path


def make_sorter(**over):
    s = {**S, "engine": "offline", "write_xmp": False, "culling": False, **over}
    return sorter.Sorter(s, log=lambda m: None,
                         engine_factory=lambda n, s, log: FakeEngine(s, log),
                         detector_factory=FakeDetector, location_factory=FakeLocations)


def dest(plan, name):
    return next(i.decision for i in plan.items if i.raw.path.name == name)


# ------------------------------------------------------------------ basics

def test_scan_ignores_jpeg_and_attaches_sidecars(shoot):
    files = rawfiles.scan(shoot)
    assert len(files) == 13
    assert not any(f.path.suffix.lower() in (".jpg", ".txt", ".xmp") for f in files)
    k = next(f for f in files if f.path.name == "kingfisher_001.NEF")
    assert [p.name for p in k.sidecars] == ["kingfisher_001.xmp"]
    assert [p.name for p in k.paired_jpegs] == ["kingfisher_001.JPG"]
    t = next(f for f in files if f.path.name == "tiger_010.CR3")
    assert [p.name for p in t.sidecars] == ["tiger_010.CR3.xmp"]


def test_plan_routes_everything(shoot):
    plan = make_sorter(burst_keyframes=False).plan(shoot)
    assert dest(plan, "kingfisher_001.NEF").folder == KF
    assert dest(plan, "tiger_010.CR3").folder == "Mammals/Tiger (Panthera tigris)"
    assert dest(plan, "butterfly_020.ARW").folder == "Other Nature/Insects & Spiders"
    assert dest(plan, "flower_030.RAF").folder == "Other Nature/Flowers & Plants"
    assert dest(plan, "snake_080.NEF").folder == "Other Nature/Reptiles & Amphibians"
    assert dest(plan, "people_040.ORF").folder == "Not Wildlife/People"
    assert dest(plan, "hills_050.RW2").folder == "Not Wildlife/Landscapes"
    assert dest(plan, "tinybird_060.DNG").folder == "Birds/Black Kite (Milvus migrans)"
    assert dest(plan, "meh_070.PEF").folder == "_Needs_Review"
    assert dest(plan, "corrupt_090.CR2").folder == "_Needs_Review/_Unreadable"


def test_burst_consensus_rescues_blurry_frame(shoot):
    plan = make_sorter(burst_keyframes=False).plan(shoot)
    d = dest(plan, "blurbird_003.NEF")
    assert d.folder == KF and "burst" in d.reason
    plan2 = make_sorter(burst_grouping=False).plan(shoot)
    assert dest(plan2, "blurbird_003.NEF").folder == "_Needs_Review"


# ------------------------------------------------------------------ V2 keyframes

def test_keyframes_identify_two_frames_per_burst(tmp_path, monkeypatch):
    FakeEngine.calls = []
    frames = {f"hornbill_{i:03d}.NEF": i * 0.1 for i in range(40)}  # 40 frames at 10 fps
    frames["tiger_500.NEF"] = 60
    make_shoot(tmp_path, frames, monkeypatch)
    plan = make_sorter().plan(tmp_path)
    assert len(FakeEngine.calls) == 3          # 2 keyframes + 1 single, not 41
    assert plan.analysed == 3
    hb = [i for i in plan.items if i.raw.path.name.startswith("hornbill")]
    assert all(i.decision.folder == "Birds/Indian Grey Hornbill (Ocyceros birostris)" for i in hb)
    assert sum(i.keyframe for i in hb) == 2
    assert all(i.burst == hb[0].burst and i.burst_size == 40 for i in hb)


def test_keyframes_disagree_then_all_frames_checked(tmp_path, monkeypatch):
    FakeEngine.calls = []
    frames = {f"hornbill_{i:03d}.NEF": i * 0.2 for i in range(5)}
    frames.update({f"tiger_{i:03d}.NEF": 1.0 + i * 0.2 for i in range(5)})  # same burst, other subject
    make_shoot(tmp_path, frames, monkeypatch)
    plan = make_sorter().plan(tmp_path)
    assert len(FakeEngine.calls) == 10
    assert dest(plan, "tiger_003.NEF").folder == "Mammals/Tiger (Panthera tigris)"
    assert dest(plan, "hornbill_001.NEF").folder.startswith("Birds/Indian Grey Hornbill")


def test_burst_gap_splits_bursts(tmp_path, monkeypatch):
    frames = {"hornbill_001.NEF": 0, "hornbill_002.NEF": 1.5, "hornbill_003.NEF": 5}
    make_shoot(tmp_path, frames, monkeypatch)
    plan = make_sorter().plan(tmp_path)
    b = {i.raw.path.name: i.burst for i in plan.items}
    assert b["hornbill_001.NEF"] == b["hornbill_002.NEF"] and b["hornbill_003.NEF"] == 0


# ------------------------------------------------------------------ MegaDetector

def test_detector_crop_and_no_landscape_when_animal_seen(tmp_path, monkeypatch):
    FakeEngine.calls = []
    make_shoot(tmp_path, {"speck_001.NEF": 0, "kingfisher_100.NEF": 100, "jeep_200.NEF": 200}, monkeypatch)
    FAKE["jeep"] = Prediction(scene={"landscape": 0.5})
    plan = make_sorter().plan(tmp_path)
    d = dest(plan, "speck_001.NEF")
    assert d.folder == "_Needs_Review" and "animal detected" in d.reason   # not "Landscapes"
    job = next(j for j in FakeEngine.calls if "kingfisher" in j.key)
    assert job.crop is not None and job.crop.size[0] < job.image.size[0]
    assert dest(plan, "jeep_200.NEF").folder == "Not Wildlife/Other"
    no_md = make_sorter(use_megadetector=False).plan(tmp_path)
    assert dest(no_md, "speck_001.NEF").folder == "Not Wildlife/Landscapes"


def test_box_padding_stays_in_frame():
    b = Box("animal", 0.9, 0.9, 0.9, 1.0, 1.0)
    x0, y0, x1, y1 = b.padded(0.5)
    assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
    assert abs((x1 - x0) - (y1 - y0)) < 1e-9


# ------------------------------------------------------------------ V3 location

def test_checklist_and_gps_reach_the_engine(tmp_path, monkeypatch):
    FakeEngine.calls, FakeLocations.asked = [], []
    make_shoot(tmp_path, {"kingfisher_001.NEF": 0}, monkeypatch, gps=(12.3, 76.6))
    make_sorter(region_hint="Karnataka", use_gps=True).plan(tmp_path)
    job = FakeEngine.calls[0]
    assert job.checklist is not None and job.checklist.allows("Alcedo atthis", "bird")
    assert not job.checklist.allows("Ceryle rudis", "bird") and job.checklist.allows("Apis mellifera", "insect")
    assert job.region == "Karnataka, GPS 12.3000, 76.6000"
    assert FakeLocations.asked == [(12.3, 76.6)]


def test_photo_gps_ignored_by_default(tmp_path, monkeypatch):
    FakeEngine.calls, FakeLocations.asked = [], []
    make_shoot(tmp_path, {"kingfisher_001.NEF": 0}, monkeypatch, gps=(12.3, 76.6))
    make_sorter(region_hint="Thattekad").plan(tmp_path)
    assert FakeEngine.calls[0].region == "Thattekad" and FakeLocations.asked == [None]


def test_raw_identifies_jpeg_for_cloud_and_fallback(tmp_path, monkeypatch):
    FakeEngine.calls = []
    make_shoot(tmp_path, {"kingfisher_001.NEF": 0, "corrupt_002.NEF": 1}, monkeypatch)
    for n in ("kingfisher_001.JPG", "corrupt_002.JPG"):
        Image.new("RGB", (3000, 2000), (10, 200, 10)).save(tmp_path / n, quality=90)
    srt = make_sorter(burst_keyframes=False, transfer="copy", output_subfolder="Out")
    plan = srt.plan(tmp_path)
    used = {Path(j.key).name: j.image for j in FakeEngine.calls}

    def green(img):   # the plain green JPEG (the fake RAW preview is random texture)
        (r0, r1), (g0, g1), (b0, b1) = img.getextrema()
        return r1 < 60 and g0 > 150 and b1 < 60
    assert not green(used["kingfisher_001.NEF"])                      # offline AI: the RAW preview
    assert green(used["corrupt_002.NEF"])                             # RAW unreadable: the JPEG fallback
    kf = next(i.raw for i in plan.items if i.raw.path.name == "kingfisher_001.NEF")
    assert green(srt._load(kf, 1024, cloud=True)[0])                  # cloud check: the JPEG
    assert not green(make_sorter(cloud_use_jpeg=False)._load(kf, 1024, cloud=True)[0])
    srt.apply(plan)
    copied = [p.name for p in (tmp_path / "Out").rglob("*") if p.is_file() and "logs" not in str(p)]
    assert not any(n.endswith(".JPG") for n in copied)                # JPEGs never sorted

def test_manual_species_list_overrides(tmp_path, monkeypatch):
    FakeEngine.calls = []
    make_shoot(tmp_path, {"kingfisher_001.NEF": 0}, monkeypatch)
    lst = tmp_path / "list.txt"
    lst.write_text("# my list\nAlcedo atthis\nPavo cristatus\n")
    make_sorter(species_filter_file=str(lst)).plan(tmp_path)
    assert FakeEngine.calls[0].checklist.label == "list.txt" and len(FakeEngine.calls[0].checklist) == 2


# ------------------------------------------------------------------ V4 XMP

LR_XMP = """<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>
<x:xmpmeta xmlns:x="adobe:ns:meta/" x:xmptk="Adobe XMP Core">
 <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
  <rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/"
    xmlns:crs="http://ns.adobe.com/camera-raw-settings/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/"
    xmp:Rating="4" crs:Exposure2012="+0.35">
   <dc:subject><rdf:Bag><rdf:li>Kabini 2026</rdf:li></rdf:Bag></dc:subject>
  </rdf:Description>
 </rdf:RDF>
</x:xmpmeta>
<?xpacket end="w"?>"""


def test_xmp_merge_keeps_existing_data(tmp_path):
    p = tmp_path / "DSC_1.xmp"
    p.write_text(LR_XMP, encoding="utf-8")
    d = categories.Decision(KF, "sorted", "bird", "Common Kingfisher", "Alcedo atthis", 0.9)
    flat, hier = xmp.keywords_for(d, focus="keeper", best=True)
    created, prev = xmp.write_keywords(p, flat, hier)
    out = p.read_text(encoding="utf-8")
    assert not created and prev.decode("utf-8").replace("\r\n", "\n") == LR_XMP   # (Windows writes \r\n)
    for kw in ("Kabini 2026", "Common Kingfisher", "Alcedo atthis", "Wildlife|Birds|Common Kingfisher|Alcedo atthis",
               "Vaanam|Focus|Sharp", "Best of burst"):
        assert kw in out
    assert 'xmp:Rating="4"' in out and 'crs:Exposure2012="+0.35"' in out
    assert out.startswith("<?xpacket begin=") and "ns0:" not in out
    xmp.write_keywords(p, flat, hier)  # running twice does not duplicate
    assert p.read_text(encoding="utf-8").count(">Alcedo atthis<") == 1


def test_tag_only_mode_and_undo(shoot):
    before = {p.name: p.read_bytes() for p in shoot.iterdir() if p.is_file()}
    s = make_sorter(transfer="none", write_xmp=True)
    s.apply(s.plan(shoot))
    assert not (shoot / "Birds").exists()                       # nothing moved
    new = (shoot / "tinybird_060.xmp").read_text(encoding="utf-8")
    assert "Black Kite" in new and "Milvus migrans" in new
    assert "Needs Review" in (shoot / "meh_070.xmp").read_text(encoding="utf-8")
    assert not (shoot / "corrupt_090.xmp").exists()
    sorter.undo(shoot, log=lambda m: None)
    after = {p.name: p.read_bytes() for p in shoot.iterdir() if p.is_file()}
    assert after == before                                      # created sidecars gone, edited ones restored


def test_move_and_tag_together(shoot):
    (shoot / "tiger_010.CR3.xmp").write_text(LR_XMP, encoding="utf-8")   # darktable-style name
    s = make_sorter(write_xmp=True)
    s.apply(s.plan(shoot))
    tiger = (shoot / "Mammals/Tiger (Panthera tigris)/tiger_010.CR3.xmp").read_text("utf-8")
    assert "Panthera tigris" in tiger and "Kabini 2026" in tiger
    assert (shoot / "Other Nature/Flowers & Plants/flower_030.xmp").exists()
    # an unreadable sidecar is left alone (and moved with its RAW), never overwritten
    assert (shoot / KF / "kingfisher_001.xmp").read_text() == "x"
    sorter.undo(shoot, log=lambda m: None)
    assert (shoot / "tiger_010.CR3.xmp").read_text(encoding="utf-8") == LR_XMP
    assert not (shoot / "flower_030.xmp").exists()


# ------------------------------------------------------------------ V5 culling

def test_sharpness_measure():
    assert sharpness.peak_sharpness(textured(True)) > 5 * sharpness.peak_sharpness(textured(False))


def test_culling_splits_species_folder_into_sharp_and_culled(tmp_path, monkeypatch):
    frames = {f"hornbill_{i:03d}.NEF": i * 0.1 for i in range(6)}
    frames["hornbill_002soft.NEF"] = 0.25
    frames["hornbill_004soft.NEF"] = 0.45
    make_shoot(tmp_path, frames, monkeypatch)
    s = make_sorter(culling=True, write_xmp=True)
    plan = s.plan(tmp_path)
    species = "Birds/Indian Grey Hornbill (Ocyceros birostris)"
    soft = [i for i in plan.items if "soft" in i.raw.path.name]
    sharp = [i for i in plan.items if "soft" not in i.raw.path.name]
    assert all(i.focus == "reject" and i.decision.folder == f"{species}/Culled" for i in soft)
    assert all(i.focus == "keeper" and i.decision.folder == f"{species}/Sharp" for i in sharp)
    assert sum(i.best for i in plan.items) == 1
    s.apply(plan)
    culled, sharp_dir = tmp_path / species / "Culled", tmp_path / species / "Sharp"
    assert (culled / "hornbill_002soft.NEF").exists() and (sharp_dir / "hornbill_000.NEF").exists()
    assert sorted(p.name for p in (tmp_path / species).iterdir()) == ["Culled", "Sharp"]
    xmp_text = (culled / "hornbill_002soft.xmp").read_text("utf-8")
    assert "Vaanam|Focus|Culled" in xmp_text and "Wildlife|Birds|Indian Grey Hornbill|Ocyceros birostris" in xmp_text
    assert "Vaanam|Focus|Sharp" in (sharp_dir / "hornbill_000.xmp").read_text("utf-8")


def test_culling_is_off_by_default(tmp_path, monkeypatch):
    frames = {f"hornbill_{i:03d}.NEF": i * 0.1 for i in range(3)}
    frames["hornbill_009soft.NEF"] = 0.25
    make_shoot(tmp_path, frames, monkeypatch)
    assert settings.DEFAULTS["culling"] is False
    s = {**S, "engine": "offline", "write_xmp": False}            # culling left at its default
    plan = sorter.Sorter(s, log=lambda m: None, engine_factory=lambda n, s, log: FakeEngine(s, log),
                         detector_factory=FakeDetector, location_factory=FakeLocations).plan(tmp_path)
    assert all(i.focus == "" and i.decision.folder == "Birds/Indian Grey Hornbill (Ocyceros birostris)"
               for i in plan.items)


def test_old_subfolder_setting_still_works(tmp_path, monkeypatch):
    frames = {f"hornbill_{i:03d}.NEF": i * 0.1 for i in range(3)}
    frames["hornbill_009soft.NEF"] = 0.25
    make_shoot(tmp_path, frames, monkeypatch)
    plan = make_sorter(culling=True, cull_mode="subfolder").plan(tmp_path)   # value saved by 0.2-0.5
    assert next(i for i in plan.items if "soft" in i.raw.path.name).decision.folder.endswith("/Culled")


def test_culling_flag_mode_does_not_move(tmp_path, monkeypatch):
    frames = {f"hornbill_{i:03d}.NEF": i * 0.1 for i in range(4)}
    frames["hornbill_009soft.NEF"] = 0.45
    make_shoot(tmp_path, frames, monkeypatch)
    plan = make_sorter(culling=True, cull_mode="flag").plan(tmp_path)
    soft = next(i for i in plan.items if "soft" in i.raw.path.name)
    assert soft.focus == "reject" and soft.decision.folder == "Birds/Indian Grey Hornbill (Ocyceros birostris)"


# ------------------------------------------------------------------ moving / undo

def test_apply_moves_and_undo_restores(shoot):
    before = sorted(p.name for p in shoot.iterdir())
    s = make_sorter()
    s.apply(s.plan(shoot))
    k = shoot / KF
    assert (k / "kingfisher_001.NEF").exists() and (k / "kingfisher_001.xmp").exists()
    assert (shoot / "Mammals/Tiger (Panthera tigris)/tiger_010.CR3.xmp").exists()
    assert (shoot / "kingfisher_001.JPG").exists() and (shoot / "holiday.jpg").exists()
    assert list((shoot / "_Vaanam logs").glob("report *.csv"))
    assert make_sorter().plan(shoot).items == []
    assert make_sorter(include_subfolders=True).plan(shoot).items == []
    sorter.undo(shoot, log=lambda m: None)
    assert sorted(p.name for p in shoot.iterdir()) == sorted(before + ["_Vaanam logs"])


def test_undo_reads_v01_logs(tmp_path):
    (tmp_path / "Birds").mkdir()
    (tmp_path / "Birds/a.NEF").write_bytes(b"r")
    logs = tmp_path / "_Vaanam logs"
    logs.mkdir()
    (logs / "moves 2026-12-01 10-00-00.json").write_text(json.dumps(
        {"moves": [{"from": str(tmp_path / "a.NEF"), "to": str(tmp_path / "Birds/a.NEF")}]}))
    assert sorter.undo(tmp_path, log=lambda m: None) == 1 and (tmp_path / "a.NEF").exists()


def test_name_collision_keeps_both(shoot):
    target = shoot / "Not Wildlife/People"
    target.mkdir(parents=True)
    (target / "people_040.ORF").write_bytes(b"older")
    s = make_sorter()
    s.apply(s.plan(shoot))
    assert (target / "people_040.ORF").read_bytes() == b"older" and (target / "people_040_1.ORF").exists()


def test_separate_output_folder(shoot, tmp_path_factory):
    out = tmp_path_factory.mktemp("sorted")
    s = make_sorter()
    s.apply(s.plan(shoot, out))
    assert (out / "Not Wildlife/Landscapes/hills_050.RW2").exists()
    sorter.undo(out, log=lambda m: None)
    assert (shoot / "hills_050.RW2").exists()


# ------------------------------------------------------------------ pieces

def test_human_species_goes_to_people():
    p = Prediction(scene={"mammal": 0.5}, taxa=[Taxon("Homo sapiens", "human",
                   categories.category_from_taxonomy("Animalia", "Mammalia", "Homo sapiens"), 0.9)])
    assert decide(p, S).folder == "Not Wildlife/People"


def test_safe_folder_names():
    assert categories.safe_folder_name('Bird: "odd" / name?.') == "Bird odd name"
    assert categories.safe_folder_name("CON") == "_CON"


def test_cloud_reply_parsing():
    p = CloudEngine.parse('```json\n{"category":"bird","common_name":"Indian Roller",'
                          '"scientific_name":"Coracias benghalensis","confidence":0.91}\n```', "gemini")
    assert decide(p, S).folder == "Birds/Indian Roller (Coracias benghalensis)"
    p = CloudEngine.parse('{"category":"bird","confidence":0.8,"note":"too distant"}', "claude")
    assert decide(p, S).folder == "_Needs_Review"


def test_settings_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "USER_DIR", tmp_path)
    monkeypatch.setattr(settings, "USER_SETTINGS", tmp_path / "settings.json")
    s = settings.load()
    s["species_threshold"] = 0.7
    settings.save(s)
    text = (tmp_path / "settings.json").read_text()
    assert '"species_threshold": 0.7' in text and "engine" not in text
    assert settings.load()["species_threshold"] == 0.7


def test_default_output_is_a_new_folder(shoot):
    s = make_sorter(output_subfolder="Vaanam Sorted")
    s.apply(s.plan(shoot))
    out = shoot / "Vaanam Sorted"
    assert (out / KF / "kingfisher_001.NEF").exists() and (out / "Not Wildlife/People/people_040.ORF").exists()
    assert not (shoot / "Birds").exists() and (shoot / "holiday.jpg").exists()
    # a recursive re-run does not pick up the sorted files
    assert make_sorter(output_subfolder="Vaanam Sorted", include_subfolders=True).plan(shoot).items == []
    assert sorter.find_undo_folder(shoot, dict(S, output_subfolder="Vaanam Sorted")) == out
    sorter.undo(out, log=lambda m: None)
    assert (shoot / "kingfisher_001.NEF").exists()


# ------------------------------------------------------------------ copy mode (default since 0.7)

def test_copy_mode_never_touches_originals(shoot):
    lr = (shoot / "tiger_010.CR3.xmp")
    lr.write_text(LR_XMP, encoding="utf-8")
    before = {p.name: p.read_bytes() for p in shoot.iterdir() if p.is_file()}
    s = make_sorter(transfer="copy", write_xmp=True, output_subfolder="Vaanam Sorted")
    s.apply(s.plan(shoot))
    after = {p.name: p.read_bytes() for p in shoot.iterdir() if p.is_file()}
    assert after == before                                   # originals AND their sidecars byte-identical
    out = shoot / "Vaanam Sorted"
    copy_xmp = (out / "Mammals/Tiger (Panthera tigris)/tiger_010.CR3.xmp").read_text("utf-8")
    assert "Panthera tigris" in copy_xmp and "Kabini 2026" in copy_xmp   # keywords went on the copy
    assert (out / KF / "kingfisher_001.NEF").read_bytes() == b"raw"
    # a second run does not copy the same photos again
    assert make_sorter(transfer="copy", output_subfolder="Vaanam Sorted").plan(shoot).items == []
    # undo removes the copies only
    sorter.undo(out, log=lambda m: None)
    assert not (out / KF / "kingfisher_001.NEF").exists() and (shoot / "kingfisher_001.NEF").exists()
    assert {p.name: p.read_bytes() for p in shoot.iterdir() if p.is_file()} == before


def test_undo_keeps_a_copy_whose_original_is_gone(shoot):
    s = make_sorter(transfer="copy", output_subfolder="Vaanam Sorted")
    s.apply(s.plan(shoot))
    (shoot / "hills_050.RW2").unlink()                       # user deleted an original meanwhile
    sorter.undo(shoot / "Vaanam Sorted", log=lambda m: None)
    assert (shoot / "Vaanam Sorted/Not Wildlife/Landscapes/hills_050.RW2").exists()


def test_copy_stops_when_disk_is_full(shoot, monkeypatch):
    import shutil as sh
    monkeypatch.setattr(sorter.shutil, "disk_usage", lambda p: sh._ntuple_diskusage(10, 10, 1000))
    s = make_sorter(transfer="copy", output_subfolder="Vaanam Sorted")
    with pytest.raises(RuntimeError, match="Not enough free space"):
        s.apply(s.plan(shoot))
    assert not (shoot / "Vaanam Sorted" / "Birds").exists()


def test_old_settings_untick_move_means_keywords_only(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "USER_DIR", tmp_path)
    monkeypatch.setattr(settings, "USER_SETTINGS", tmp_path / "settings.json")
    (tmp_path / "settings.json").write_text('{"move_files": false}')
    assert settings.load()["transfer"] == "none"
    (tmp_path / "settings.json").write_text('{}')
    assert settings.load()["transfer"] == "copy"


# ------------------------------------------------------------------ audit fixes (0.7)

def test_strict_empty_detection_rule(tmp_path, monkeypatch):
    make_shoot(tmp_path, {"meh_001.NEF": 0, "butterfly_100.NEF": 100}, monkeypatch)
    plan = make_sorter(md_empty_to_landscapes=True).plan(tmp_path)
    assert dest(plan, "meh_001.NEF").folder == "Not Wildlife/Landscapes"          # nothing detected
    assert dest(plan, "butterfly_100.NEF").folder == "Other Nature/Insects & Spiders"  # insects exempt
    assert dest(make_sorter().plan(tmp_path), "meh_001.NEF").folder == "_Needs_Review"  # off by default


def test_mtime_fallback_when_exif_has_no_time(tmp_path, monkeypatch):
    import os
    for i, n in enumerate(["hornbill_001.NEF", "hornbill_002.NEF", "hornbill_003.NEF"]):
        (tmp_path / n).write_bytes(b"raw")
        os.utime(tmp_path / n, (1_700_000_000 + i * 0.5, 1_700_000_000 + i * 0.5))
    monkeypatch.setattr(rawfiles, "_embedded_jpeg", lambda p: None)
    import sys, types
    monkeypatch.setitem(sys.modules, "exifread", types.SimpleNamespace(process_file=lambda f, **k: {}))
    dt, gps, src = rawfiles.read_metadata(tmp_path / "hornbill_002.NEF")
    assert src == "mtime" and dt is not None and gps is None


def test_focus_check_only_inside_the_animal_box(tmp_path, monkeypatch):
    frames = {f"hornbill_{i:03d}.NEF": i * 0.1 for i in range(4)}
    frames["meh_009.NEF"] = 0.45                       # same burst, but no animal box
    make_shoot(tmp_path, frames, monkeypatch)
    seen = []
    monkeypatch.setattr(rawfiles, "load_region", lambda p, box, target=768, fallback=None: (seen.append(box), textured(True))[1])
    FAKE["meh"] = Prediction(scene={"bird": 0.9}, taxa=[Taxon("Ocyceros birostris", "indian grey hornbill", "bird", 0.9)])
    try:
        plan = make_sorter(culling=True, burst_keyframes=False).plan(tmp_path)
    finally:
        FAKE["meh"] = Prediction(scene={"landscape": 0.35, "bird": 0.3})
    assert all(b == (0.2, 0.2, 0.7, 0.7) for b in seen)        # exact MegaDetector box, never the whole frame
    meh = next(i for i in plan.items if i.raw.path.name == "meh_009.NEF")
    assert meh.sharpness is None and meh.focus == ""


def test_focus_check_skipped_without_megadetector(tmp_path, monkeypatch):
    make_shoot(tmp_path, {f"hornbill_{i:03d}.NEF": i * 0.1 for i in range(4)}, monkeypatch)
    plan = make_sorter(culling=True, use_megadetector=False).plan(tmp_path)
    assert all(i.focus == "" for i in plan.items)


def test_raw_open_falls_back_to_bytes(tmp_path, monkeypatch):
    import sys, types
    p = tmp_path / "Sémaine_ü.NEF"
    p.write_bytes(b"RAWDATA")
    calls = []

    def imread(x):
        calls.append(type(x).__name__)
        if isinstance(x, str):
            raise OSError("LibRaw cannot open this path")
        return "opened"
    monkeypatch.setitem(sys.modules, "rawpy", types.SimpleNamespace(imread=imread))
    assert rawfiles._open_raw(p) == "opened" and calls == ["str", "BytesIO"]


def test_old_needs_review_folder_still_recognised():
    it = sorter.PlanItem(rawfiles.RawFile(Path("/x/a.NEF")), categories.Decision("Birds/X", "sorted"))
    sorter.set_destination(it, "Needs Review", S)
    assert it.decision.status == "review" and it.decision.folder == "_Needs_Review"


# ------------------------------------------------------------------ 0.8: names + Smart Hybrid

from wildsort import names as namebook


@pytest.fixture
def book(monkeypatch):
    b = namebook.NameBook()
    b.add("Ocyceros birostris", "Indian Grey Hornbill")
    b.add("Ocyceros griseus", "Malabar Grey Hornbill")
    b.add("Milvus migrans", "Black Kite")
    b.add("Alcedo atthis", "Common Kingfisher")
    monkeypatch.setattr(namebook, "_book", b)
    monkeypatch.setattr(namebook, "reload", lambda s=None: b)
    return b


def test_name_book_fills_missing_names(book):
    assert book.complete("Indian Gray Hornbill", "") == ("Indian Grey Hornbill", "Ocyceros birostris")
    assert book.complete("", "ocyceros griseus") == ("Malabar Grey Hornbill", "Ocyceros griseus")
    assert book.complete("Unknown bird", "") == ("Unknown bird", "")


def test_cloud_answer_without_latin_name_gets_one(book):
    p = CloudEngine.parse('{"category":"bird","common_name":"Indian Gray Hornbill","scientific_name":"",'
                          '"confidence":0.9}', "gemini")
    s = sorter.Sorter(dict(S), log=lambda m: None)
    d = s._decide(p)
    assert d.folder == "Birds/Indian Grey Hornbill (Ocyceros birostris)"     # both names, eBird spelling


def test_typed_common_name_gets_scientific_name(book):
    it = sorter.PlanItem(rawfiles.RawFile(Path("/x/a.NEF")), categories.Decision("_Needs_Review", "review"))
    sorter.set_destination(it, "Birds/Malabar Grey Hornbill", S)
    assert it.decision.folder == "Birds/Malabar Grey Hornbill (Ocyceros griseus)"
    sorter.set_destination(it, "Birds/Ocyceros griseus", dict(S, species_folder_format="sci_common"))
    assert it.decision.folder == "Birds/Ocyceros griseus (Malabar Grey Hornbill)"


def test_folder_formats():
    t = Taxon("Ocyceros birostris", "indian grey hornbill", "bird", 0.9)
    assert categories.species_folder(t) == "Indian Grey Hornbill (Ocyceros birostris)"
    assert categories.species_folder(t, "common_dash_sci") == "Indian Grey Hornbill - Ocyceros birostris"
    assert categories.species_folder(t, "sci") == "Ocyceros birostris"
    assert categories.split_species_folder("Ocyceros birostris (Indian Grey Hornbill)") == \
        ("Indian Grey Hornbill", "Ocyceros birostris")
    assert categories.split_species_folder("Indian Grey Hornbill - Ocyceros birostris") == \
        ("Indian Grey Hornbill", "Ocyceros birostris")


class FakeCloud(Engine):
    name = "gemini"
    jobs: list = []
    fail = False

    def predict(self, jobs):
        if FakeCloud.fail:
            raise RuntimeError("401 key rejected")
        out = {}
        for j in jobs:
            FakeCloud.jobs.append(j)
            if "speck" in j.key:   # the cloud can tell the distant raptor
                out[j.key] = CloudEngine.parse('{"category":"bird","common_name":"Black Kite","scientific_name":'
                                               '"Milvus migrans","confidence":0.88}', "gemini")
            else:
                out[j.key] = CloudEngine.parse('{"category":"landscape","confidence":0.3}', "gemini")
        return out


def hybrid_sorter(**over):
    s = {**S, "engine": "hybrid", "write_xmp": False, "culling": False, "gemini_api_key": "test-key", **over}
    return sorter.Sorter(s, log=lambda m: None,
                         engine_factory=lambda n, s, log: FakeCloud(s, log) if n == "gemini" else FakeEngine(s, log),
                         detector_factory=FakeDetector, location_factory=FakeLocations)


def test_smart_hybrid_only_sends_unsure_photos(tmp_path, monkeypatch, book):
    FakeCloud.jobs, FakeCloud.fail = [], False
    make_shoot(tmp_path, {"kingfisher_001.NEF": 0, "tiger_100.NEF": 100, "speck_200.NEF": 200,
                          "meh_300.NEF": 300, "flower_400.NEF": 400}, monkeypatch)
    plan = hybrid_sorter().plan(tmp_path)
    sent = sorted(Path(j.key).name for j in FakeCloud.jobs)
    assert sent == ["meh_300.NEF", "speck_200.NEF"]                       # only the 2 unsure of 5
    sp = next(j for j in FakeCloud.jobs if "speck" in j.key)
    assert sp.crop is not None                                            # MegaDetector crop sent
    assert sp.hints and "Black Kite (Milvus migrans)" in sp.hints[0]      # local top guess as hint
    assert dest(plan, "speck_200.NEF").folder == "Birds/Black Kite (Milvus migrans)"
    assert "agrees with a local guess" in dest(plan, "speck_200.NEF").reason
    assert dest(plan, "meh_300.NEF").folder == "_Needs_Review" and "cloud also unsure" in dest(plan, "meh_300.NEF").reason
    assert (plan.cloud_calls, plan.cloud_resolved) == (2, 1)


def test_smart_hybrid_budget_and_cloud_failure(tmp_path, monkeypatch, book):
    FakeCloud.jobs, FakeCloud.fail = [], False
    make_shoot(tmp_path, {"speck_200.NEF": 200, "meh_300.NEF": 300}, monkeypatch)
    plan = hybrid_sorter(hybrid_max_cloud=1).plan(tmp_path)
    assert [Path(j.key).name for j in FakeCloud.jobs] == ["speck_200.NEF"]   # animal-box photo goes first
    assert plan.cloud_calls == 1
    FakeCloud.fail = True
    plan = hybrid_sorter().plan(tmp_path)                                    # cloud down: run still completes
    assert dest(plan, "speck_200.NEF").folder == "_Needs_Review" and plan.cloud_calls == 0
    FakeCloud.fail = False


# ------------------------------------------------------------------ 0.9 code review regressions

def test_strict_rule_never_overrides_a_confident_bird(tmp_path, monkeypatch):
    make_shoot(tmp_path, {"kingfisher_001.NEF": 0}, monkeypatch)
    monkeypatch.setitem(BOXES, "kingfisher", [])                   # MegaDetector missed the small bird
    plan = make_sorter(md_empty_to_landscapes=True).plan(tmp_path)
    assert dest(plan, "kingfisher_001.NEF").folder == KF


def test_raw_deleted_between_preview_and_apply(shoot):
    s = make_sorter(transfer="copy", output_subfolder="Vaanam Sorted", write_xmp=True)
    plan = s.plan(shoot)
    (shoot / "kingfisher_001.NEF").unlink()                        # gone; its .xmp is still there
    s.apply(plan)
    assert not (shoot / "Vaanam Sorted" / KF / "kingfisher_001.xmp").exists()
    assert (shoot / "Vaanam Sorted" / KF / "kingfisher_002.NEF").exists()


def test_one_unreadable_frame_does_not_spoil_keyframe_choice(tmp_path, monkeypatch):
    frames = {f"hornbill_{i:03d}.NEF": i * 0.1 for i in range(6)}
    make_shoot(tmp_path, frames, monkeypatch)
    real = rawfiles.quick_thumb

    def thumb(p, size=640):
        if p.name == "hornbill_000.NEF":
            raise OSError("bad frame")
        return real(p, size)
    monkeypatch.setattr(rawfiles, "quick_thumb", thumb)
    s = make_sorter()
    picked = s._pick_keyframes([rawfiles.RawFile(tmp_path / n) for n in sorted(frames)], 2)
    assert "hornbill_000.NEF" not in [f.path.name for f in picked] and len(picked) == 2


def test_two_runs_in_one_second_keep_separate_undo_logs(shoot, monkeypatch):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 7, 9, 0, 0, 123456)
    monkeypatch.setattr(sorter, "datetime", Frozen)
    s = make_sorter(transfer="copy", output_subfolder="Out")
    s.apply(s.plan(shoot))
    s2 = make_sorter(transfer="copy", output_subfolder="Out", resort_copied=True)
    s2.apply(s2.plan(shoot))
    assert len(list((shoot / "Out" / "_Vaanam logs").glob("moves *.json"))) == 2


def test_dates_read_even_with_bursts_and_gps_off(tmp_path, monkeypatch):
    make_shoot(tmp_path, {"kingfisher_001.NEF": 0}, monkeypatch)
    plan = make_sorter(burst_grouping=False, use_gps=False).plan(tmp_path)
    assert plan.items[0].raw.taken is not None


def test_cloud_odd_reply_goes_to_review_not_crash():
    from wildsort.engines.base import Job
    eng = CloudEngine.__new__(CloudEngine)
    eng.name, eng.settings = "gemini", {"cloud_workers": 1}

    def boom(*a, **k):
        raise ValueError("Expecting value: line 1 column 1")
    eng._ask = boom
    out = eng.predict([Job("a.NEF", textured(True))])
    assert decide(out["a.NEF"], S).folder == "_Needs_Review" and "unusable" in out["a.NEF"].note


def test_edited_species_list_takes_effect(tmp_path):
    import os, time
    from wildsort import location
    p = tmp_path / "list.txt"
    p.write_text("Alcedo atthis\n")
    k1 = location.manual_checklist(str(p)).key
    p.write_text("Alcedo atthis\nPavo cristatus\n")
    os.utime(p, (time.time() + 5, time.time() + 5))
    assert location.manual_checklist(str(p)).key != k1


# ------------------------------------------------------------------ 0.10: automatic cloud fallback

def fallback_sorter(offline_ok=True, **over):
    def factory(n, s, log):
        if n == "gemini":
            return FakeCloud(s, log)
        if not offline_ok:
            raise RuntimeError("Offline engine not installed")
        return FakeEngine(s, log)
    s = {**S, "engine": "offline", "write_xmp": False, "culling": False, **over}
    return sorter.Sorter(s, log=lambda m: None, engine_factory=factory,
                         detector_factory=FakeDetector, location_factory=FakeLocations)


def test_offline_asks_cloud_about_unsure_photos_when_key_set(tmp_path, monkeypatch, book):
    FakeCloud.jobs, FakeCloud.fail = [], False
    make_shoot(tmp_path, {"kingfisher_001.NEF": 0, "speck_200.NEF": 200}, monkeypatch)
    plan = fallback_sorter(gemini_api_key="k").plan(tmp_path)
    assert [Path(j.key).name for j in FakeCloud.jobs] == ["speck_200.NEF"]
    assert dest(plan, "speck_200.NEF").folder == "Birds/Black Kite (Milvus migrans)"


def test_no_key_means_no_cloud(tmp_path, monkeypatch, book):
    FakeCloud.jobs = []
    make_shoot(tmp_path, {"speck_200.NEF": 200}, monkeypatch)
    plan = fallback_sorter().plan(tmp_path)                       # no AI key: option ignored
    assert FakeCloud.jobs == [] and dest(plan, "speck_200.NEF").folder == "_Needs_Review"
    FakeCloud.jobs = []
    fallback_sorter(gemini_api_key="k", cloud_fallback=False).plan(tmp_path)   # switched off
    assert FakeCloud.jobs == []


def test_offline_not_installed_uses_cloud_for_everything(tmp_path, monkeypatch, book):
    FakeCloud.jobs, FakeCloud.fail = [], False
    make_shoot(tmp_path, {"kingfisher_001.NEF": 0, "speck_200.NEF": 200}, monkeypatch)
    plan = fallback_sorter(offline_ok=False, gemini_api_key="k").plan(tmp_path)
    assert len(FakeCloud.jobs) == 2 and dest(plan, "speck_200.NEF").folder.startswith("Birds/Black Kite")
    with pytest.raises(RuntimeError, match="Install it"):
        fallback_sorter(offline_ok=False).plan(tmp_path)          # and no key: a clear message


def test_offline_failure_on_one_photo_goes_to_review_then_cloud(tmp_path, monkeypatch, book):
    class Flaky(FakeEngine):
        def predict(self, jobs):
            out = super().predict(jobs)
            for j in jobs:
                if "speck" in j.key:
                    out[j.key] = Prediction(engine="offline", note="offline AI failed on this photo (RuntimeError)")
            return out
    FakeCloud.jobs = []
    make_shoot(tmp_path, {"speck_200.NEF": 200}, monkeypatch)
    s = {**S, "engine": "offline", "write_xmp": False, "gemini_api_key": "k"}
    srt = sorter.Sorter(s, log=lambda m: None,
                        engine_factory=lambda n, s, log: FakeCloud(s, log) if n == "gemini" else Flaky(s, log),
                        detector_factory=FakeDetector, location_factory=FakeLocations)
    plan = srt.plan(tmp_path)
    assert len(FakeCloud.jobs) == 1 and dest(plan, "speck_200.NEF").folder.startswith("Birds/Black Kite")
    # without a key it is review (not "_Unreadable": the file itself is fine)
    srt2 = sorter.Sorter({**s, "gemini_api_key": ""}, log=lambda m: None,
                         engine_factory=lambda n, s, log: Flaky(s, log), detector_factory=FakeDetector,
                         location_factory=FakeLocations)
    assert dest(srt2.plan(tmp_path), "speck_200.NEF").folder == "_Needs_Review"


def test_runs_from_the_wildsort_era_still_undo_and_are_skipped(shoot):
    """0.12 and earlier wrote '_WildSort logs' inside 'WildSort Sorted': still found after the rename to Vaanam."""
    s = make_sorter(transfer="copy", output_subfolder="WildSort Sorted")
    plan = s.plan(shoot)
    s.apply(plan)
    old = shoot / "WildSort Sorted"
    (old / "_Vaanam logs").rename(old / "_WildSort logs")
    assert sorter.latest_manifest(old) is not None
    assert sorter.find_undo_folder(shoot, dict(S, output_subfolder="Vaanam Sorted")) == old
    again = make_sorter(include_subfolders=True, output_subfolder="Vaanam Sorted").plan(shoot)
    assert not any("WildSort Sorted" in str(i.raw.path) for i in again.items)


# ------------------------------------------------------------------ 0.14: live results, corrections, re-identify

def test_results_arrive_while_identifying(shoot):
    seen = []
    s = sorter.Sorter({**S, "engine": "offline", "write_xmp": False, "culling": False, "batch_size": 2},
                      log=lambda m: None, engine_factory=lambda n, s, log: FakeEngine(s, log),
                      detector_factory=FakeDetector, location_factory=FakeLocations,
                      on_update=lambda items: seen.append([i.raw.path.name for i in items]))
    s.plan(shoot)
    assert len(seen) >= 3                                         # several updates, not one at the end
    flat = {n for batch in seen for n in batch}
    assert "kingfisher_002.NEF" in flat and "tiger_010.CR3" in flat   # burst members filled in from keyframes


def test_correction_after_copy_moves_the_copy(shoot):
    s = make_sorter(transfer="copy", output_subfolder="Out", write_xmp=True, burst_keyframes=False)
    plan = s.plan(shoot)
    s.apply(plan)
    it = next(i for i in plan.items if i.raw.path.name == "meh_070.PEF")
    old = it.placed
    assert old.exists() and "_Needs_Review" in str(old)
    sorter.set_destination(it, "Birds/Malabar Grey Hornbill (Ocyceros griseus)", s.s)
    s.relocate(plan, [it])
    assert not old.exists() and it.placed.exists()
    assert "Malabar Grey Hornbill (Ocyceros griseus)" in str(it.placed.parent)
    assert (shoot / "meh_070.PEF").exists()                      # the original is untouched
    assert "Ocyceros griseus" in Path(it.placed_sidecars[0]).read_text()
    sorter.undo(shoot / "Out")                                   # undo the correction: back in review
    assert old.exists()


def test_reidentify_never_fails_for_want_of_a_list(shoot):
    class NoList(FakeLocations):
        def for_photo(self, gps):
            return None
    s = sorter.Sorter({**S, "engine": "offline", "write_xmp": False, "culling": False}, log=lambda m: None,
                      engine_factory=lambda n, s, log: FakeEngine(s, log), detector_factory=FakeDetector,
                      location_factory=NoList)
    plan = s.plan(shoot)
    it = next(i for i in plan.items if i.raw.path.name == "kingfisher_001.NEF")
    FakeEngine.calls = []
    s.reidentify([it], scope="state")              # old scopes still work: your countries' lists
    assert "re-identified (no species list)" in it.decision.reason
    s.reidentify([it], scope="anywhere")
    assert FakeEngine.calls[-1].checklist is None and it.ai is it.decision


def test_wider_place_lookup():
    from wildsort.location import LocationService
    svc = LocationService({"region_hint": "Thattekad"}, log=lambda m: None)
    calls = []

    def get(path, params):
        calls.append(path)
        if path == "places/autocomplete":
            return {"results": [{"id": 5, "display_name": "Thattekad Forest division, KL, IN"}]}
        if path == "places/5":
            return {"results": [{"id": 5, "admin_level": None, "ancestor_place_ids": [6744, 7044, 5]}]}
        if path == "places/6744,7044":
            return {"results": [{"id": 6744, "admin_level": 0, "display_name": "India"},
                                {"id": 7044, "admin_level": 10, "display_name": "Kerala, IN"}]}
        return {"results": [], "total_results": 0}
    svc._get = get
    got = {}
    svc._resolve = lambda key, dl: got.setdefault("key", key)
    svc.for_wider("state")
    assert got["key"] == "wider_state_7044"
    got.clear()
    svc.for_wider("country")
    assert got["key"] == "wider_country_6744"
