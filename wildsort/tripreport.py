# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Trip report: one self-contained web page for a shoot - species list (English, Tamil, scientific), the best
photo of each species, dates, place and counts. Opens in any browser; easy to share (one file, no links to
your disk). (c) 2026 Varun Marimuthu."""
from __future__ import annotations

import base64
import html
import io
from collections import OrderedDict
from datetime import datetime
from pathlib import Path

from . import __version__

GROUP_TITLES = OrderedDict([("bird", "Birds"), ("mammal", "Mammals"), ("reptile", "Reptiles"),
                            ("amphibian", "Amphibians"), ("insect", "Insects & spiders"), ("plant", "Plants")])


def _cover(members):
    best = [m for m in members if getattr(m, "best", False)]
    if best:
        return best[0]
    return max(members, key=lambda m: (m.keyframe, m.decision.confidence))


def _thumb_b64(item, size: int, loader) -> str:
    try:
        img = loader(item.raw.path, size)
        if getattr(item, "box", None) and img is not None:
            x0, y0, x1, y1 = item.box                 # frame the animal (with some room around it)
            w, h = img.size
            cx, cy, bw, bh = (x0 + x1) / 2 * w, (y0 + y1) / 2 * h, (x1 - x0) * w, (y1 - y0) * h
            side = max(bw, bh) * 1.6
            if side < min(w, h) * 0.9:
                l, t = max(0, cx - side * 0.75), max(0, cy - side / 2)
                img = img.crop((int(l), int(t), int(min(w, l + side * 1.5)), int(min(h, t + side))))
        img = img.convert("RGB")
        img.thumbnail((size, size))
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=82)
        return base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:
        return ""


def species_rows(items, tamil=None):
    """[(group, [row...])], row = dict(common, scientific, tamil, photos, first, last, cover)."""
    by: dict[str, list] = OrderedDict()
    for it in items:
        d = it.decision
        if d.status != "sorted" or not (d.scientific or d.common) or d.category not in GROUP_TITLES:
            continue
        by.setdefault((d.scientific or d.common).lower(), []).append(it)
    groups: dict[str, list] = OrderedDict((g, []) for g in GROUP_TITLES)
    for members in by.values():
        d = members[0].decision
        times = sorted(m.raw.taken for m in members if m.raw.taken)
        groups[d.category].append({
            "common": d.common, "scientific": d.scientific,
            "tamil": (tamil(d.scientific) if tamil and d.scientific else "") or "",
            "photos": len(members), "first": times[0] if times else None, "last": times[-1] if times else None,
            "cover": _cover(members),
        })
    out = []
    for g, rows in groups.items():
        if rows:
            rows.sort(key=lambda r: (r["first"] or datetime.max, r["common"] or r["scientific"]))
            out.append((g, rows))
    return out


def build(items, s: dict, path: Path, tamil=None, loader=None, title: str = "") -> Path:
    """Write the trip report for these photos to `path` (an .html file) and return it."""
    if loader is None:
        from .rawfiles import load_preview as loader
    groups = species_rows(items, tamil)
    times = sorted(it.raw.taken for it in items if it.raw.taken)
    place = s.get("region_hint") or s.get("ebird_region_label") or ""
    when = ""
    if times:
        a, b = times[0], times[-1]
        when = a.strftime("%d %b %Y") + ("" if a.date() == b.date() else " - " + b.strftime("%d %b %Y"))
    n_species = sum(len(rows) for _g, rows in groups)
    review = sum(1 for it in items if it.decision.status == "review")
    title = title or f"{place or 'Trip'} {times[0].strftime('%b %Y') if times else ''}".strip()
    e = html.escape
    parts = [f"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)} - Vaanam trip report</title>
<style>
 body {{ margin:0; font-family: "Segoe UI", "Nirmala UI", system-ui, sans-serif; background:#eef4fa; color:#0d1722; }}
 header {{ background:#0b2a52; color:#f2f7fc; padding:28px 32px; }}
 header h1 {{ margin:0 0 6px; font-weight:300; font-size:30px; }}
 header p {{ margin:2px 0; color:#9fd3ff; }}
 main {{ padding: 20px 32px 40px; }}
 h2 {{ margin:28px 0 12px; font-weight:500; color:#0b2a52; }}
 .grid {{ display:grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap:16px; }}
 .card {{ background:#fff; border-radius:10px; overflow:hidden; box-shadow:0 1px 3px rgba(0,0,0,.12); }}
 .card img {{ width:100%; height:170px; object-fit:cover; display:block; background:#d4e0ec; }}
 .card .t {{ padding:10px 12px 12px; }}
 .en {{ font-weight:600; }} .ta {{ color:#1565b8; font-size:15px; }} .sci {{ font-style:italic; color:#5b6b7c; }}
 .meta {{ color:#5b6b7c; font-size:12px; margin-top:4px; }}
 table {{ border-collapse:collapse; width:100%; background:#fff; }}
 td, th {{ padding:6px 10px; border-bottom:1px solid #d7e3ef; text-align:left; font-size:14px; }}
 footer {{ color:#5b6b7c; font-size:12px; padding: 0 32px 24px; }}
</style></head><body>
<header><h1>{e(title)}</h1>
<p>{e(when)}{' &middot; ' + e(place) if place else ''}</p>
<p>{n_species} species &middot; {len(items)} photos{f' &middot; {review} still to review' if review else ''}</p></header><main>"""]
    for g, rows in groups:
        parts.append(f"<h2>{e(GROUP_TITLES[g])} ({len(rows)})</h2><div class='grid'>")
        for r in rows:
            b64 = _thumb_b64(r["cover"], 640, loader)
            img = f"<img src='data:image/jpeg;base64,{b64}' alt=''>" if b64 else "<img alt=''>"
            first = r["first"].strftime("%d %b %H:%M") if r["first"] else ""
            parts.append(
                f"<div class='card'>{img}<div class='t'><div class='en'>{e(r['common'] or r['scientific'])}</div>"
                + (f"<div class='ta'>{e(r['tamil'])}</div>" if r["tamil"] else "")
                + f"<div class='sci'>{e(r['scientific'])}</div>"
                f"<div class='meta'>{r['photos']} photo(s){' &middot; first ' + e(first) if first else ''}</div>"
                "</div></div>")
        parts.append("</div>")
    parts.append("<h2>Species list</h2><table><tr><th>#</th><th>English</th><th>Tamil</th><th>Scientific</th>"
                 "<th>Group</th><th>Photos</th></tr>")
    n = 0
    for g, rows in groups:
        for r in rows:
            n += 1
            parts.append(f"<tr><td>{n}</td><td>{e(r['common'])}</td><td>{e(r['tamil'])}</td>"
                         f"<td><i>{e(r['scientific'])}</i></td><td>{e(GROUP_TITLES[g])}</td><td>{r['photos']}</td></tr>")
    parts.append("</table></main>")
    parts.append(f"<footer>Made with Vaanam {e(__version__)} on {datetime.now():%d %b %Y} &middot; "
                 "&copy; 2026 Varun Marimuthu &middot; Tamil names from eBird / iNaturalist</footer></body></html>")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(parts), encoding="utf-8")
    return path
