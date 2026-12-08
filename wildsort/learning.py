# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Learning from your corrections.

When you finalise a shoot, every photo whose species you changed is written to a corrections log
(user_data/learning/corrections.jsonl, plus a readable CSV next to the sorted photos). Vaanam then uses
what it learned on the next shoots:

* a mix-up you corrected at least twice (the AI said A, you said B) is applied automatically when the AI
  says A and B is among its guesses - the photo is filed as B, with the reason shown;
* a species you often corrected away from is no longer trusted at moderate confidence: those photos go to
  _Needs_Review so you see them.

Nothing leaves your computer. Delete the folder to forget everything. (c) 2026 Varun Marimuthu."""
from __future__ import annotations

import csv
import json
from collections import Counter
from dataclasses import replace
from datetime import datetime
from pathlib import Path

from .settings import USER_DIR

DIR = USER_DIR / "learning"
SWAP_AFTER = 2           # the same mix-up corrected this many times -> applied automatically
DISTRUST_AFTER = 3       # a species corrected away from this many times ...
DISTRUST_BELOW = 0.9     # ... is only trusted above this confidence


def _key(sci: str, common: str = "") -> str:
    return " ".join((sci or common or "").lower().split()[:2]) if sci else (common or "").lower().strip()


def species_of(decision) -> tuple[str, str]:
    """(common, scientific) of a decision, or ("", "") if it is not a species."""
    if decision is None or decision.status != "sorted" or not (decision.scientific or decision.common):
        return "", ""
    return decision.common, decision.scientific


class Learner:
    def __init__(self, folder: Path | None = None):
        self.dir = Path(folder) if folder else DIR
        self.path = self.dir / "corrections.jsonl"
        self._rules: dict[str, Counter] | None = None
        self._confirmed: Counter | None = None

    # ------------------------------------------------------------------ recording
    def corrections(self, items) -> list[dict]:
        """What you changed: photos where the AI's answer and your final answer differ."""
        out = []
        for it in items:
            ai = getattr(it, "ai", None)
            final = it.decision
            if ai is None:
                continue
            a_c, a_s = species_of(ai)
            f_c, f_s = species_of(final)
            ai_where = ai.folder.split("/")[0] if ai.folder else ai.status
            fin_where = final.folder.split("/")[0] if final.folder else final.status
            if (a_s or a_c) and (f_s or f_c):
                if _key(a_s, a_c) == _key(f_s, f_c):
                    continue
                kind = "species"
            elif (a_s or a_c) and not (f_s or f_c):
                kind = "not this species"
            elif not (a_s or a_c) and (f_s or f_c):
                kind = "identified by you"
            else:
                if ai_where == fin_where:
                    continue
                kind = "moved"
            out.append({
                "time": datetime.now().isoformat(timespec="seconds"), "file": it.raw.path.name,
                "kind": kind, "ai_common": a_c, "ai_scientific": a_s, "ai_folder": ai.folder,
                "ai_confidence": round(float(ai.confidence or 0), 3), "ai_engine": ai.engine,
                "ai_guesses": [list(g[:2]) for g in (ai.guesses or [])[:3]],
                "you_common": f_c, "you_scientific": f_s, "you_folder": final.folder,
            })
        return out

    def record(self, items, output_dir: Path | None = None, region: str = "") -> tuple[int, int]:
        """Save the corrections of a finalised shoot. Returns (corrections, AI answers you kept)."""
        rows = self.corrections(items)
        kept = sum(1 for it in items if getattr(it, "ai", None) is not None and species_of(it.ai)[1]
                   and _key(species_of(it.ai)[1]) == _key(species_of(it.decision)[1]))
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps({**r, "region": region}, ensure_ascii=False) + "\n")
        stats = self.dir / "confirmed.json"
        try:
            conf = Counter(json.loads(stats.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            conf = Counter()
        for it in items:
            a = species_of(getattr(it, "ai", None))[1]
            if a and _key(a) == _key(species_of(it.decision)[1]):
                conf[_key(a)] += 1
        stats.write_text(json.dumps(conf), encoding="utf-8")
        if output_dir is not None and rows:
            try:
                from .categories import LOG_FOLDER
                log_dir = Path(output_dir) / LOG_FOLDER
                log_dir.mkdir(parents=True, exist_ok=True)
                p = log_dir / f"Vaanam corrections {datetime.now():%Y-%m-%d %H-%M}.csv"
                with open(p, "w", newline="", encoding="utf-8-sig") as f:
                    w = csv.writer(f)
                    w.writerow(["file", "what changed", "AI said", "AI confidence", "you said", "folder"])
                    for r in rows:
                        w.writerow([r["file"], r["kind"], r["ai_common"] or r["ai_scientific"] or r["ai_folder"],
                                    f"{r['ai_confidence']:.0%}", r["you_common"] or r["you_scientific"] or
                                    r["you_folder"], r["you_folder"]])
            except OSError:
                pass
        self._rules = None
        return len(rows), kept

    # ------------------------------------------------------------------ reading
    def entries(self) -> list[dict]:
        out = []
        try:
            with open(self.path, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        try:
                            out.append(json.loads(line))
                        except ValueError:
                            pass
        except OSError:
            pass
        return out

    def rules(self) -> dict[str, Counter]:
        """AI species -> Counter(what you corrected it to; "" = not this species at all)."""
        if self._rules is None:
            r: dict[str, Counter] = {}
            for e in self.entries():
                a = _key(e.get("ai_scientific", ""), e.get("ai_common", ""))
                if not a:
                    continue
                b = _key(e.get("you_scientific", ""), e.get("you_common", ""))
                r.setdefault(a, Counter())[b] += 1
            self._rules = r
        return self._rules

    def summary(self) -> list[tuple[str, str, int]]:
        """(AI said, you said, times) - the mix-ups, most frequent first."""
        names: dict[str, str] = {}
        for e in self.entries():
            for k, c in (("ai_scientific", "ai_common"), ("you_scientific", "you_common")):
                key = _key(e.get(k, ""), e.get(c, ""))
                if key and e.get(c):
                    names[key] = f"{e[c]} ({e.get(k, '')})" if e.get(k) else e[c]
        rows = []
        for a, cnt in self.rules().items():
            for b, n in cnt.items():
                rows.append((names.get(a, a), names.get(b, b) if b else "(not this species)", n))
        rows.sort(key=lambda r: -r[2])
        return rows

    # ------------------------------------------------------------------ applying
    def adjust(self, decision, folder_for=None):
        """Apply what was learned to one new AI decision. Returns the (possibly changed) decision."""
        if decision is None or decision.status != "sorted" or not (decision.scientific or decision.common):
            return decision
        rules = self.rules()
        a = _key(decision.scientific, decision.common)
        cnt = rules.get(a)
        if not cnt:
            return decision
        for b, n in cnt.most_common():
            if not b or n < SWAP_AFTER:
                continue
            for g in decision.guesses or []:
                common, sci = g[0], g[1]
                if _key(sci, common) == b and folder_for is not None:
                    return replace(decision, folder=folder_for(g), common=common, scientific=sci,
                                   reason=f"learned from your corrections: {decision.common or decision.scientific}"
                                          f" was {n}x really {common or sci}")
        wrong = sum(cnt.values())
        if wrong >= DISTRUST_AFTER and decision.confidence < DISTRUST_BELOW:
            from .categories import REVIEW_FOLDER
            return replace(decision, folder=REVIEW_FOLDER, status="review",
                           reason=f"you corrected {decision.common or decision.scientific} {wrong}x before - please check")
        return decision
