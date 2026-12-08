# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Categories, folder layout and the rules that turn a prediction into a destination.

Every engine (offline or cloud) produces a `Prediction`; `decide()` is shared,
so routing behaves the same whichever engine made the call.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# category -> folder (relative to the output root)
FOLDERS = {
    "bird": "Birds",
    "mammal": "Mammals",
    "reptile": "Other Nature/Reptiles & Amphibians",
    "amphibian": "Other Nature/Reptiles & Amphibians",
    "fish": "Other Nature/Fish",
    "insect": "Other Nature/Insects & Spiders",
    "invertebrate": "Other Nature/Insects & Spiders",
    "plant": "Other Nature/Flowers & Plants",
    "fungi": "Other Nature/Fungi",
    "other_life": "Other Nature/Other",
    "person": "Not Wildlife/People",
    "landscape": "Not Wildlife/Landscapes",
    "tree": "Not Wildlife/Trees",
    "non_wildlife": "Not Wildlife/Other",
}
REVIEW_FOLDER = "_Needs_Review"            # leading underscore: sorts to the top in Explorer / Finder
UNREADABLE_FOLDER = "_Needs_Review/_Unreadable"
UNCLEAR_FOLDER = "_Unclear and rejects"     # no clear animal: only a wing / tail, cut off at the edge, a speck
OLD_REVIEW_FOLDERS = {"Needs Review"}       # name used by 0.1-0.6
LOG_FOLDER = "_Vaanam logs"
OLD_LOG_FOLDERS = ("_Vanam logs", "_WildSort logs")   # earlier app names (undo still finds those runs)
OUTPUT_FOLDER_NAMES = {"Vaanam Sorted", "Vanam Sorted", "WildSort Sorted"}   # never scanned as photos to sort
TOP_LEVEL_FOLDERS = {"Birds", "Mammals", "Other Nature", "Not Wildlife", REVIEW_FOLDER, UNCLEAR_FOLDER, LOG_FOLDER,
                     *OLD_LOG_FOLDERS, *OLD_REVIEW_FOLDERS}

LIVING = {"bird", "mammal", "reptile", "amphibian", "fish", "insect", "invertebrate",
          "plant", "fungi", "other_life"}
NOT_WILDLIFE = {"person", "landscape", "tree", "non_wildlife"}
ALL_CATEGORIES = LIVING | NOT_WILDLIFE

# taxonomic class -> category (covers both older and newer GBIF-style class names)
_CLASS_MAP = {
    "aves": "bird", "mammalia": "mammal",
    "reptilia": "reptile", "squamata": "reptile", "testudines": "reptile", "crocodylia": "reptile",
    "amphibia": "amphibian",
    "actinopterygii": "fish", "chondrichthyes": "fish", "elasmobranchii": "fish",
    "sarcopterygii": "fish", "petromyzonti": "fish", "myxini": "fish", "holocephali": "fish",
    "insecta": "insect", "arachnida": "invertebrate", "chilopoda": "invertebrate",
    "diplopoda": "invertebrate", "malacostraca": "invertebrate", "gastropoda": "invertebrate",
    "bivalvia": "invertebrate", "cephalopoda": "invertebrate", "clitellata": "invertebrate",
    "collembola": "invertebrate",
}


def category_from_taxonomy(kingdom: str = "", klass: str = "", species: str = "") -> str:
    if species.strip().lower() in {"homo sapiens", "homo sapiens sapiens"}:
        return "person"
    k = (kingdom or "").strip().lower()
    c = (klass or "").strip().lower()
    if c in _CLASS_MAP:
        return _CLASS_MAP[c]
    if k == "plantae":
        return "plant"
    if k == "fungi":
        return "fungi"
    if k == "animalia":
        return "invertebrate" if c else "other_life"
    return "other_life"


@dataclass
class Taxon:
    scientific: str
    common: str = ""
    category: str = "other_life"
    score: float = 0.0


