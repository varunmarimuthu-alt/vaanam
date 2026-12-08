# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Logo and app icon: built-in designs or your own picture, in your colours.

Everything is drawn with Pillow (no Qt needed), so the same logo is used for
  * the window / taskbar icon and the logo in the top bar,
  * the Desktop and Start-menu shortcuts and the Settings > Apps entry (a Windows .ico file).
Files are written to user_data/branding/ (kept by updates; removed by uninstall).
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .settings import USER_DIR

BRAND_DIR = USER_DIR / "branding"
LOGO_PNG = BRAND_DIR / "logo.png"
LOGO_ICO = BRAND_DIR / "logo.ico"
CUSTOM_SRC = BRAND_DIR / "custom_source.png"
ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)

STYLES = {            # key -> label shown in the logo picker
    "vaanam": "Vaanam sky",
    "vanam": "Forest",
    "feather": "Feather",
    "bird": "Bird in flight",
    "owl": "Owl",
    "pugmark": "Pugmark",
    "aperture": "Lens aperture",
    "leaf": "Leaf",
    "lens_bird": "Bird in the lens",
    "monogram": "Initials",
    "custom": "My own picture",
}
PALETTES = {          # key -> (label, background, mark)
    "vaanam": ("Vaanam sky (default)", "#0b2a52", "#7cc8ff"),
    "vaanam_dawn": ("Dawn sky", "#0b2a52", "#ffc861"),
    "vaanam_light": ("Day sky", "#dff1ff", "#1565b8"),
    "vanam": ("Forest gold", "#10301f", "#e9b949"),
    "vanam_leaf": ("Forest leaf", "#10301f", "#8fd694"),
    "slate": ("Slate", "#222222", "#5b9bd5"),
    "forest": ("Forest", "#1d3a2a", "#8fd694"),
    "kingfisher": ("Kingfisher", "#0d3b5e", "#f28c28"),
    "sunset": ("Savanna sunset", "#2a1a10", "#f2a541"),
    "hornbill": ("Hornbill", "#141414", "#f4c430"),
    "flamingo": ("Flamingo", "#2b1420", "#ff8fab"),
    "mono": ("Monochrome", "#111111", "#eeeeee"),
    "light": ("Light", "#f2f2f2", "#2f6db5"),
    "custom": ("My colours", None, None),
}
SHAPES = {"rounded": "Rounded square", "circle": "Circle", "squircle": "Soft square", "none": "No background"}

DEFAULTS = {
    "logo_style": "vaanam", "logo_palette": "vaanam", "logo_bg": "#0b2a52", "logo_fg": "#7cc8ff",
    "logo_shape": "rounded", "logo_text": "V", "logo_custom_fit": "fit",
    "brand_title": "Vaanam", "accent_from_logo": True,
}


def config(s: dict) -> dict:
    c = {k: s.get(k, v) for k, v in DEFAULTS.items()}
    if c["logo_style"] not in STYLES:
        c["logo_style"] = "vaanam"
    if c["logo_shape"] not in SHAPES:
        c["logo_shape"] = "rounded"
    return c


def colours(c: dict) -> tuple[str, str]:
    pal = PALETTES.get(c.get("logo_palette"), PALETTES["vaanam"])
    if pal[1] is None:   # "My colours"
        return _hex(c.get("logo_bg"), "#0b2a52"), _hex(c.get("logo_fg"), "#7cc8ff")
    return pal[1], pal[2]


def _hex(v, default):
    v = str(v or "").strip()
    if len(v) == 7 and v.startswith("#"):
        try:
            int(v[1:], 16)
            return v.lower()
        except ValueError:
            pass
    return default


def _rgb(h: str) -> tuple[int, int, int]:
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def accent(s: dict) -> str | None:
    """The logo's mark colour when the user wants it as the app's accent colour, else None."""
    c = config(s)
    if not c["accent_from_logo"]:
        return None
    fg = colours(c)[1]
    r, g, b = _rgb(fg)
    if 0.2126 * r + 0.7152 * g + 0.0722 * b < 70:     # too dark to see on the dark theme
        return None
    return fg


# ------------------------------------------------------------------ drawing

def _bezier(p0, p1, p2, p3, n=40):
    out = []
    for i in range(n + 1):
        t = i / n
        u = 1 - t
        out.append((u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
                    u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1]))
    return out


