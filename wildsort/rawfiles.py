# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Finding RAW files (any camera brand), reading previews and capture times."""
from __future__ import annotations

import io
import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

# Still-photo RAW formats (case-insensitive). Everything LibRaw knows, plus a built-in fallback that pulls the
# camera's embedded JPEG straight out of the file - so formats LibRaw cannot decode yet (e.g. Nikon
# High Efficiency HE / HE* NEF from the Z8, Z9, Zf, Z6III) still preview, identify and sort.
RAW_EXTENSIONS = {
    ".3fr", ".3pr", ".ari", ".arw", ".bay", ".bmq", ".cap", ".cr2", ".cr3", ".crw", ".cs1", ".dc2", ".dcr", ".dcs",
    ".dng", ".drf", ".eip", ".erf", ".fff", ".gpr", ".ia", ".iiq", ".k25", ".kc2", ".kdc", ".mdc", ".mef", ".mfw",
    ".mos", ".mrw", ".nef", ".nrw", ".obm", ".orf", ".ori", ".pef", ".ptx", ".pxn", ".qtk", ".raf", ".raw", ".rdc",
    ".rw1", ".rw2", ".rwl", ".rwz", ".sr2", ".srf", ".srw", ".sti", ".x3f",
}
_extra_extensions: set[str] = set()


def set_extra_extensions(exts) -> None:
    """Formats added by the user in Settings (e.g. a brand-new camera's extension)."""
    _extra_extensions.clear()
    for e in exts or []:
        e = e.strip().lower()
        if e:
            _extra_extensions.add(e if e.startswith(".") else "." + e)


JPEG_EXTENSIONS = {".jpg", ".jpeg", ".jpe", ".hif", ".heif", ".heic"}
SIDECAR_EXTENSIONS = {".xmp", ".pp3", ".dop", ".on1", ".acr", ".cos", ".arp", ".nksc"}


@dataclass
class RawFile:
    path: Path
    sidecars: list[Path] = field(default_factory=list)
    paired_jpegs: list[Path] = field(default_factory=list)
    taken: datetime | None = None
    time_source: str = ""
    gps: tuple[float, float] | None = None


def is_raw(path: Path) -> bool:
    ext = path.suffix.lower()
    return ext in RAW_EXTENSIONS or ext in _extra_extensions


_OUTPUT_NAMES = {"Vaanam Sorted", "Vanam Sorted", "WildSort Sorted", "_Vaanam logs", "_Vanam logs", "_WildSort logs"}


def scan(folder: Path, recursive: bool = False, skip_dirs: set[Path] | None = None) -> list[RawFile]:
    """Return RAW files in `folder`. JPEG/HEIF and other files are ignored.

    Sidecars that share the RAW's name (IMG_001.xmp or IMG_001.NEF.xmp) are attached
    so they can move together.
    """
    folder = Path(folder)
    skip = {p.resolve() for p in (skip_dirs or set())}
    results: list[RawFile] = []

    def handle_dir(d: Path, names: list[str]) -> None:
        by_stem: dict[str, list[Path]] = {}
        for n in names:
            p = d / n
            by_stem.setdefault(Path(n).stem.lower(), []).append(p)
        for n in sorted(names, key=str.lower):
            p = d / n
            if not is_raw(p) or not p.is_file():
                continue
            rf = RawFile(p)
            stem = p.stem.lower()
            for other in by_stem.get(stem, []):
                ext = other.suffix.lower()
                if ext in SIDECAR_EXTENSIONS:
                    rf.sidecars.append(other)
                elif ext in JPEG_EXTENSIONS:
                    rf.paired_jpegs.append(other)
            # IMG_001.NEF.xmp style sidecars
            for other in by_stem.get(p.name.lower(), []):
                if other.suffix.lower() in SIDECAR_EXTENSIONS:
                    rf.sidecars.append(other)
            results.append(rf)

    if recursive:
        for root, dirs, files in os.walk(folder):
            rp = Path(root)
            dirs[:] = sorted(d for d in dirs if (rp / d).resolve() not in skip and not d.startswith(".")
                             and d not in _OUTPUT_NAMES)
            handle_dir(rp, files)
    else:
        try:
            names = [e.name for e in os.scandir(folder) if e.is_file()]
        except OSError:
            names = []
        handle_dir(folder, names)
    return results


# ---------------------------------------------------------------- previews

