# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""All RAW formats: scanning every extension, and the embedded-JPEG fallback used when LibRaw cannot open a
file (e.g. Nikon HE* NEF) - tested here with fake RAW files, since rawpy is not needed for this path."""
import io
from datetime import datetime
from pathlib import Path

import pytest
from PIL import Image

from wildsort import rawfiles


def jpeg(w, h, color, exif=None):
    buf = io.BytesIO()
    img = Image.new("RGB", (w, h), color)
    img.save(buf, "JPEG", quality=80, **({"exif": exif} if exif else {}))
    return buf.getvalue()


def fake_raw(path: Path, big=(1600, 1067), exif=None):
    """Header bytes + a 160x120 thumbnail + the big preview + 'sensor data' - like a real RAW."""
    path.write_bytes(b"II*\x00" + b"\x00" * 500 + jpeg(160, 120, "red") + b"\x13" * 3000
                     + jpeg(*big, "green", exif) + b"\x7f" * 20000)
    return path


@pytest.fixture(autouse=True)
def no_rawpy(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "rawpy", None)   # force the fallback path even where rawpy is installed


def test_every_listed_extension_is_found(tmp_path):
    for ext in sorted(rawfiles.RAW_EXTENSIONS):
        (tmp_path / f"img{ext.upper()}").write_bytes(b"x")
    (tmp_path / "a.jpg").write_bytes(b"x")
    (tmp_path / "clip.braw").write_bytes(b"x")          # video RAW: not a still photo
    found = {f.path.suffix.lower() for f in rawfiles.scan(tmp_path)}
    assert found == rawfiles.RAW_EXTENSIONS
    for must in (".nef", ".nrw", ".cr2", ".cr3", ".crw", ".arw", ".srf", ".sr2", ".raf", ".orf", ".rw2", ".pef",
                 ".dng", ".srw", ".x3f", ".3fr", ".fff", ".iiq", ".rwl", ".erf", ".mef", ".mos", ".kdc", ".dcr",
                 ".mrw", ".gpr"):
        assert must in rawfiles.RAW_EXTENSIONS


def test_user_can_add_an_extension(tmp_path):
    (tmp_path / "a.NEWRAW").write_bytes(b"x")
    assert rawfiles.scan(tmp_path) == []
    rawfiles.set_extra_extensions(["newraw"])
    try:
        assert [f.path.name for f in rawfiles.scan(tmp_path)] == ["a.NEWRAW"]
    finally:
        rawfiles.set_extra_extensions([])


def test_largest_embedded_preview_is_used(tmp_path):
    raw = fake_raw(tmp_path / "DSC_0001.NEF")         # e.g. a Z8 HE* file LibRaw cannot open
    img = rawfiles.load_preview(raw, 1024)
    assert max(img.size) == 1024 and img.getpixel((10, 10))[1] > 100      # green big preview, not red thumb
    assert max(rawfiles.quick_thumb(raw, 320).size) == 320
    crop = rawfiles.load_region(raw, (0.25, 0.25, 0.75, 0.75), target=400)
    assert max(crop.size) <= 400 and min(crop.size) > 100


def test_exif_summary_from_embedded_preview(tmp_path):
    ex = Image.Exif()
    ex[271], ex[272] = "NIKON CORPORATION", "NIKON Z 8"
    sub = ex.get_ifd(0x8769)
    sub[33434], sub[33437], sub[34855], sub[37386] = 1 / 2000, 5.6, 1600, 600.0
    sub[42036] = "NIKKOR Z 180-600mm f/5.6-6.3 VR"
    sub[36867] = "2026:11:01 07:30:00"
    raw = fake_raw(tmp_path / "DSC_0002.NEF", exif=ex.tobytes())
    info = rawfiles.read_exif_summary(raw)
    assert info["Shutter"] == "1/2000 s" and info["Aperture"] == "f/5.6" and info["ISO"] == "1600"
    assert info["Focal length"] == "600 mm" and "180-600" in info["Lens"] and "Z 8" in info["Camera"]
    assert info["Taken"].startswith("01 Nov 2026") and info["File"].startswith("NEF")


def test_file_without_any_preview_is_reported_not_crashing(tmp_path):
    p = tmp_path / "broken.CR3"
    p.write_bytes(b"\x00" * 5000)
    with pytest.raises(Exception):
        rawfiles.load_preview(p, 512)
    assert rawfiles.read_metadata(p)[1] is None       # metadata read never raises


def test_viewer_preview_reports_full_size(tmp_path):
    raw = fake_raw(tmp_path / "a.ARW", big=(2400, 1600))
    img, full = rawfiles.preview_for_view(raw, 800)
    assert max(img.size) == 800 and full == (2400, 1600)
    img, full = rawfiles.preview_for_view(raw, 100000)
    assert img.size == (2400, 1600)                    # 100% view = every pixel of the embedded preview


def test_metadata_read_once_then_cached(tmp_path, monkeypatch):
    ex = Image.Exif()
    ex.get_ifd(0x8769)[36867] = "2026:11:01 07:30:00"
    raw = fake_raw(tmp_path / "IMG_1.CR3", exif=ex.tobytes())
    opened = []
    real = rawfiles._embedded_jpeg
    monkeypatch.setattr(rawfiles, "_embedded_jpeg", lambda p: (opened.append(p), real(p))[1])
    for _ in range(3):
        dt, gps, src = rawfiles.read_metadata(raw)
    assert dt == datetime(2026, 11, 1, 7, 30) and src == "preview-exif" and len(opened) == 1
    plain = fake_raw(tmp_path / "IMG_2.CR3")                 # no EXIF anywhere: file time, still opened once
    for _ in range(3):
        assert rawfiles.read_metadata(plain)[2] == "mtime"
    assert len(opened) == 2


def test_preview_cache_decodes_each_raw_once(tmp_path, monkeypatch):
    raw = fake_raw(tmp_path / "DSC_1.NEF", big=(3000, 2000))
    opened = []
    real = rawfiles._embedded_jpeg
    monkeypatch.setattr(rawfiles, "_embedded_jpeg", lambda p: (opened.append(p), real(p))[1])
    a = rawfiles.quick_thumb(raw, 320)               # keyframe check: decodes + fills the cache
    b = rawfiles.load_preview(raw, 2048)             # species AI
    c, full = rawfiles.preview_for_view(raw, 2048)   # viewer
    assert len(opened) == 1 and full == (3000, 2000)
    assert max(a.size) == 320 and max(b.size) == 2048 and max(c.size) == 2048
    import os, time
    os.utime(raw, (time.time() + 10, time.time() + 10))   # file changed: the cache must not be reused
    rawfiles.load_preview(raw, 512)
    assert len(opened) == 2


def tiff_raw(path: Path, endian="<", big=(2400, 1600), sensor=3_000_000):
    """A TIFF-structured RAW (like NEF): IFD0 -> small thumbnail, SubIFD -> full-size preview, then sensor data."""
    import struct
    small, large = jpeg(160, 120, "red"), jpeg(*big, "green")
    bo = b"II" if endian == "<" else b"MM"
    ifd0, sub = 8, 8 + 2 + 3 * 12 + 4
    data_at = sub + 2 + 2 * 12 + 4
    small_at, large_at = data_at, data_at + len(small)

    def entry(tag, typ, count, value):
        return struct.pack(endian + "HHI", tag, typ, count) + struct.pack(endian + "I", value)
    out = bo + struct.pack(endian + "H", 42) + struct.pack(endian + "I", ifd0)
    out += struct.pack(endian + "H", 3) + entry(0x14A, 4, 1, sub) + entry(0x201, 4, 1, small_at) \
        + entry(0x202, 4, 1, len(small)) + struct.pack(endian + "I", 0)
    out += struct.pack(endian + "H", 2) + entry(0x201, 4, 1, large_at) + entry(0x202, 4, 1, len(large)) \
        + struct.pack(endian + "I", 0)
    assert len(out) == data_at
    path.write_bytes(out + small + large + b"\x55" * sensor)
    return path, large


@pytest.mark.parametrize("endian", ["<", ">"])
def test_tiff_raw_reads_only_the_preview(tmp_path, endian, monkeypatch):
    path, large = tiff_raw(tmp_path / "DSC_0001.NEF", endian)
    assert rawfiles._tiff_jpeg(path) == large
    monkeypatch.setattr(rawfiles, "scan_embedded_jpeg", lambda p: pytest.fail("whole-file scan not needed"))
    img = rawfiles.load_preview(path, 1024)
    assert max(img.size) == 1024


def test_not_a_tiff_falls_back_to_the_scan(tmp_path):
    raw = fake_raw(tmp_path / "IMG_1.CR3")
    rawfiles._tiff_jpeg(raw)                               # CR3 is not TIFF: must not raise
    assert max(rawfiles.load_preview(raw, 800).size) == 800


def test_looping_tiff_directories_do_not_hang(tmp_path):
    import struct
    p = tmp_path / "loop.NEF"
    body = b"II" + struct.pack("<H", 42) + struct.pack("<I", 8) + struct.pack("<H", 1) \
        + struct.pack("<HHII", 0x14A, 4, 1, 8) + struct.pack("<I", 8)
    p.write_bytes(body + b"\x00" * 100)
    assert rawfiles._tiff_jpeg(p) is None
