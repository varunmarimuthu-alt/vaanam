# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Species name book: makes sure every species folder carries BOTH the common and the scientific name.

Sources, all local (no internet needed): the eBird taxonomy cache (~11,000 birds, downloaded with the first
eBird checklist), every cached iNaturalist / eBird checklist (mammals, reptiles, amphibians and birds,
with regional common names) and your own CSV species list.

It also normalises names, so the same species always lands in the same folder whether the offline engine
("indian grey hornbill") or a cloud engine ("Indian Gray Hornbill") named it.
"""
from __future__ import annotations

import json
from pathlib import Path

from .settings import USER_DIR


def _norm_common(s: str) -> str:
    s = s.lower().replace("grey", "gray").replace("-", " ").replace("'", "")
    return " ".join(s.split())


class NameBook:
    def __init__(self):
        self.common_of: dict[str, str] = {}      # "ocyceros birostris" -> "Indian Grey Hornbill"
        self.sci_of: dict[str, str] = {}         # normalised common -> "Ocyceros birostris"
        self.sci_proper: dict[str, str] = {}     # lower sci -> properly cased sci

    def add(self, sci: str, common: str, prefer: bool = False) -> None:
        sci = " ".join((sci or "").split()[:2])
        if " " not in sci:
            return
        key = sci.lower()
        self.sci_proper.setdefault(key, sci[:1].upper() + sci[1:].lower())
        if common:
            if prefer or key not in self.common_of:
                self.common_of[key] = common.strip()
            self.sci_of.setdefault(_norm_common(common), self.sci_proper[key])

    def __len__(self):
        return len(self.sci_proper)

    def complete(self, common: str, sci: str) -> tuple[str, str]:
        """Fill in whichever name is missing; use the book's spelling when it knows the species."""
        common, sci = (common or "").strip(), " ".join((sci or "").split()[:2])
        if not sci and common:
            sci = self.sci_of.get(_norm_common(common), "")
        if sci:
            key = sci.lower()
            sci = self.sci_proper.get(key, sci[:1].upper() + sci[1:].lower())
            if key in self.common_of:
                common = self.common_of[key]
        return common, sci

    # ------------------------------------------------------------ loading
    @classmethod
    def load(cls, s: dict | None = None) -> "NameBook":
        book = cls()
        user = Path(USER_DIR)
        # 1. eBird taxonomy (official English names for all birds)
        try:
            d = json.loads((user / "ebird" / "taxonomy.json").read_text(encoding="utf-8"))
            for t in d.get("data", []):
                book.add(t.get("sciName", ""), t.get("comName", ""))
        except (OSError, ValueError, AttributeError):
            pass
        # 2. cached checklists (iNaturalist mammals/reptiles/amphibians, regional names)
        for p in sorted((user / "checklists").glob("*.json")) if (user / "checklists").is_dir() else []:
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                for row in d.get("species", []):
                    book.add(row[0], row[1])
            except (OSError, ValueError, IndexError, TypeError):
                continue
        # 3. your own CSV list wins: its common names are your naming
        if s and s.get("species_filter_file"):
            from .location import manual_checklist
            c = manual_checklist(s["species_filter_file"])
            if c is not None:
                for sci, common, _cat in c.species.values():
                    book.add(sci, common, prefer=bool(common))
        return book


_book: NameBook | None = None


def get(s: dict | None = None) -> NameBook:
    """The process-wide name book (loaded on first use)."""
    global _book
    if _book is None:
        _book = NameBook.load(s)
    return _book


def reload(s: dict | None = None) -> NameBook:
    """Re-read the sources (after new checklists were downloaded)."""
    global _book
    _book = NameBook.load(s)
    return _book