class _Pen:
    """Draws in unit coordinates (0..1) inside a square of side S starting at offset o."""

    def __init__(self, d: ImageDraw.ImageDraw, o: float, S: float, fg, bg):
        self.d, self.o, self.S, self.fg, self.bg = d, o, S, fg, bg

    def P(self, pts):
        return [(self.o + x * self.S, self.o + y * self.S) for x, y in pts]

    def poly(self, pts, fill=None):
        self.d.polygon(self.P(pts), fill=fill or self.fg)

    def ell(self, cx, cy, rx, ry, fill=None, angle=0.0):
        if not angle:
            (x0, y0), (x1, y1) = self.P([(cx - rx, cy - ry), (cx + rx, cy + ry)])
            self.d.ellipse([x0, y0, x1, y1], fill=fill or self.fg)
            return
        a = math.radians(angle)
        pts = [(cx + rx * math.cos(t) * math.cos(a) - ry * math.sin(t) * math.sin(a),
                cy + rx * math.cos(t) * math.sin(a) + ry * math.sin(t) * math.cos(a))
               for t in (2 * math.pi * i / 90 for i in range(90))]
        self.poly(pts, fill)

    def line(self, pts, w, fill=None):
        self.d.line(self.P(pts), fill=fill or self.fg, width=max(1, int(w * self.S)), joint="curve")
        r = w / 2
        for x, y in (pts[0], pts[-1]):   # round caps
            self.ell(x, y, r, r, fill)


def _feather(p: _Pen):
    # slender, curved vane: wide on the outer side, narrow on the inner, with two splits in the edge
    outer = _bezier((0.22, 0.80), (0.10, 0.52), (0.40, 0.18), (0.84, 0.08))
    inner = _bezier((0.84, 0.08), (0.76, 0.40), (0.56, 0.70), (0.22, 0.80))
    p.poly(outer + inner)
    p.poly([(0.11, 0.52), (0.30, 0.50), (0.15, 0.44)], p.bg)      # splits in the vane
    p.poly([(0.30, 0.22), (0.44, 0.35), (0.35, 0.18)], p.bg)
    p.poly([(0.80, 0.42), (0.60, 0.52), (0.76, 0.50)], p.bg)
    shaft = _bezier((0.12, 0.92), (0.34, 0.62), (0.58, 0.32), (0.84, 0.08), 40)
    p.line(shaft[:30], 0.028, p.bg)
    p.line(shaft[:9], 0.04)                                       # quill below the vane


def _bird(p: _Pen):
    left = (_bezier((0.50, 0.54), (0.40, 0.34), (0.24, 0.24), (0.04, 0.32))
            + _bezier((0.04, 0.32), (0.24, 0.40), (0.38, 0.52), (0.50, 0.70)))
    right = [(1 - x, y) for x, y in left]
    p.poly(left)
    p.poly(right)
    p.ell(0.50, 0.60, 0.05, 0.11)
    p.poly([(0.46, 0.68), (0.50, 0.80), (0.54, 0.68)])
    p.ell(0.50, 0.50, 0.035, 0.035)


def _owl(p: _Pen):
    p.ell(0.50, 0.56, 0.34, 0.33)
    p.poly([(0.20, 0.40), (0.22, 0.12), (0.40, 0.30)])
    p.poly([(0.80, 0.40), (0.78, 0.12), (0.60, 0.30)])
    for cx in (0.36, 0.64):
        p.ell(cx, 0.50, 0.125, 0.125, p.bg)
        p.ell(cx, 0.50, 0.065, 0.065)
        p.ell(cx + 0.02, 0.48, 0.02, 0.02, p.bg)
    p.poly([(0.46, 0.62), (0.54, 0.62), (0.50, 0.74)], p.bg)


def _pugmark(p: _Pen):
    pad = (_bezier((0.50, 0.46), (0.68, 0.46), (0.80, 0.62), (0.76, 0.78))
           + _bezier((0.76, 0.78), (0.70, 0.90), (0.58, 0.82), (0.50, 0.86))
           + _bezier((0.50, 0.86), (0.42, 0.82), (0.30, 0.90), (0.24, 0.78))
           + _bezier((0.24, 0.78), (0.20, 0.62), (0.32, 0.46), (0.50, 0.46)))
    p.poly(pad)
    for cx, cy, a in ((0.20, 0.42, -25), (0.38, 0.24, -8), (0.62, 0.24, 8), (0.80, 0.42, 25)):
        p.ell(cx, cy, 0.085, 0.115, angle=a)