def _open_raw(path: Path):
    """rawpy.imread, with a fallback for paths LibRaw cannot open on Windows (e.g. non-ASCII folder names):
    hand LibRaw the file's bytes instead of its name. Only the embedded preview is extracted later -
    the sensor data is not decoded unless a demosaic is explicitly requested."""
    import rawpy
    try:
        return rawpy.imread(str(path))
    except Exception as first:
        unsupported = getattr(rawpy, "LibRawFileUnsupportedError", ())
        if (unsupported and isinstance(first, unsupported)) or str(path).isascii():
            raise   # the format itself is the problem (e.g. Nikon HE*): reading the bytes would not help
        try:
            with open(path, "rb") as f:
                return rawpy.imread(io.BytesIO(f.read()))
        except Exception:
            raise first


def _jpeg_size_at(data, i: int):
    """(width, height) of a JPEG starting at data[i] by reading its markers (no decoding), else None."""
    n = len(data)
    j = i + 2
    for _ in range(64):
        if j + 4 > n or data[j] != 0xFF:
            return None
        marker = data[j + 1]
        if marker == 0xFF:          # fill byte
            j += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            j += 2
            continue
        seg = int.from_bytes(data[j + 2:j + 4], "big")
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            if j + 9 > n:
                return None
            h = int.from_bytes(data[j + 5:j + 7], "big")
            w = int.from_bytes(data[j + 7:j + 9], "big")
            return (w, h) if w and h else None
        if marker == 0xDA or seg < 2:
            return None
        j += 2 + seg
    return None


def _tiff_jpeg(path: Path):
    """Most RAW formats are TIFF inside (NEF incl. HE / HE*, CR2, ARW, DNG, PEF, ERF, 3FR...). Follow the
    directory entries to the embedded preview JPEGs and read only the largest one - a few MB instead of the
    whole 25-60 MB file. Returns the JPEG's bytes, or None when the file is not laid out that way."""
    import struct
    with open(path, "rb") as f:
        head = f.read(8)
        if len(head) < 8 or head[:2] not in (b"II", b"MM"):
            return None
        e = "<" if head[:2] == b"II" else ">"
        f.seek(0, 2)
        fsize = f.tell()
        sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8, 13: 4}
        todo, seen, cands = [struct.unpack(e + "I", head[4:8])[0]], set(), []

        def values(typ, count, raw):
            w = sizes.get(typ, 1)
            if w * count > 4:
                (off,) = struct.unpack(e + "I", raw)
                if off + w * count > fsize or count > 4096:
                    return []
                here = f.tell()
                f.seek(off)
                raw = f.read(w * count)
                f.seek(here)
            else:
                raw = raw[:w * count]
            if typ == 3:
                return list(struct.unpack(e + "%dH" % count, raw))
            if typ in (4, 13, 9):
                return list(struct.unpack(e + "%dI" % count, raw))
            return []

        while todo and len(seen) < 32:
            off = todo.pop(0)
            if not off or off in seen or off + 2 > fsize:
                continue
            seen.add(off)
            f.seek(off)
            raw_n = f.read(2)
            if len(raw_n) < 2:
                continue
            (n,) = struct.unpack(e + "H", raw_n)
            if n == 0 or n > 1000:
                continue
            block = f.read(12 * n + 4)
            tags = {}
            for k in range(n):
                tag, typ, count = struct.unpack(e + "HHI", block[12 * k:12 * k + 8])
                tags[tag] = (typ, count, block[12 * k + 8:12 * k + 12])
            get = lambda t: values(*tags[t]) if t in tags else []
            jo, jl = get(0x201), get(0x202)                      # JPEGInterchangeFormat (+Length)
            if jo and jl:
                cands.append((jo[0], jl[0]))
            if get(0x103)[:1] in ([6], [7]) and len(get(0x111)) == 1 and len(get(0x117)) == 1:
                cands.append((get(0x111)[0], get(0x117)[0]))     # single-strip JPEG (DNG / NEF previews)
            todo += get(0x14A)                                   # SubIFDs: previews often live here
            if len(block) >= 12 * n + 4:
                todo.append(struct.unpack(e + "I", block[12 * n:12 * n + 4])[0])   # next IFD
        best, best_area = None, 0
        for off, length in cands:
            if length < 1000 or off + length > fsize:
                continue
            f.seek(off)
            start = f.read(65536)
            if start[:2] != b"\xff\xd8":
                continue
            size = _jpeg_size_at(start, 0)
            if size and size[0] * size[1] > best_area:
                best, best_area = (off, length), size[0] * size[1]
        if best is None:
            return None
        f.seek(best[0])
        return f.read(best[1])


