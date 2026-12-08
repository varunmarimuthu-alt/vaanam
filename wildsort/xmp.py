# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Write species keywords into .xmp sidecars (Lightroom Classic, Capture One, Bridge,
darktable, digiKam...).

* Adds to dc:subject (flat keywords) and lr:hierarchicalSubject ("Wildlife|Birds|...").
* Merges into an existing sidecar - your edits, ratings and other keywords are kept.
* Creates IMG_1234.xmp (the Lightroom / Capture One naming) when there is none.
Note: for DNG files Lightroom reads metadata inside the DNG, not from a sidecar.
"""
from __future__ import annotations

import io
import xml.etree.ElementTree as ET
from pathlib import Path

NS = {
    "x": "adobe:ns:meta/",
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "dc": "http://purl.org/dc/elements/1.1/",
    "lr": "http://ns.adobe.com/lightroom/1.0/",
    "xmp": "http://ns.adobe.com/xap/1.0/",
    "photoshop": "http://ns.adobe.com/photoshop/1.0/",
    "crs": "http://ns.adobe.com/camera-raw-settings/1.0/",
    "xmpMM": "http://ns.adobe.com/xap/1.0/mm/",
    "stEvt": "http://ns.adobe.com/xap/1.0/sType/ResourceEvent#",
    "tiff": "http://ns.adobe.com/tiff/1.0/",
    "exif": "http://ns.adobe.com/exif/1.0/",
    "aux": "http://ns.adobe.com/exif/1.0/aux/",
    "Iptc4xmpCore": "http://iptc.org/std/Iptc4xmpCore/1.0/xmlns/",
    "Iptc4xmpExt": "http://iptc.org/std/Iptc4xmpExt/2008-02-29/",
}
for _p, _u in NS.items():
    ET.register_namespace(_p, _u)

R = "{%s}" % NS["rdf"]
EMPTY = (f'<x:xmpmeta xmlns:x="{NS["x"]}"><rdf:RDF xmlns:rdf="{NS["rdf"]}">'
         f'<rdf:Description rdf:about=""/></rdf:RDF></x:xmpmeta>')
HEADER = '<?xpacket begin="﻿" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
FOOTER = '\n<?xpacket end="w"?>\n'


def sidecar_for(raw: Path, existing: list[Path]) -> Path:
    """Existing .xmp sidecar if there is one (IMG_1.xmp preferred over IMG_1.NEF.xmp)."""
    xmps = [p for p in existing if p.suffix.lower() == ".xmp"]
    for p in xmps:
        if p.stem.lower() == raw.stem.lower():
            return p
    return xmps[0] if xmps else raw.with_suffix(".xmp")


def _register_file_namespaces(data: bytes) -> None:
    """Keep the prefixes the file already uses (unknown ones would become ns0, ns1...)."""
    try:
        for _ev, (prefix, uri) in ET.iterparse(io.BytesIO(data), events=("start-ns",)):
            if prefix and not prefix.startswith("ns"):
                try:
                    ET.register_namespace(prefix, uri)
                except ValueError:
                    pass
    except ET.ParseError:
        pass


def _bag(desc: ET.Element, tag: str) -> ET.Element:
    prop = desc.find(tag)
    if prop is None:
        prop = ET.SubElement(desc, tag)
    bag = prop.find(f"{R}Bag")
    if bag is None:
        bag = ET.SubElement(prop, f"{R}Bag")
    return bag


def _add(bag: ET.Element, values: list[str]) -> int:
    have = {(li.text or "").strip() for li in bag.findall(f"{R}li")}
    n = 0
    for v in values:
        if v and v not in have:
            ET.SubElement(bag, f"{R}li").text = v
            have.add(v)
            n += 1
    return n


def write_keywords(path: Path, flat: list[str], hierarchical: list[str], label: str = "") -> tuple[bool, bytes | None]:
    """Merge keywords into the sidecar at `path`.

    Returns (created, previous_bytes) so the change can be undone.
    """
    previous = path.read_bytes() if path.exists() else None
    data = previous if previous else EMPTY.encode()
    _register_file_namespaces(data)
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise ValueError(f"{path.name} is not valid XMP; left unchanged")
    rdf = root if root.tag == f"{R}RDF" else root.find(f".//{R}RDF")
    if rdf is None:
        raise ValueError(f"{path.name} has no RDF block; left unchanged")
    descs = rdf.findall(f"{R}Description")
    desc = next((d for d in descs if d.find("{%s}subject" % NS["dc"]) is not None), None)
    if desc is None:
        desc = descs[0] if descs else ET.SubElement(rdf, f"{R}Description", {f"{R}about": ""})
    _add(_bag(desc, "{%s}subject" % NS["dc"]), flat)
    if hierarchical:
        _add(_bag(desc, "{%s}hierarchicalSubject" % NS["lr"]), hierarchical)
    if label:
        attr = "{%s}Label" % NS["xmp"]
        child = desc.find(attr)
        if child is not None:
            child.text = label
        else:
            desc.set(attr, label)
    body = ET.tostring(root, encoding="unicode")
    tmp = path.with_name(path.name + ".wildsort.tmp")
    tmp.write_text(HEADER + body + FOOTER, encoding="utf-8")
    tmp.replace(path)
    return previous is None, previous


def keywords_for(decision, focus: str = "", best: bool = False, root: str = "Wildlife",
                 skip: set[str] = frozenset({"Rejects", "Sharp", "Culled"})) -> tuple[list[str], list[str]]:
    """Flat + hierarchical keywords for a sorting decision."""
    flat, hier = [], []
    if decision.status == "sorted" and decision.folder:
        parts = decision.folder.split("/")
        if parts[0] in ("Birds", "Mammals", "Other Nature"):
            chain = [root, *[p for p in parts if p not in skip]]
            if parts[0] in ("Birds", "Mammals") and len(chain) > 2:
                # species folder (any name format) -> "Common name" and "Scientific name" keywords
                from .categories import split_species_folder
                common, sci = split_species_folder(chain[-1])
                common, sci = common or decision.common, sci or decision.scientific
                chain[-1:] = [x for x in (common, sci) if x]
            elif decision.scientific and decision.scientific not in chain[-1]:
                chain.append(decision.scientific)
            flat += chain
            hier += ["|".join(chain[:i]) for i in range(2, len(chain) + 1)]
        else:
            flat.append(parts[-1])
            hier.append("|".join(parts))
    else:
        flat.append("Needs Review")
        hier.append("Vaanam|Needs Review")
    if focus:
        tag = {"keeper": "Sharp", "reject": "Culled"}.get(focus, focus)
        flat.append(f"Focus {tag}")
        hier.append(f"Vaanam|Focus|{tag}")
    if best:
        flat.append("Best of burst")
        hier.append("Vaanam|Best of burst")
    return flat, hier