@dataclass
class Prediction:
    """What an engine saw. `scene` = category -> probability; `taxa` = best species first."""
    scene: dict[str, float] = field(default_factory=dict)
    taxa: list[Taxon] = field(default_factory=list)
    engine: str = ""
    error: str = ""
    note: str = ""
    boxes: list = field(default_factory=list)   # detector.Box list (MegaDetector), if run
    detector_ran: bool = False                  # True when MegaDetector looked at this photo


@dataclass
class Decision:
    folder: str               # relative destination folder
    status: str               # sorted | review | unclear | unreadable
    category: str = ""
    common: str = ""
    scientific: str = ""
    confidence: float = 0.0
    reason: str = ""
    engine: str = ""
    guesses: list = field(default_factory=list)   # top 3: (common, scientific, score, category)

    @property
    def label(self) -> str:
        if self.common and self.scientific:
            return f"{self.common} ({self.scientific})"
        return self.common or self.scientific or self.category


_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def safe_folder_name(name: str) -> str:
    """Make a name valid on Windows, macOS and Linux."""
    name = _BAD_CHARS.sub("", name)
    name = re.sub(r"\s+", " ", name).strip().rstrip(". ")
    if name.upper() in _RESERVED:
        name = f"_{name}"
    return name[:120] or "Unknown"


def _title(s: str) -> str:
    return " ".join(w[:1].upper() + w[1:] for w in s.split()) if s else s


FOLDER_FORMATS = {
    "common_sci": "Indian Grey Hornbill (Ocyceros birostris)",
    "sci_common": "Ocyceros birostris (Indian Grey Hornbill)",
    "common_dash_sci": "Indian Grey Hornbill - Ocyceros birostris",
    "sci": "Ocyceros birostris",
}


def species_folder(t: Taxon, fmt: str = "common_sci") -> str:
    """Species folder name; always both names when both are known."""
    sci = " ".join(t.scientific.split()[:2])
    if sci:
        sci = sci[:1].upper() + sci[1:].lower()
    common = _title(t.common.strip())
    if common and sci:
        name = {"sci_common": f"{sci} ({common})", "common_dash_sci": f"{common} - {sci}",
                "sci": sci}.get(fmt, f"{common} ({sci})")
    else:
        name = common or sci
    return safe_folder_name(name)


def split_species_folder(leaf: str) -> tuple[str, str]:
    """Folder name -> (common, scientific), for any of the formats."""
    leaf = leaf.strip()
    if leaf.endswith(")") and " (" in leaf:
        a, b = leaf[:-1].split(" (", 1)
    elif " - " in leaf:
        a, b = leaf.split(" - ", 1)
    else:
        parts = leaf.split()
        if len(parts) == 2 and parts[0][:1].isupper() and parts[1].islower():
            return "", leaf
        return leaf, ""
    a_sci = len(a.split()) == 2 and a.split()[1].islower() and a.split()[0][:1].isupper()
    b_sci = len(b.split()) == 2 and b.split()[1].islower() and b.split()[0][:1].isupper()
    if a_sci and not b_sci:
        return b, a
    return a, b


