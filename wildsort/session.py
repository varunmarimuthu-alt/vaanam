# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Bits of the window's behaviour that need no Qt (so they are tested on their own): the edit history for
Ctrl+Z and the progress clock (speed and time left)."""
from __future__ import annotations

import copy
import time


class EditHistory:
    """Every correction you make (rename, guess accepted, drag to a folder, flag) can be taken back with
    Ctrl+Z, newest first. Keeps the last `limit` edits."""

    def __init__(self, limit: int = 100):
        self.limit = limit
        self._stack: list[tuple[str, list]] = []

    def __len__(self) -> int:
        return len(self._stack)

    def push(self, items, label: str) -> None:
        items = list(items)
        if not items:
            return
        snap = [(it, copy.deepcopy(it.decision), it.focus, it.best) for it in items]
        self._stack.append((label, snap))
        del self._stack[:-self.limit]

    def undo(self):
        """Put the last edited photos back as they were. Returns (photos, label) or ([], "")."""
        if not self._stack:
            return [], ""
        label, snap = self._stack.pop()
        for it, decision, focus, best in snap:
            it.decision, it.focus, it.best = decision, focus, best
        return [s[0] for s in snap], label

    def clear(self) -> None:
        self._stack.clear()


class ProgressClock:
    """Speed (photos per second, smoothed) and time left for the status line."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.reset()

    def reset(self) -> None:
        self.started: float | None = None     # when the whole operation started (for "elapsed")
        self.now: float = 0.0
        self.t0: float | None = None
        self.last: tuple[float, int] | None = None     # (time, done)
        self.rate = 0.0
        self.stage = ""

    def update(self, done: int, total: int, stage: str = "") -> None:
        now = self.clock()
        self.now = now
        if self.started is None:
            self.started = now
        if stage != self.stage:      # a new stage (grouping, identifying, copying) has its own speed
            self.stage, self.t0, self.last, self.rate = stage, now, (now, done), 0.0
            return
        if self.last is None:
            self.t0, self.last = now, (now, done)
            return
        t_prev, d_prev = self.last
        dt, dd = now - t_prev, done - d_prev
        if dt >= 0.5 and dd >= 0:
            inst = dd / dt
            self.rate = inst if self.rate <= 0 else 0.7 * self.rate + 0.3 * inst
            self.last = (now, done)

    def eta_seconds(self, done: int, total: int) -> float | None:
        if self.rate <= 0 or total <= 0 or done >= total:
            return None
        return (total - done) / self.rate

    def touch(self) -> None:
        """The clock moves on between progress messages (for the elapsed time)."""
        if self.started is not None:
            self.now = self.clock()

    def elapsed(self) -> float:
        return 0.0 if self.started is None else max(0.0, self.now - self.started)

    def text(self, done: int, total: int) -> str:
        """'128 / 249 · elapsed 3 min 12 s · about 2 min left · 7.7 photos/s'"""
        parts = [f"{done:,} / {total:,}"] if total else []
        if self.started is not None:
            parts.append("elapsed " + fmt_duration(self.elapsed()))
        eta = self.eta_seconds(done, total)
        parts.append(("about " + fmt_duration(eta) + " left") if eta is not None else "time left: working it out")
        if self.rate > 0:
            parts.append(f"{self.rate:.1f} photos/s" if self.rate >= 1 else f"{1 / self.rate:.1f} s/photo")
        return "  ·  ".join(parts)


def fmt_duration(sec: float) -> str:
    sec = int(round(sec))
    if sec < 60:
        return f"{max(sec, 1)} s"
    if sec < 3600:
        return f"{sec // 60} min {sec % 60:02d} s" if sec < 600 else f"{round(sec / 60)} min"
    return f"{sec // 3600} h {(sec % 3600) // 60:02d} min"


def stage_of(msg: str) -> str:
    """A short stage name from a progress message ("Identifying 120/2751 ..." -> "Identifying")."""
    m = (msg or "").strip()
    for word in ("Grouping", "Reading", "Detecting", "Identifying", "Checking focus", "Cloud", "Copying",
                 "Moving", "Writing", "Tagging", "Re-identifying"):
        if m.lower().startswith(word.lower()):
            return word
    return m.split(" ")[0] if m else ""