def _aperture(p: _Pen):
    p.ell(0.5, 0.5, 0.40, 0.40)
    r_in = 0.15
    hexa = [(0.5 + r_in * math.cos(math.radians(30 + 60 * i)), 0.5 + r_in * math.sin(math.radians(30 + 60 * i)))
            for i in range(6)]
    p.poly(hexa, p.bg)
    for i in range(6):
        x, y = hexa[i]
        a = math.radians(30 + 60 * i + 90)
        p.line([(x, y), (x + 0.30 * math.cos(a), y + 0.30 * math.sin(a))], 0.025, p.bg)
    ring = [(0.5 + 0.40 * math.cos(t), 0.5 + 0.40 * math.sin(t)) for t in (2 * math.pi * i / 120 for i in range(121))]
    p.line(ring, 0.03)


def _leaf(p: _Pen):
    a = _bezier((0.16, 0.84), (0.14, 0.42), (0.44, 0.14), (0.86, 0.14))
    b = _bezier((0.86, 0.14), (0.86, 0.56), (0.56, 0.86), (0.16, 0.84))
    p.poly(a + b)
    p.line([(0.20, 0.80), (0.78, 0.22)], 0.028, p.bg)
    for t in (0.3, 0.48, 0.66):
        x, y = 0.20 + 0.58 * t, 0.80 - 0.58 * t
        p.line([(x, y), (x - 0.02, y - 0.15)], 0.02, p.bg)
        p.line([(x, y), (x + 0.15, y + 0.02)], 0.02, p.bg)
    p.line([(0.10, 0.90), (0.22, 0.78)], 0.035)


def _lens_bird(p: _Pen):
    ring = [(0.5 + 0.40 * math.cos(t), 0.5 + 0.40 * math.sin(t)) for t in (2 * math.pi * i / 120 for i in range(121))]
    p.line(ring, 0.06)
    ring2 = [(0.5 + 0.30 * math.cos(t), 0.5 + 0.30 * math.sin(t)) for t in (2 * math.pi * i / 120 for i in range(121))]
    p.line(ring2, 0.018)
    # small perched bird silhouette inside the lens
    body = (_bezier((0.34, 0.58), (0.36, 0.44), (0.50, 0.40), (0.58, 0.46))
            + _bezier((0.58, 0.46), (0.62, 0.38), (0.70, 0.38), (0.72, 0.44))
            + [(0.78, 0.45)]
            + _bezier((0.72, 0.48), (0.70, 0.60), (0.58, 0.66), (0.48, 0.64))
            + [(0.30, 0.72)])
    p.poly(body)
    p.line([(0.42, 0.68), (0.66, 0.68)], 0.02)


def _vanam(p: _Pen):
    """Vaanam ("forest"): three trees, the middle one tallest, a bird flying over them, a ground line."""
    def crown(cx, top, w, base, grow=0.0):
        right = _bezier((cx, top - grow), (cx + w * 0.62 + grow, top + (base - top) * 0.28),
                        (cx + w * 0.58 + grow, base - (base - top) * 0.05), (cx + 0.02, base + grow), 30)
        return right + [(2 * cx - x, y) for x, y in reversed(right)]

    def tree(cx, top, w, base, cut=False):
        if cut:   # thin gap in the background colour so overlapping crowns stay readable
            p.poly(crown(cx, top, w, base, 0.035), p.bg)
        p.poly(crown(cx, top, w, base))
        p.poly([(cx - 0.022, base - 0.04), (cx + 0.022, base - 0.04), (cx + 0.022, 0.84), (cx - 0.022, 0.84)])

    tree(0.25, 0.40, 0.30, 0.76)
    tree(0.75, 0.40, 0.30, 0.76)
    tree(0.50, 0.16, 0.36, 0.76, cut=True)
    p.line([(0.06, 0.86), (0.94, 0.86)], 0.04)             # ground
    wing = _bezier((0.70, 0.17), (0.75, 0.10), (0.79, 0.10), (0.82, 0.18), 16)
    p.line(wing, 0.032)                                      # bird in flight
    p.line([(0.82 + (0.82 - x), y) for x, y in wing], 0.032)


def _vaanam(p: _Pen):
    """Vaanam ("sky"): a bird soaring across the sky in front of the sun, over the curve of the horizon."""
    p.ell(0.70, 0.27, 0.15, 0.15)                              # sun
    def wing(grow):
        return (_bezier((0.50, 0.46 - grow), (0.38, 0.30 - grow), (0.22, 0.24 - grow), (0.03, 0.30 - grow))
                + _bezier((0.03, 0.30 + grow), (0.20, 0.42 + grow), (0.36, 0.54 + grow), (0.48, 0.66 + grow)))
    for g, fill in ((0.035, p.bg), (0.0, None)):               # outline gap, then the bird
        lw = wing(g)
        p.poly(lw, fill); p.poly([(1.0 - x, y) for x, y in lw], fill)
    p.ell(0.50, 0.55, 0.05, 0.10)
    p.poly([(0.46, 0.62), (0.50, 0.74), (0.54, 0.62)])          # tail
    p.line(_bezier((0.06, 0.88), (0.30, 0.79), (0.70, 0.79), (0.94, 0.88), 30), 0.045)   # horizon