def decide(pred: Prediction, s: dict) -> Decision:
    sp_thr = float(s.get("species_threshold", 0.5))
    md_thr = float(s.get("md_threshold", 0.3))
    cat_thr = float(s.get("category_threshold", 0.55))
    ovr_thr = float(s.get("override_threshold", 0.75))
    species_groups = set(s.get("species_level_groups", ["bird", "mammal"]))

    if pred.error:
        return Decision(UNREADABLE_FOLDER, "unreadable", reason=pred.error, engine=pred.engine)

    scene_cat, scene_p = ("", 0.0)
    if pred.scene:
        scene_cat, scene_p = max(pred.scene.items(), key=lambda kv: kv[1])
    top = pred.taxa[0] if pred.taxa else None

    def review(reason: str, cat: str = "", conf: float = 0.0, t: Taxon | None = None) -> Decision:
        return Decision(REVIEW_FOLDER, "review", cat, t.common if t else "", t.scientific if t else "",
                        conf, reason, pred.engine)

    def file_living(cat: str, conf: float, why: str) -> Decision:
        # species-level groups (birds, mammals by default) need a confident species
        if cat in species_groups:
            if top and top.category == cat and top.score >= sp_thr:
                fmt = s.get("species_folder_format", "common_sci")
                return Decision(f"{FOLDERS[cat]}/{species_folder(top, fmt)}", "sorted", cat, top.common,
                                top.scientific, top.score, why, pred.engine)
            if top and top.category == cat:
                return review(f"{cat} likely, species unsure ({top.score:.0%})", cat, top.score, top)
            return review(f"{cat} likely, no matching species", cat, conf, top)
        t = top if top and top.category == cat else None
        return Decision(FOLDERS[cat], "sorted", cat, t.common if t else "", t.scientific if t else "",
                        conf, why, pred.engine)

    # 1. a strong species match wins, even if the scene guess said "landscape" (small bird in a big scene)
    if top and top.category in LIVING and top.score >= ovr_thr:
        return file_living(top.category, top.score, "species match")
    if top and top.category == "person" and top.score >= ovr_thr:
        return Decision(FOLDERS["person"], "sorted", "person", confidence=top.score,
                        reason="person detected", engine=pred.engine)

    # MegaDetector evidence
    animal_seen = any(b.kind == "animal" and b.conf >= md_thr for b in pred.boxes)
    confident_animal = (scene_cat in LIVING and scene_p >= cat_thr) or \
        bool(top and top.category in LIVING and top.score >= sp_thr)
    if s.get("md_empty_to_landscapes", False) and pred.detector_ran and not confident_animal and not any(
            b.conf >= md_thr for b in pred.boxes) and scene_cat not in ("insect", "invertebrate", "plant", "fungi"):
        # optional strict rule: nothing detected at all -> Landscapes (small insects / flowers are exempt,
        # because MegaDetector is not trained on them)
        return Decision(FOLDERS["landscape"], "sorted", "landscape", confidence=scene_p,
                        reason="no animal, person or vehicle detected", engine=pred.engine)
    person_p = max((b.conf for b in pred.boxes if b.kind == "person"), default=0.0)
    vehicle_p = max((b.conf for b in pred.boxes if b.kind == "vehicle"), default=0.0)
    if not animal_seen and person_p >= 0.7 and scene_cat not in LIVING - {"plant", "fungi"}:
        return Decision(FOLDERS["person"], "sorted", "person", confidence=person_p,
                        reason="person detected", engine=pred.engine)

    # 2. the scene says living thing
    if scene_cat in LIVING:
        if top and top.category == scene_cat and top.score >= sp_thr:
            return file_living(scene_cat, max(scene_p, top.score), "scene + species agree")
        if scene_p >= cat_thr:
            return file_living(scene_cat, scene_p, "scene")
        return review(f"looks like {scene_cat} ({scene_p:.0%}), not sure", scene_cat, scene_p, top)

    # 3. the scene says not wildlife
    if scene_cat in NOT_WILDLIFE:
        if animal_seen:  # e.g. a small bird in a big landscape: never file it as "not wildlife"
            if top and top.category in LIVING and top.score >= sp_thr:
                return file_living(top.category, top.score, "animal detected + species match")
            return review("animal detected but not identified", top.category if top else "",
                          top.score if top else 0.0, top)
        if vehicle_p >= 0.7 and scene_cat != "person":
            return Decision(FOLDERS["non_wildlife"], "sorted", "non_wildlife", confidence=vehicle_p,
                            reason="vehicle detected", engine=pred.engine)
        if scene_p >= cat_thr:
            return Decision(FOLDERS[scene_cat], "sorted", scene_cat, confidence=scene_p,
                            reason="scene", engine=pred.engine)
        return review(f"looks like {scene_cat} ({scene_p:.0%}), not sure", scene_cat, scene_p, top)

    # 4. no scene info (cloud engines that returned only a species, etc.)
    if top and top.category in LIVING and top.score >= sp_thr:
        return file_living(top.category, top.score, "species match")
    return review("nothing confident", top.category if top else "", top.score if top else 0.0, top)