# ---------------------------------------------------------------- folder explorer

def folder_tree(items, base=lambda f: f) -> dict[str, list]:
    """Every folder (and each of its parents) -> the photos inside it (subfolders included)."""
    tree: dict[str, list] = {"": []}
    for it in items:
        d = it.decision
        if d.status == "pending" or not d.folder:
            continue
        parts = [p for p in base(d.folder).split("/") if p]
        tree[""].append(it)
        for i in range(1, len(parts) + 1):
            tree.setdefault("/".join(parts[:i]), []).append(it)
    return tree


LEAF_TOPS = ("_Needs_Review", "_Unclear and rejects")


def children(tree: dict, path: str) -> list[str]:
    """The folders directly inside `path`, in a sensible order (review and unclear first, then A-Z)."""
    depth = 0 if not path else path.count("/") + 1
    kids = {k for k in tree if k and k.count("/") == depth and (not path or k.startswith(path + "/"))}
    return sorted(kids, key=lambda k: (not k.startswith("_"), k.lower()))


def is_leaf(tree: dict, path: str) -> bool:
    """A folder whose photos are shown (a species, or review / unclear) - not one of groups to open."""
    if not path:
        return False
    if path.split("/")[0] in LEAF_TOPS:
        return True
    return not children(tree, path)


class NavHistory:
    """Back / forward through the folders, like a file explorer."""

    def __init__(self):
        self.back: list = []
        self.fwd: list = []
        self.current = None

    def go(self, path) -> None:
        if path == self.current:
            return
        if self.current is not None:
            self.back.append(self.current)
        self.fwd.clear()
        self.current = path

    def go_back(self):
        if not self.back:
            return None
        self.fwd.append(self.current)
        self.current = self.back.pop()
        return self.current

    def go_forward(self):
        if not self.fwd:
            return None
        self.back.append(self.current)
        self.current = self.fwd.pop()
        return self.current

    @staticmethod
    def up(path):
        if not path:
            return None
        return path.rsplit("/", 1)[0] if "/" in path else ""


def folder_alternatives(items, n: int = 3, extra=()) -> list[tuple]:
    """The other species the AI considered for these photos, best first: [(common, scientific, share, category)].
    `extra` adds more guesses (e.g. from asking the AI again)."""
    cur = {(it.decision.scientific or it.decision.common).lower() for it in items
           if it.decision.scientific or it.decision.common}
    score: dict[str, float] = {}
    info: dict[str, tuple] = {}
    guesses = [g for it in items for g in (it.decision.guesses or [])]
    for it in items:
        ai = getattr(it, "ai", None)
        if ai is not None and ai is not it.decision and ai.guesses != it.decision.guesses:
            guesses += list(ai.guesses or [])
    guesses += list(extra)
    for g in guesses:
        common, sci, sc = g[0], g[1], float(g[2] or 0)
        cat = g[3] if len(g) > 3 else ""
        key = (sci or common or "").lower()
        if not key or key in cur:
            continue
        score[key] = score.get(key, 0.0) + sc
        if key not in info or (common and not info[key][0]):
            info[key] = (common, sci, cat)
    total = sum(score.values()) or 1.0
    best = sorted(score, key=lambda k: -score[k])[:n]
    return [(info[k][0], info[k][1], score[k] / total, info[k][2]) for k in best]


def shot_counts(items) -> tuple[int, int, int]:
    """(photos, bursts, single shots) - a burst is two or more frames shot in a row."""
    bursts = {it.burst for it in items if getattr(it, "burst", 0)}
    singles = sum(1 for it in items if not getattr(it, "burst", 0))
    return len(items), len(bursts), singles


def shot_summary(items) -> str:
    """'24 photos: 3 bursts + 2 single shots' - plain words, for the folder cards and headers."""
    n, b, s = shot_counts(items)
    photos = f"{n} photo" + ("s" if n != 1 else "")
    parts = []
    if b:
        parts.append(f"{b} burst" + ("s" if b != 1 else ""))
    if s:
        parts.append(f"{s} single shot" + ("s" if s != 1 else ""))
    return photos + (": " + " + ".join(parts) if parts and (b or s != n) else "")
