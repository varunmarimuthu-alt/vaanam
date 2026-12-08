# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Tamil names (தமிழ் பெயர்கள்) for the birds and mammals in a shoot - shown in the app only.

Folder names, keywords and exports stay English + scientific. Names come from published sources, never
guessed: the eBird taxonomy in Tamil (when an eBird key is set) and iNaturalist's Tamil common names.
Only text actually written in Tamil script is accepted. Results are cached in user_data/names/tamil.json,
so each species is looked up once; species without a Tamil name are remembered too ("" = none found).
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from datetime import date
from pathlib import Path

from .settings import USER_DIR

TAMIL = re.compile("[஀-௿]")
CACHE = USER_DIR / "names" / "tamil.json"
EBIRD_URL = "https://api.ebird.org/v2/ref/taxonomy/ebird"
WIKIDATA_URL = "https://query.wikidata.org/sparql"
SOURCES_VERSION = 2      # 0.19: Wikidata + every iNaturalist Tamil name; "none found" from older versions is retried
INAT_URL = "https://api.inaturalist.org/v1/taxa"
USER_AGENT = "Vaanam (wildlife photo sorter)"
_lock = threading.Lock()


def is_tamil(text: str) -> bool:
    return bool(text) and bool(TAMIL.search(text))


class TamilNames:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else CACHE
        self.names: dict[str, str] = {}
        self.meta: dict = {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.names = {k: v for k, v in data.get("names", {}).items() if isinstance(v, str)}
            self.meta = data.get("meta", {})
        except (OSError, ValueError):
            pass
        if int(self.meta.get("sources", 1) or 1) < SOURCES_VERSION:
            # older versions asked fewer sources: forget their "no Tamil name" answers and ask again
            self.names = {k: v for k, v in self.names.items() if v}
            self.meta["sources"] = SOURCES_VERSION

    def get(self, scientific: str) -> str:
        return self.names.get((scientific or "").strip().lower(), "")

    def missing(self, scientifics) -> list[str]:
        return sorted({s.strip() for s in scientifics if s and s.strip().lower() not in self.names})

    def save(self) -> None:
        with _lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"meta": self.meta, "names": self.names}, ensure_ascii=False, indent=0),
                           encoding="utf-8")
            os.replace(tmp, self.path)

    # ------------------------------------------------------------------ sources
    def _ebird(self, key: str, session, log) -> None:
        """The whole eBird taxonomy in Tamil (one request; refreshed every 90 days)."""
        last = self.meta.get("ebird_ta", "")
        if last and (date.today() - date.fromisoformat(last)).days < 90:
            return
        r = session.get(EBIRD_URL, params={"fmt": "json", "locale": "ta", "cat": "species"},
                        headers={"X-eBirdApiToken": key}, timeout=60)
        r.raise_for_status()
        added = 0
        for row in r.json():
            sci, name = (row.get("sciName") or "").strip().lower(), (row.get("comName") or "").strip()
            if sci and is_tamil(name):
                self.names[sci] = name
                added += 1
        self.meta["ebird_ta"] = date.today().isoformat()
        log(f"Tamil names: {added} bird names from eBird.")

    def _wikidata(self, scientifics, session) -> dict[str, str]:
        """Tamil labels of the taxa on Wikidata (Tamil Wikipedia has most Indian birds and mammals)."""
        out: dict[str, str] = {}
        for i in range(0, len(scientifics), 40):
            chunk = [s for s in scientifics[i:i + 40] if '"' not in s and "\\" not in s]
            if not chunk:
                continue
            values = " ".join(f'"{s}"' for s in chunk)
            query = ("SELECT ?n ?l WHERE { VALUES ?n { " + values + " } ?i wdt:P225 ?n . "
                     "?i rdfs:label ?l . FILTER(LANG(?l) = \"ta\") }")
            r = session.get(WIKIDATA_URL, params={"query": query, "format": "json"},
                            headers={"Accept": "application/sparql-results+json"}, timeout=60)
            r.raise_for_status()
            for b in (r.json().get("results") or {}).get("bindings") or []:
                sci = ((b.get("n") or {}).get("value") or "").strip().lower()
                name = ((b.get("l") or {}).get("value") or "").strip()
                if sci and is_tamil(name) and sci not in out:
                    out[sci] = name
        return out

    def _inat(self, scientific: str, session) -> str:
        r = session.get(INAT_URL, params={"q": scientific, "rank": "species,subspecies", "locale": "ta",
                                          "per_page": 5, "is_active": "true", "all_names": "true"}, timeout=30)
        if r.status_code == 429:
            time.sleep(3)
            return None
        r.raise_for_status()
        for t in r.json().get("results") or []:
            if (t.get("name") or "").strip().lower() == scientific.lower():
                name = (t.get("preferred_common_name") or "").strip()
                if is_tamil(name):
                    return name
                for n in t.get("names") or []:          # every name iNaturalist has, in any lexicon
                    if ((n.get("lexicon") or "").lower() == "tamil" or (n.get("locale") or "") == "ta") \
                            and is_tamil(n.get("name") or ""):
                        return n["name"].strip()
                return ""
        return ""

    def fetch(self, scientifics, ebird_key: str = "", log=lambda m: None, session=None) -> int:
        """Look up the species not in the cache yet. Returns how many new Tamil names were found."""
        todo = self.missing(scientifics)
        if not todo:
            return 0
        if session is None:
            import requests
            session = requests.Session()
            session.headers["User-Agent"] = USER_AGENT
        before = sum(1 for v in self.names.values() if v)
        if ebird_key:
            try:
                self._ebird(ebird_key, session, log)
            except Exception as e:   # a lookup problem never matters for sorting
                log(f"Tamil names from eBird not available ({e}).")
        left = self.missing(todo)
        if left:
            try:
                found = self._wikidata(left, session)
                self.names.update(found)
                if found:
                    log(f"Tamil names: {len(found)} from Wikidata.")
            except Exception as e:
                log(f"Tamil names from Wikidata not available ({e}).")
        for sci in self.missing(todo):
            try:
                name = self._inat(sci, session)
            except Exception:
                break             # offline: try again next time
            if name is None:      # rate limited: try again next time
                break
            self.names[sci.lower()] = name
            time.sleep(1.0)       # iNaturalist asks for about one request per second
        self.save()
        return sum(1 for v in self.names.values() if v) - before


_shared: TamilNames | None = None


def shared() -> TamilNames:
    global _shared
    if _shared is None:
        _shared = TamilNames()
    return _shared