def scan_embedded_jpeg(path: Path, max_candidates: int = 200):
    """Find the largest JPEG stored inside any RAW file (works without LibRaw support for the format)."""
    from PIL import Image
    data = Path(path).read_bytes()
    best, best_area, pos = None, 0, 0
    for _ in range(max_candidates):
        i = data.find(b"\xff\xd8\xff", pos)
        if i < 0:
            break
        size = _jpeg_size_at(data, i)
        if size and size[0] * size[1] > best_area:
            best, best_area = i, size[0] * size[1]
        pos = i + 3
    if best is None:
        return None
    img = Image.open(io.BytesIO(data[best:]))
    img.size  # header parsed; decoding happens later (at reduced size if possible)
    return img


def _embedded_jpeg(path: Path):
    """The camera's embedded JPEG (full size on most modern cameras), not yet decoded."""
    from PIL import Image
    try:
        import rawpy
        with _open_raw(path) as raw:
            thumb = raw.extract_thumb()
        if thumb.format == rawpy.ThumbFormat.JPEG:
            return Image.open(io.BytesIO(thumb.data))
    except Exception:
        pass
    try:   # LibRaw cannot open it (new format, e.g. Nikon HE*) or rawpy is missing: TIFF directories first
        data = _tiff_jpeg(path)
        if data:
            return Image.open(io.BytesIO(data))
    except Exception:
        pass
    try:   # anything else: search the whole file for the largest JPEG
        return scan_embedded_jpeg(path)
    except Exception:
        return None


def _demosaic(path: Path):
    from PIL import Image
    with _open_raw(path) as raw:
        return Image.fromarray(raw.postprocess(half_size=True, use_camera_wb=True))


def _decode(img, longest: int):
    """Decode a JPEG at reduced size (fast) and apply EXIF rotation."""
    from PIL import ImageOps
    w, h = img.size
    scale = longest / max(w, h)
    if scale < 1:
        img.draft("RGB", (max(1, int(w * scale)), max(1, int(h * scale))))
    return ImageOps.exif_transpose(img).convert("RGB")


def _base_preview(path: Path):
    """(upright preview image <= previewcache.SIZE, (full w, full h)), decoding the RAW only on a cache miss."""
    from . import previewcache
    hit = previewcache.get(path)
    if hit is not None:
        return hit
    img = _embedded_jpeg(path)
    if img is not None and max(img.size) >= 600:
        w, h = img.size
        try:
            if img.getexif().get(274, 1) in (5, 6, 7, 8):   # rotated 90 degrees by the camera
                w, h = h, w
        except Exception:
            pass
        out = _decode(img, previewcache.SIZE)
    else:
        out = _demosaic(path).convert("RGB")
        w, h = out.size
    if max(out.size) > previewcache.SIZE:
        out.thumbnail((previewcache.SIZE, previewcache.SIZE))
    previewcache.put(path, out, (w, h))
    return out, (w, h)


def _sized(img, longest: int):
    """Reduce a (possibly not yet decoded) preview to `longest` px, using fast JPEG draft decoding."""
    if getattr(img, "format", None) == "JPEG" and max(img.size) > longest:
        img = _decode(img, longest)
    img = img.convert("RGB")
    if max(img.size) > longest:
        img = img.copy()
        img.thumbnail((longest, longest))
    return img


def load_preview(path: Path, max_size: int = 2048):
    """PIL RGB image of a RAW file, longest side <= max_size (from the preview cache when possible).

    Uses the embedded JPEG preview first (fast, colour-correct); falls back to a
    half-size demosaic when there is no usable preview.
    """
    img, _full = _base_preview(path)
    return _sized(img, max_size)


def preview_for_view(path: Path, longest: int):
    """For the viewer: (RGB image no larger than `longest`, (full width, full height) of the photo).
    Screen-size views come from the preview cache; 100% views decode the embedded preview in full."""
    from . import previewcache
    if longest <= previewcache.SIZE:
        img, full = _base_preview(path)
        return _sized(img, longest), full
    img = _embedded_jpeg(path)
    if img is not None and max(img.size) >= 600:
        w, h = img.size
        try:
            if img.getexif().get(274, 1) in (5, 6, 7, 8):
                w, h = h, w
        except Exception:
            pass
        out = _decode(img, longest)
    else:
        out = _demosaic(path).convert("RGB")
        w, h = out.size
    if max(out.size) > longest:
        out.thumbnail((longest, longest))
    return out, (w, h)