def _font(px: int):
    names = ["segoeuib.ttf", "seguisb.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "Helvetica.ttc"]
    dirs = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts", Path("/usr/share/fonts/truetype/dejavu"),
            Path("/Library/Fonts"), Path("/System/Library/Fonts")]
    for d in dirs:
        for n in names:
            f = d / n
            if f.exists():
                try:
                    return ImageFont.truetype(str(f), px)
                except OSError:
                    pass
    try:
        return ImageFont.load_default(size=px)
    except TypeError:
        return ImageFont.load_default()


def _monogram(p: _Pen, text: str):
    text = "".join(ch for ch in (text or "WS") if not ch.isspace())[:3] or "WS"
    box = p.S * 0.72
    px = int(box * (0.78 if len(text) == 1 else 0.56 if len(text) == 2 else 0.42))
    f = _font(px)
    l, t, r, b = p.d.textbbox((0, 0), text, font=f)
    cx, cy = p.o + p.S * 0.5, p.o + p.S * 0.5
    p.d.text((cx - (l + r) / 2, cy - (t + b) / 2), text, font=f, fill=p.fg)


DRAW = {"vaanam": _vaanam, "vanam": _vanam, "feather": _feather, "bird": _bird, "owl": _owl, "pugmark": _pugmark, "aperture": _aperture,
        "leaf": _leaf, "lens_bird": _lens_bird}


def _background(size: int, shape: str, bg) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    if shape == "none":
        return img
    d = ImageDraw.Draw(img)
    m = size * 0.03
    if shape == "circle":
        d.ellipse([m, m, size - m, size - m], fill=bg)
    else:
        d.rounded_rectangle([m, m, size - m, size - m], radius=size * (0.22 if shape == "rounded" else 0.34), fill=bg)
    return img


