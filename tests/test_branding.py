# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Logo and app icon (0.12)."""
import pytest
from PIL import Image

from wildsort import branding


@pytest.fixture(autouse=True)
def brand_dir(tmp_path, monkeypatch):
    d = tmp_path / "branding"
    monkeypatch.setattr(branding, "BRAND_DIR", d)
    monkeypatch.setattr(branding, "LOGO_PNG", d / "logo.png")
    monkeypatch.setattr(branding, "LOGO_ICO", d / "logo.ico")
    monkeypatch.setattr(branding, "CUSTOM_SRC", d / "custom_source.png")
    return d


def _mark_pixels(img, colour):
    import numpy as np
    a = np.asarray(img).astype(int)
    diff = np.abs(a[..., :3] - np.array(branding._rgb(colour))).sum(axis=2)
    return int(((a[..., 3] > 200) & (diff < 40)).sum())


@pytest.mark.parametrize("style", [k for k in branding.STYLES if k != "custom"])
@pytest.mark.parametrize("shape", list(branding.SHAPES))
def test_every_design_draws(style, shape):
    img = branding.render({"logo_style": style, "logo_shape": shape, "logo_palette": "kingfisher"}, 64)
    assert img.size == (64, 64) and img.mode == "RGBA"
    assert _mark_pixels(img, "#f28c28") > 60                     # the mark is visible
    corner = img.getpixel((0, 0))[3]
    assert corner == 0                                           # outside the shape stays transparent


def test_custom_colours_and_bad_values():
    s = {"logo_palette": "custom", "logo_bg": "#102030", "logo_fg": "#ffcc00"}
    assert branding.colours(s) == ("#102030", "#ffcc00")
    assert branding.colours({"logo_palette": "custom", "logo_bg": "blue", "logo_fg": ""}) == ("#0b2a52", "#7cc8ff")
    assert branding.config({"logo_style": "dragon"})["logo_style"] == "vaanam"
    img = branding.render({**s, "logo_style": "owl"}, 48)
    assert _mark_pixels(img, "#ffcc00") > 40


def test_accent_only_when_asked_and_readable():
    assert branding.accent({"logo_palette": "forest", "accent_from_logo": False}) is None
    assert branding.accent({}) == "#7cc8ff"                     # Vaanam sky blue by default
    assert branding.accent({"logo_palette": "forest", "accent_from_logo": True}) == "#8fd694"
    dark = {"logo_palette": "custom", "logo_fg": "#101010", "accent_from_logo": True}
    assert branding.accent(dark) is None                         # too dark for the dark theme


def test_monogram_initials():
    img = branding.render({"logo_style": "monogram", "logo_text": "RC"}, 96)
    assert _mark_pixels(img, "#7cc8ff") > 100


@pytest.mark.parametrize("fit", ["fit", "fill"])
def test_own_picture(tmp_path, fit):
    pic = tmp_path / "me.jpg"
    Image.new("RGB", (300, 200), (200, 30, 30)).save(pic)
    branding.set_custom_picture(pic)
    img = branding.render({"logo_style": "custom", "logo_custom_fit": fit}, 64)
    assert _mark_pixels(img, "#c81e1e") > (2000 if fit == "fill" else 300)
    pic.unlink()                                                 # original gone: the copy is used
    assert _mark_pixels(branding.render({"logo_style": "custom"}, 64), "#c81e1e") > 300


def test_missing_picture_falls_back():
    img = branding.render({"logo_style": "custom"}, 64)
    assert _mark_pixels(img, "#7cc8ff") > 60


def test_build_writes_icon_once(brand_dir):
    s = {"logo_style": "pugmark", "logo_palette": "hornbill"}
    branding.build(s)
    ico = Image.open(branding.LOGO_ICO)
    assert {(16, 16), (32, 32), (48, 48), (256, 256)} <= set(ico.info["sizes"])
    assert (brand_dir / "logo_16.png").exists() and branding.LOGO_PNG.exists()
    t = branding.LOGO_ICO.stat().st_mtime_ns
    branding.build(s)                                            # unchanged settings: nothing rewritten
    assert branding.LOGO_ICO.stat().st_mtime_ns == t
    branding.build({**s, "logo_shape": "circle"})                # changed: rebuilt
    assert (brand_dir / "logo.stamp").read_text() == branding._fingerprint({**s, "logo_shape": "circle"})


def test_shortcuts_are_windows_only():
    import sys
    if not sys.platform.startswith("win"):
        assert branding.update_windows_shortcuts() is False


def test_every_source_file_carries_the_gpl_header():
    """Like Imai: GNU GPL v3 or later, said at the top of every source file (and no left-over old licence)."""
    import subprocess
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    files = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, text=True).stdout.split("\0")
    src = [f for f in files if f.endswith((".py", ".go", ".bat", ".sh", ".ps1")) and "qtstub" not in f]
    if not src:
        return                                   # not a git checkout (a release folder)
    missing = [f for f in src if "SPDX-License-Identifier: GPL-3.0-or-later" not in
               (root / f).read_text(encoding="utf-8", errors="replace")[:600]]
    assert not missing, missing
    assert "GNU GENERAL PUBLIC LICENSE" in (root / "LICENSE").read_text(encoding="utf-8")[:200]
    for f in files:
        if f and f not in ("CHANGELOG.md", "tests/test_branding.py") and (root / f).suffix in (".py", ".go", ".md", ".yml", ".bat", ".ps1", ".sh"):
            assert "PolyForm" not in (root / f).read_text(encoding="utf-8", errors="replace"), f