def load_region(path: Path, box, target: int = 768, fallback=None):
    """Crop `box` (normalised x0, y0, x1, y1) at the highest useful resolution.

    Decodes the embedded JPEG only as large as needed for the crop to reach `target`
    pixels, so a small distant bird is still judged at close to full resolution.
    """
    img = _embedded_jpeg(path)
    if img is None:
        img = fallback if fallback is not None else _demosaic(path)
        full = img
    else:
        x0, y0, x1, y1 = box
        frac = max(x1 - x0, y1 - y0, 1e-3)
        full = _decode(img, int(target / frac) + 1)
    W, H = full.size
    x0, y0, x1, y1 = box
    crop = full.crop((int(x0 * W), int(y0 * H), max(int(x1 * W), int(x0 * W) + 1), max(int(y1 * H), int(y0 * H) + 1)))
    if max(crop.size) > target:
        crop.thumbnail((target, target))
    return crop


def load_jpeg(path: Path, max_size: int = 2048):
    """A camera JPEG (shot together with the RAW) decoded at reduced size - used only to identify."""
    from PIL import Image
    img = Image.open(path)
    return _sized(_decode(img, max_size), max_size)


def quick_thumb(path: Path, size: int = 640):
    """Small preview for fast checks (keyframe choice, grid thumbnails)."""
    img, _full = _base_preview(path)
    return _sized(img, size)


# ---------------------------------------------------------------- metadata