def render(s: dict, size: int = 256, custom_source: Path | None = None) -> Image.Image:
    """The logo as an RGBA image (drawn 4x larger, then reduced, for smooth edges)."""
    c = config(s)
    bg, fg = colours(c)
    big = max(64, size) * 4
    img = _background(big, c["logo_shape"], _rgb(bg) + (255,))
    style = c["logo_style"]
    src = Path(custom_source) if custom_source else CUSTOM_SRC
    if style == "custom" and src.exists():
        try:
            pic = ImageOps.exif_transpose(Image.open(src)).convert("RGBA")
        except OSError:
            pic = None
        if pic is not None:
            if c["logo_shape"] == "none" or c["logo_custom_fit"] == "fill":
                pic = ImageOps.fit(pic, (big, big), Image.Resampling.LANCZOS)
                mask = _background(big, c["logo_shape"] if c["logo_shape"] != "none" else "squircle",
                                   (255, 255, 255, 255)).getchannel("A") if c["logo_shape"] != "none" else None
                if mask is not None:
                    pic.putalpha(Image.composite(pic.getchannel("A"), Image.new("L", pic.size, 0), mask))
                img = Image.alpha_composite(Image.new("RGBA", img.size, (0, 0, 0, 0)), pic)
            else:
                inner = int(big * 0.70)
                pic.thumbnail((inner, inner), Image.Resampling.LANCZOS)
                img.alpha_composite(pic, ((big - pic.width) // 2, (big - pic.height) // 2))
            return img.resize((size, size), Image.Resampling.LANCZOS)
        style = "vaanam"    # picture missing: fall back to the default mark
    d = ImageDraw.Draw(img)
    inset = 0.17 if c["logo_shape"] != "none" else 0.04
    if c["logo_shape"] == "circle":
        inset = 0.21
    pen = _Pen(d, big * inset, big * (1 - 2 * inset), _rgb(fg) + (255,),
               _rgb(bg) + (255,) if c["logo_shape"] != "none" else (0, 0, 0, 0))
    if style == "monogram":
        _monogram(pen, c["logo_text"])
    else:
        DRAW.get(style, _vaanam)(pen)
    return img.resize((size, size), Image.Resampling.LANCZOS)


# ------------------------------------------------------------------ files

def _fingerprint(s: dict) -> str:
    c = config(s)
    extra = ""
    if c["logo_style"] == "custom" and CUSTOM_SRC.exists():
        st = CUSTOM_SRC.stat()
        extra = f"{st.st_size}:{st.st_mtime_ns}"
    return hashlib.sha1((json.dumps(c, sort_keys=True) + extra + "v1").encode()).hexdigest()[:16]


def set_custom_picture(path: str | Path) -> Path:
    """Copy the user's picture into Vaanam (so moving / deleting the original does not matter)."""
    BRAND_DIR.mkdir(parents=True, exist_ok=True)
    img = ImageOps.exif_transpose(Image.open(path))
    img = img.convert("RGBA")
    img.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    img.save(CUSTOM_SRC)
    return CUSTOM_SRC


def build(s: dict, force: bool = False) -> Path:
    """Write logo.png and logo.ico for the current settings (only when they changed)."""
    BRAND_DIR.mkdir(parents=True, exist_ok=True)
    stamp = BRAND_DIR / "logo.stamp"
    fp = _fingerprint(s)
    if not force and LOGO_PNG.exists() and LOGO_ICO.exists():
        try:
            if stamp.read_text(encoding="utf-8").strip() == fp:
                return LOGO_PNG
        except OSError:
            pass
    big = render(s, 256)
    big.save(LOGO_PNG)
    frames = [render(s, n) for n in ICON_SIZES]   # each size drawn on its own: crisp small icons
    frames[-1].save(LOGO_ICO, format="ICO", sizes=[(n, n) for n in ICON_SIZES], append_images=frames[:-1])
    for n, fr in zip(ICON_SIZES, frames):
        if n in (16, 24, 32, 48, 64, 128):
            fr.save(BRAND_DIR / f"logo_{n}.png")
    stamp.write_text(fp, encoding="utf-8")
    return LOGO_PNG


def reset_files() -> None:
    for p in BRAND_DIR.glob("logo*"):
        try:
            p.unlink()
        except OSError:
            pass


def update_windows_shortcuts(log=lambda m: None) -> bool:
    """Point the Desktop / Start-menu shortcuts and the Apps entry at the new icon (Windows only)."""
    if not sys.platform.startswith("win") or not LOGO_ICO.exists():
        return False
    ico = str(LOGO_ICO).replace("'", "''")
    ps = ("$w=New-Object -ComObject WScript.Shell;"
          "$sm=[Environment]::GetFolderPath('Programs')+'\\Vaanam';"
          "$d=[Environment]::GetFolderPath('Desktop');"
          "foreach($p in @($d+'\\Vaanam.lnk',$sm+'\\Vaanam.lnk',$sm+'\\Vaanam Viewer.lnk')){"
          f" if(Test-Path $p){{ $s=$w.CreateShortcut($p); $s.IconLocation='{ico},0'; $s.Save() }} }};"
          "$k='HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Vaanam';"
          f"if(Test-Path $k){{ Set-ItemProperty $k DisplayIcon '{ico}' }}")
    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                       creationflags=flags, timeout=30, capture_output=True)
        if shutil.which("ie4uinit.exe") or Path(os.environ.get("WINDIR", "C:/Windows"), "System32", "ie4uinit.exe").exists():
            subprocess.run(["ie4uinit.exe", "-show"], creationflags=flags, timeout=15, capture_output=True)
        return True
    except Exception as e:   # icons are cosmetic: never stop the app for them
        log(f"Could not update the shortcut icons: {e}")
        return False


def set_windows_app_id() -> None:
    """Group Vaanam's windows under its own taskbar button and icon (instead of Python's)."""
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Vaanam.App")
        except Exception:
            pass


def qicon(s: dict):
    """QIcon with every size drawn separately (sharp in the title bar, taskbar and Alt+Tab)."""
    from PySide6.QtGui import QIcon
    try:
        build(s)
    except Exception:
        return None
    icon = QIcon()
    for n in (16, 24, 32, 48, 64, 128):
        f = BRAND_DIR / f"logo_{n}.png"
        if f.exists():
            icon.addFile(str(f))
    icon.addFile(str(LOGO_PNG))
    return icon


def qpixmap(s: dict, size: int):
    """A logo pixmap for labels (drawn at the screen's pixel density)."""
    from PySide6.QtGui import QGuiApplication, QPixmap
    import io
    ratio = 1.0
    try:
        ratio = QGuiApplication.primaryScreen().devicePixelRatio() or 1.0
    except Exception:
        pass
    img = render(s, max(16, int(size * ratio)))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    pm = QPixmap()
    pm.loadFromData(buf.getvalue(), "PNG")
    try:
        pm.setDevicePixelRatio(ratio)
    except Exception:
        pass
    return pm