def _parse_exif_time(value: str, subsec: str | None = None) -> datetime | None:
    try:
        dt = datetime.strptime(str(value).strip()[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    if subsec:
        digits = "".join(c for c in str(subsec) if c.isdigit())[:6]
        if digits:
            dt = dt.replace(microsecond=int(digits.ljust(6, "0")))
    return dt


def _dms(values, ref) -> float | None:
    try:
        parts = [float(v.num) / float(v.den) if hasattr(v, "num") else float(v) for v in values]
        deg = parts[0] + parts[1] / 60 + parts[2] / 3600
    except (TypeError, ValueError, ZeroDivisionError, IndexError):
        return None
    return -deg if str(ref).strip().upper() in ("S", "W") else deg


def read_metadata(path: Path) -> tuple[datetime | None, tuple[float, float] | None, str]:
    """Capture time and GPS (cached per file, so a second run never re-reads them)."""
    from . import previewcache
    hit = previewcache.get_meta(path)
    if hit is None:
        hit = _read_metadata(path)       # what the EXIF says (possibly: no capture time at all)
        previewcache.put_meta(path, *hit)
    dt, gps, src = hit
    if dt is None:
        try:  # last resort: file time (cameras set it; most copy tools keep it) - always read fresh
            dt, src = datetime.fromtimestamp(os.stat(path).st_mtime), "mtime"
        except OSError:
            pass
    return dt, gps, src


def _read_metadata(path: Path) -> tuple[datetime | None, tuple[float, float] | None, str]:
    """Capture time and GPS: EXIF in the RAW, then EXIF in its embedded preview (e.g. CR3)."""
    dt, gps, src = None, None, ""
    try:
        import exifread
        with open(path, "rb") as f:
            tags = exifread.process_file(f, details=False)
        dto = tags.get("EXIF DateTimeOriginal") or tags.get("Image DateTime")
        if dto:
            dt = _parse_exif_time(str(dto), str(tags.get("EXIF SubSecTimeOriginal", "")) or None)
            src = "exif" if dt else ""
        if "GPS GPSLatitude" in tags and "GPS GPSLongitude" in tags:
            lat = _dms(tags["GPS GPSLatitude"].values, tags.get("GPS GPSLatitudeRef", "N"))
            lon = _dms(tags["GPS GPSLongitude"].values, tags.get("GPS GPSLongitudeRef", "E"))
            if lat is not None and lon is not None and (lat, lon) != (0.0, 0.0):
                gps = (lat, lon)
    except Exception:
        pass
    # Only when the RAW's own EXIF was unreadable (e.g. CR3) look inside the embedded preview. A photo whose
    # EXIF simply has no GPS (most photos) is NOT re-opened for it - that was a big slowdown before 0.11.
    if dt is None:
        try:
            img = _embedded_jpeg(path)
            exif = img.getexif() if img is not None else None
            if exif:
                if dt is None:
                    sub = exif.get_ifd(0x8769)
                    dt = _parse_exif_time(sub.get(36867) or exif.get(306) or "", sub.get(37521))
                    src = "preview-exif" if dt else src
                if gps is None:
                    g = exif.get_ifd(0x8825)
                    if 2 in g and 4 in g:
                        lat, lon = _dms(g[2], g.get(1, "N")), _dms(g[4], g.get(3, "E"))
                        if lat is not None and lon is not None and (lat, lon) != (0.0, 0.0):
                            gps = (lat, lon)
        except Exception:
            pass
    return dt, gps, src


def _ratio(v) -> float | None:
    try:
        v = v.values[0] if hasattr(v, "values") else v
        return float(v.num) / float(v.den) if hasattr(v, "num") else float(v)
    except (TypeError, ValueError, ZeroDivisionError, IndexError, AttributeError):
        return None


def read_exif_summary(path: Path) -> dict:
    """Camera, lens and exposure for the viewer. Missing values are simply left out."""
    out: dict[str, str] = {}
    tags = {}
    try:
        import exifread
        with open(path, "rb") as f:
            tags = exifread.process_file(f, details=False)
    except Exception:
        tags = {}

    def tag(*names):
        for n in names:
            if n in tags and str(tags[n]).strip():
                return tags[n]
        return None
    make, model = tag("Image Make"), tag("Image Model")
    if make or model:
        mk, md = str(make or "").strip(), str(model or "").strip()
        out["Camera"] = md if mk and md.lower().startswith(mk.split()[0].lower()) else f"{mk} {md}".strip()
    lens = tag("EXIF LensModel", "MakerNote LensModel")
    if lens:
        out["Lens"] = str(lens).strip()
    t = _ratio(tag("EXIF ExposureTime"))
    if t:
        out["Shutter"] = f"1/{round(1 / t)} s" if t < 1 else f"{t:g} s"
    fnum = _ratio(tag("EXIF FNumber"))
    if fnum:
        out["Aperture"] = f"f/{fnum:.1f}".replace(".0", "")
    iso = tag("EXIF ISOSpeedRatings", "EXIF PhotographicSensitivity")
    if iso:
        out["ISO"] = str(iso)
    fl = _ratio(tag("EXIF FocalLength"))
    if fl:
        out["Focal length"] = f"{fl:g} mm"
    dt, gps, _src = read_metadata(path)
    if dt:
        out["Taken"] = dt.strftime("%d %b %Y  %H:%M:%S")
    if gps:
        out["GPS"] = f"{gps[0]:.5f}, {gps[1]:.5f}"
    if len(out) <= 2:   # e.g. CR3: EXIF lives in the embedded preview
        try:
            img = _embedded_jpeg(path)
            ex = img.getexif() if img is not None else None
            if ex:
                sub = ex.get_ifd(0x8769)
                if "Camera" not in out and (ex.get(271) or ex.get(272)):
                    out["Camera"] = f"{ex.get(271, '')} {ex.get(272, '')}".strip()
                if "Lens" not in out and sub.get(42036):
                    out["Lens"] = str(sub.get(42036))
                if "Shutter" not in out and sub.get(33434):
                    t = float(sub.get(33434))
                    out["Shutter"] = f"1/{round(1 / t)} s" if 0 < t < 1 else f"{t:g} s"
                if "Aperture" not in out and sub.get(33437):
                    out["Aperture"] = f"f/{float(sub.get(33437)):.1f}".replace(".0", "")
                if "ISO" not in out and sub.get(34855):
                    out["ISO"] = str(sub.get(34855))
                if "Focal length" not in out and sub.get(37386):
                    out["Focal length"] = f"{float(sub.get(37386)):g} mm"
        except Exception:
            pass
    try:
        out["File"] = f"{Path(path).suffix.upper().lstrip('.')}  \u00b7  {Path(path).stat().st_size / 2**20:.1f} MB"
    except OSError:
        pass
    return out


def read_capture_time(path: Path):  # kept for compatibility with 0.1.x
    dt, _gps, src = read_metadata(path)
    return dt, src
