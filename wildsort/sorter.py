# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""The sorting pipeline.

plan():   scan -> capture time + GPS -> species checklists -> bursts -> keyframes
          -> MegaDetector + recognition (keyframes only) -> burst labels -> focus culling
apply():  write .xmp keywords and/or move files, logging every change so undo() can reverse it.
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import threading
import time
from collections import Counter
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

import numpy as np

from . import __version__, rawfiles, sharpness, xmp
from . import names as namebook
from .categories import (FOLDERS, LOG_FOLDER, OLD_LOG_FOLDERS, OLD_REVIEW_FOLDERS, REVIEW_FOLDER, TOP_LEVEL_FOLDERS,
                         UNCLEAR_FOLDER, Decision, Prediction, decide, safe_folder_name)
from .engines.base import Job


FOCUS_DIR_NAMES = {"Rejects", "Sharp", "Culled"}   # older and current names, recognised everywhere


def cull_uses_folders(s: dict) -> bool:
    """Sharp / Culled subfolders only when the focus check is switched on (Settings)."""
    return bool(s.get("culling", False)) and \
        s.get("cull_mode", "subfolders") in ("subfolders", "subfolder")   # "subfolder" = 0.2-0.5 setting


def focus_dir_names(s: dict) -> set[str]:
    return FOCUS_DIR_NAMES | {s.get("cull_sharp_folder", "Sharp"), s.get("cull_reject_folder", "Culled")}


def base_folder(folder: str, s: dict | None = None) -> str:
    """'Birds/Tiger (Panthera tigris)/Culled' -> 'Birds/Tiger (Panthera tigris)'."""
    names = focus_dir_names(s or {})
    parts = folder.split("/")
    while len(parts) > 1 and parts[-1] in names:
        parts.pop()
    return "/".join(parts)


def with_focus(folder: str, focus: str, s: dict) -> str:
    """Species folder + Sharp / Culled subfolder when focus culling sorts into subfolders."""
    base = base_folder(folder, s)
    if not cull_uses_folders(s) or focus not in ("keeper", "reject"):
        return base
    sub = s.get("cull_sharp_folder", "Sharp") if focus == "keeper" else s.get("cull_reject_folder", "Culled")
    return f"{base}/{sub}"


def subject_problem(box, detector_ran: bool, decision: Decision | None = None, aspect: float = 1.5) -> str:
    """Why a frame has no clear animal to keep (only a wing at the edge, a speck, nothing at all), or "".
    `decision` is the frame's own AI answer (None when only MegaDetector looked at it)."""
    conf = float(decision.confidence or 0) if decision is not None else 0.0
    if decision is not None:
        if decision.status not in ("sorted", "review"):
            return ""
        if decision.status == "sorted" and decision.category not in ("bird", "mammal"):
            return ""                       # landscapes, people, insects: MegaDetector does not judge those
    if box is None:
        if detector_ran and (decision is None or (decision.status == "review" and conf < 0.3)):
            return "no clear animal in the frame"
        return ""
    if conf >= 0.9:
        return ""                           # the AI recognised it clearly anyway
    w, h = box.x1 - box.x0, box.y1 - box.y0
    edge = box.x0 < 0.015 or box.y0 < 0.015 or box.x1 > 0.985 or box.y1 > 0.985
    ratio = (w * aspect) / h if h > 0 else 99.0
    if box.area < 0.0015:
        return "the animal is only a speck"
    if edge and (box.area < 0.12 or ratio > 2.6 or ratio < 0.38):
        return "only part of the animal (cut off at the edge)"
    if box.conf < 0.35 and conf < 0.6:
        return "no clear animal (weak detection)"
    return ""


def unclear_decision(why: str, old: Decision | None = None) -> Decision:
    return Decision(UNCLEAR_FOLDER, "unclear", old.category if old else "", reason=why,
                    engine=old.engine if old else "", guesses=list(old.guesses) if old else [])


def top_guesses(pred: Prediction, n: int = 3) -> list:
    """The engine's best n species: [(common, scientific, score, category)], no duplicates."""
    out, seen = [], set()
    for t in pred.taxa:
        key = (t.scientific or t.common).lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append((t.common, t.scientific, round(float(t.score), 3), t.category))
        if len(out) == n:
            break
    return out


def guess_folder(guess, s: dict) -> str:
    """Destination folder for one of the top-3 guesses."""
    from .categories import FOLDERS as F, Taxon, species_folder
    common, sci, _score, cat = guess
    common, sci = namebook.get(s).complete(common, sci)
    if cat in set(s.get("species_level_groups", ["bird", "mammal"])) and cat in F:
        return f"{F[cat]}/{species_folder(Taxon(sci, common, cat), s.get('species_folder_format', 'common_sci'))}"
    return F.get(cat, F["other_life"])


def accept_guess(item, index: int, guess, s: dict) -> None:
    """Review screen quick-accept: file the photo under one of its top-3 guesses."""
    set_destination(item, guess_folder(guess, s), s)
    common, sci, score, cat = guess
    common, sci = namebook.get(s).complete(common, sci)
    item.decision = replace(item.decision, common=common, scientific=sci, category=cat or item.decision.category,
                            reason=f"guess #{index + 1} accepted by you ({score:.0%})")


def transfer_mode(s: dict) -> str:
    """copy (default: originals never touched) | move | none (only write .xmp keywords next to the originals)."""
    mode = s.get("transfer", "copy")
    return mode if mode in ("copy", "move", "none") else "copy"


def previously_copied(output_dir: Path) -> set[str]:
    """RAW files a copy-mode run already filed (so a re-run does not copy them again)."""
    done: set[str] = set()
    for p in [q for d in (LOG_FOLDER, *OLD_LOG_FOLDERS) if (Path(output_dir) / d).is_dir()
              for q in (Path(output_dir) / d).glob("moves *.json")]:
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if d.get("undone"):
            continue
        for m in d.get("moves", []):
            if m.get("op") == "copy" and Path(m["from"]).suffix.lower() in rawfiles.RAW_EXTENSIONS:
                done.add(os.path.normcase(str(Path(m["from"]).resolve())))
    return done


def default_output(input_dir, s: dict) -> Path:
    """Where sorted folders go: the chosen output folder, else a new folder inside the RAW folder."""
    if s.get("output_folder"):
        return Path(s["output_folder"])
    sub = (s.get("output_subfolder") or "").strip()
    return Path(input_dir) / sub if sub else Path(input_dir)


def find_undo_folder(folder, s: dict) -> Path:
    """The folder whose '_Vaanam logs' hold the last run for this RAW folder."""
    for cand in (default_output(folder, s), Path(folder), Path(folder) / "Vaanam Sorted",
                 Path(folder) / "Vanam Sorted", Path(folder) / "WildSort Sorted"):
        if latest_manifest(cand):
            return cand
    return default_output(folder, s)


@dataclass
class PlanItem:
    raw: rawfiles.RawFile
    decision: Decision
    burst: int = 0
    burst_size: int = 1
    keyframe: bool = False        # identified by the AI itself (not labelled from its burst)
    box: tuple | None = None      # main subject + 10% margin, normalised x0,y0,x1,y1 (for display)
    subject: tuple | None = None  # main subject box exactly as MegaDetector drew it (for the focus check)
    sharpness: float | None = None
    focus: str = ""               # keeper | reject | "" (not checked)
    best: bool = False            # sharpest frame of its burst
    placed: Path | None = None    # where Apply put the photo (so later corrections can move it)
    placed_sidecars: list = field(default_factory=list)
    ai: Decision | None = None    # what the AI said (kept when you correct it - Vaanam learns from the difference)

    @property
    def files(self) -> list[Path]:
        return [self.raw.path, *self.raw.sidecars]


@dataclass
class Plan:
    input_dir: Path
    output_dir: Path
    items: list[PlanItem] = field(default_factory=list)
    engine: str = ""
    analysed: int = 0
    speed: dict = field(default_factory=dict)   # speed report: seconds per stage, bottleneck, tip
    applied_mode: str = ""        # copy | move | none once Apply has run (corrections then move the files)
    cloud_calls: int = 0          # Smart Hybrid: photos sent to the cloud
    cloud_resolved: int = 0       # ... of which the cloud identified confidently
    created: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H-%M-%S"))

    def summary(self) -> Counter:
        c = Counter(i.decision.folder.split("/")[0] for i in self.items)
        rejects = sum(1 for i in self.items if i.focus == "reject")
        if rejects:
            c["culled (soft focus)"] = rejects
        return c


@dataclass
class Analysis:
    pred: Prediction
    decision: Decision
    box: object = None            # detector.Box of the main subject


class Cancelled(Exception):
    pass


class Sorter:
    def __init__(self, settings: dict, log=print, progress=None, engine_factory=None,
                 detector_factory=None, location_factory=None, on_update=None):
        """progress(done, total, message); on_update(list of PlanItem) whenever photos get (provisional)
        results, so the app can fill the folders as it goes. The factories exist so tests can swap in fakes."""
        self.s = settings
        self.log = log
        self.on_update = on_update
        self._on_batch = None
        self.progress = progress or (lambda d, t, m="": None)
        self._cancel = threading.Event()
        if engine_factory is None:
            from . import engines
            engine_factory = engines.create
        if detector_factory is None:
            from . import detector
            detector_factory = detector.get
        if location_factory is None:
            from .location import LocationService
            location_factory = LocationService
        self.engine_factory = engine_factory
        self.detector_factory = detector_factory
        self.location_factory = location_factory
        self._detector = None
        self._detector_failed = False
        self.cloud_calls = 0
        self.cloud_resolved = 0
        self._fallback_logged = False
        self._learner = None
        from .accel import cpu_workers
        from . import previewcache
        previewcache.configure(settings)
        self.workers = cpu_workers(settings)
        self.timing: Counter = Counter()      # busy seconds per stage (threads overlap, so these add up to more
        self._tlock = threading.Lock()        # than the wall-clock time - the biggest one is the bottleneck)
        self.speed: dict = {}

    @contextmanager
    def _timed(self, stage: str):
        t = time.perf_counter()
        try:
            yield
        finally:
            with self._tlock:
                self.timing[stage] += time.perf_counter() - t

    def cancel(self):
        self._cancel.set()

    def _check(self):
        if self._cancel.is_set():
            raise Cancelled()

    # ================================================================ planning
    def plan(self, input_dir, output_dir=None) -> Plan:
        t0 = time.perf_counter()
        self.timing.clear()
        plan = self._plan(input_dir, output_dir)
        if plan.items:
            plan.speed = self.speed = self._speed_report(len(plan.items), time.perf_counter() - t0)
            self.log(plan.speed["text"])
            try:
                from . import previewcache
                previewcache.prune()
            except Exception:
                pass
        return plan

    def _plan(self, input_dir, output_dir=None) -> Plan:
        input_dir = Path(input_dir).resolve()
        output_dir = Path(output_dir or default_output(input_dir, self.s)).resolve()
        if not input_dir.is_dir():
            raise FileNotFoundError(f"Folder not found: {input_dir}")
        skip = {output_dir / name for name in TOP_LEVEL_FOLDERS}
        if output_dir != input_dir:
            skip.add(output_dir)  # never re-scan the sorted folder
        rawfiles.set_extra_extensions(self.s.get("extra_raw_extensions", []))
        files = rawfiles.scan(input_dir, bool(self.s.get("include_subfolders")), skip)
        plan = Plan(input_dir, output_dir, engine=self.s.get("engine", "offline"))
        if transfer_mode(self.s) == "copy" and not self.s.get("resort_copied", False):
            done = previously_copied(output_dir)
            if done:
                before = len(files)
                files = [f for f in files if os.path.normcase(str(f.path.resolve())) not in done]
                if before - len(files):
                    self.log(f"{before - len(files)} RAW files were already copied by an earlier run - skipped.")
        limit = int(self.s.get("_limit_files", 0) or 0)       # benchmark: only the first N photos
        if limit:
            files = files[:limit]
        self.log(f"Found {len(files)} RAW files to sort (JPEGs and other files are ignored).")
        if not files:
            return plan

        if self.s.get("engine", "offline") in ("offline", "hybrid"):
            from .accel import apply_light_mode
            self.s, why = apply_light_mode(self.s)
            if why:
                self.log(f"Light mode ({why}): 1 keyframe per burst, smaller previews and MegaDetector input - "
                         f"about twice as fast. Change it in More settings > Speed.")
        self._read_metadata(files)
        self._locations(files)
        namebook.reload(self.s)
        bursts = self._group_bursts(files)
        items = {str(f.path): PlanItem(f, Decision("", "review")) for f in files}

        # ---- keyframes: identify a few frames per burst, not all of them
        k = max(1, int(self.s.get("keyframes_per_burst", 2)))
        use_kf = self.s.get("burst_grouping", True) and self.s.get("burst_keyframes", True)
        keyframes: dict[int, list] = {}
        self.log(f"Grouped {len(files)} photos into {len(bursts)} bursts / single shots (capture time).")
        for bid, members in enumerate(bursts, 1):
            if bid % 5 == 1:
                self.progress(bid, len(bursts), f"Grouping bursts: choosing the sharpest frames ({bid} of {len(bursts)})")
            self._check()
            for f in members:
                items[str(f.path)].burst = bid if len(members) > 1 else 0
                items[str(f.path)].burst_size = len(members)
            keyframes[bid] = self._pick_keyframes(members, k) if use_kf and len(members) > k else list(members)

        targets = [f for kf in keyframes.values() for f in kf]   # burst by burst, in shooting order
        burst_of = {str(f.path): bid for bid, members in enumerate(bursts, 1) for f in members}
        done_keys: set = set()

        def live(batch_out):
            """Show results as they come: the analysed frames, and whole bursts whose keyframes agree."""
            changed = []
            for key, a in batch_out.items():
                it = items[key]
                it.decision, it.keyframe = a.decision, True
                done_keys.add(key)
                changed.append(it)
                bid = burst_of.get(key)
                if bid is None:
                    continue
                members, kf = bursts[bid - 1], keyframes[bid]
                if len(kf) == len(members) or not all(str(f.path) in done_keys for f in kf):
                    continue
                ds = [items[str(f.path)].decision for f in kf]
                if len({d.folder for d in ds}) == 1:
                    for f in members:
                        if str(f.path) not in done_keys:
                            items[str(f.path)].decision = replace(ds[0], reason=f"burst of {len(members)} (provisional)")
                            changed.append(items[str(f.path)])
            if changed and self.on_update:
                try:
                    self.on_update(changed)
                except Exception:
                    pass
        self._on_batch = live if self.on_update else None
        if len(targets) < len(files):
            self.log(f"{len(bursts)} bursts/single shots: identifying {len(targets)} keyframes "
                     f"instead of {len(files)} photos.")
        analyses = self._analyze(targets)

        # ---- label whole bursts from their keyframes; look closer when keyframes disagree
        escalate = []
        for bid, members in enumerate(bursts, 1):
            kf = keyframes[bid]
            if len(kf) == len(members):
                continue
            ds = [analyses[str(f.path)].decision for f in kf]
            same = len({d.folder for d in ds}) == 1
            if same and all(d.status in ("sorted", "review") for d in ds):
                src = kf[0]
                for f in members:
                    if str(f.path) not in analyses:
                        d = replace(ds[0], reason=f"burst of {len(members)}: same as {src.path.name}")
                        items[str(f.path)].decision = d
            else:
                escalate += [f for f in members if str(f.path) not in analyses]
        if escalate:
            self.log(f"Keyframes disagreed in some bursts: identifying {len(escalate)} more frames.")
            analyses.update(self._analyze(escalate, label="Checking bursts"))
        self._on_batch = None

        unclear = 0
        for key, a in analyses.items():
            it = items[key]
            it.decision, it.keyframe = a.decision, True
            if a.box is not None:
                it.box = a.box.padded(0.1, square=False)
                it.subject = (a.box.x0, a.box.y0, a.box.x1, a.box.y1)
            if self.s.get("unclear_folder", True):
                why = subject_problem(a.box, bool(a.pred.detector_ran), a.decision)
                if why:
                    it.decision = unclear_decision(why, a.decision)
                    unclear += 1
        if self.s.get("unclear_folder", True) and self.s.get("check_every_frame", True):
            unclear += self._check_frames([items[str(f.path)] for f in files if str(f.path) not in analyses])
        if unclear:
            self.log(f"{unclear} photo(s) without a clear animal (only a wing, cut off, a speck, nothing) "
                     f"go to '{UNCLEAR_FOLDER}'.")
        plan.analysed = len(analyses)
        plan.cloud_calls, plan.cloud_resolved = self.cloud_calls, self.cloud_resolved
        plan.items = [items[str(f.path)] for f in files]

        if self.s.get("burst_grouping", True):
            self._smooth_bursts([it for it in plan.items if it.keyframe])
        if self.s.get("culling", False):
            self._cull(plan.items)
        for it in plan.items:
            it.ai = it.decision                      # the AI's answer, kept to learn from your corrections
        return plan

    def _check_frames(self, todo: list) -> int:
        """Burst frames labelled from their keyframes: a quick MegaDetector look at each one, so a frame
        showing only a wing (or an empty branch) goes to the unclear folder instead of the species."""
        todo = [it for it in todo if it.decision.status in ("sorted", "review")
                and (it.decision.category in ("bird", "mammal") or it.decision.status == "review")]
        if not todo or self._get_detector() is None:
            return 0
        size = int(self.s.get("md_image_size", 0) or 0) or 1280
        moved = 0
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            for i in range(0, len(todo), 16):
                self._check()
                chunk = todo[i:i + 16]
                self.progress(i, len(todo), f"Checking every frame for a clear animal {i + 1}-{i + len(chunk)} "
                                            f"of {len(todo)}")
                for it, (img, err) in zip(chunk, pool.map(lambda x: self._load_timed(x.raw, size), chunk)):
                    if err or img is None:
                        continue
                    with self._timed("MegaDetector"):
                        _boxes, subj = self._subject(img)
                    if subj is not None:
                        it.box = subj.padded(0.1, square=False)
                        it.subject = (subj.x0, subj.y0, subj.x1, subj.y1)
                    why = subject_problem(subj, True, None, img.width / max(img.height, 1))
                    if why:
                        it.decision = unclear_decision(why, it.decision)
                        moved += 1
        self.progress(len(todo), len(todo), "Checking every frame: done")
        return moved

    # ---------------------------------------------------------------- metadata
    def _read_metadata(self, files):
        # always read: capture time and GPS are needed for bursts, location filtering, the life list
        # and the report (it is only EXIF, so it is fast)
        self.progress(0, len(files), "Reading capture times and GPS")

        def meta(f):
            with self._timed("reading EXIF"):
                return rawfiles.read_metadata(f.path)
        with ThreadPoolExecutor(max_workers=min(32, self.workers * 2)) as ex:   # disk-bound: more threads help
            for f, (dt, gps, src) in zip(files, ex.map(meta, files)):
                f.taken, f.gps, f.time_source = dt, gps, src
        self._check()

    def _locations(self, files):
        """Attach a species checklist and a location description to every file."""
        self._checklist: dict[str, object] = {}
        self._region: dict[str, str] = {}
        region = (self.s.get("place") or self.s.get("region_hint") or "").strip()
        month = int(self.s.get("trip_month") or 0)
        if region and 1 <= month <= 12:             # the cloud AI is told the season too (migrants)
            from .geo import MONTHS
            region = f"{region}, in {MONTHS[month - 1]}"
        manual = None
        if self.s.get("species_filter_file"):
            from .location import manual_checklist
            manual = manual_checklist(self.s["species_filter_file"])
        service = None
        if self.s.get("location_filter", True) and not manual and self.s.get("engine") != "gemini" \
                and self.s.get("engine") != "claude":
            service = self.location_factory(self.s, self.log)
        use_gps = bool(self.s.get("use_gps", False))
        if service is not None:
            where = region or "the chosen area"
            self.progress(0, len(files), f"Species list for {where} (saved in Vaanam, refreshed weekly)")
        shared = {}
        failed = False
        for i, f in enumerate(files):
            key = str(f.path)
            parts = [region] if region else []
            if f.gps and use_gps:
                parts.append(f"GPS {f.gps[0]:.4f}, {f.gps[1]:.4f}")
            self._region[key] = ", ".join(parts)
            if manual is not None:
                self._checklist[key] = manual
            elif service is not None and not failed:
                gps = f.gps if use_gps else None
                memo = (round(gps[0], 1), round(gps[1], 1)) if gps else None   # one list per area, not per photo
                if memo not in shared:
                    try:
                        shared[memo] = service.for_photo(gps)
                    except Cancelled:
                        raise
                    except Exception as e:
                        # never stuck on lists: the AI identifies without one (it is only a hint anyway)
                        self.log(f"Species lists not available ({e.__class__.__name__}: {e}) - identifying "
                                 "without them.")
                        failed = True
                        shared[memo] = None
                self._checklist[key] = shared.get(memo)
            else:
                self._checklist[key] = None
            if i % 200 == 0:
                self._check()
        if service is not None:
            lists = {c.label: len(c) for c in shared.values() if c is not None}
            if lists:
                self.log("Species lists (a hint, nothing is ruled out): "
                         + "; ".join(f"{k} ({v} species)" for k, v in lists.items()))

    # ---------------------------------------------------------------- bursts
    def _group_bursts(self, files) -> list[list]:
        if not self.s.get("burst_grouping", True):
            return [[f] for f in files]
        gap = float(self.s.get("burst_gap_seconds", 2.0))
        cap = max(2, int(self.s.get("burst_max_frames", 80)))
        timed = sorted((f for f in files if f.taken), key=lambda f: (str(f.path.parent), f.taken))
        bursts, cur = [], []
        for f in timed:
            if cur and (f.path.parent != cur[-1].path.parent
                        or (f.taken - cur[-1].taken).total_seconds() > gap or len(cur) >= cap):
                bursts.append(cur)
                cur = []
            cur.append(f)
        if cur:
            bursts.append(cur)
        bursts += [[f] for f in files if not f.taken]
        return bursts

    def _pick_keyframes(self, members, k):
        """The k sharpest frames (fast check on small previews), spread over the burst."""
        def score(f):
            try:
                with self._timed("RAW previews"):
                    jpg = self._paired_jpeg(f) if self.s.get("use_paired_jpeg", False) else None
                    thumb = rawfiles.load_jpeg(jpg, 640) if jpg is not None else rawfiles.quick_thumb(f.path)
                return sharpness.peak_sharpness(thumb)
            except Exception:
                return -1.0          # unreadable frame: never chosen as a keyframe
        with ThreadPoolExecutor(max_workers=self.workers) as ex:
            scores = list(ex.map(score, members))
        if all(x < 0 for x in scores):
            step = (len(members) - 1) / max(1, k - 1) if k > 1 else 0
            return [members[round(i * step)] for i in range(k)] if k > 1 else [members[len(members) // 2]]
        # best frame from each of k equal slices: keeps keyframes apart in time
        chosen = []
        for i in range(k):
            lo, hi = i * len(members) // k, (i + 1) * len(members) // k
            if hi > lo:
                j = max(range(lo, hi), key=lambda n: scores[n])
                chosen.append(members[j])
        return chosen

    # ---------------------------------------------------------------- recognition
    def _get_detector(self):
        if not self.s.get("use_megadetector", True) or self._detector_failed:
            return None
        if self._detector is None:
            try:
                self._detector = self.detector_factory(self.s, self.log)
            except Exception as e:
                self._detector_failed = True
                self.log(f"MegaDetector unavailable ({e}); continuing without subject crops.")
                return None
        return self._detector

    def _subject(self, img):
        from .detector import main_subject
        det = self._get_detector()
        if det is None:
            return [], None
        try:
            boxes = det.detect(img)
        except Exception as e:
            self.log(f"MegaDetector failed on one photo: {e}")
            return [], None
        return boxes, main_subject(boxes, float(self.s.get("md_threshold", 0.3)))

    def _analyze(self, files, label="Identifying") -> dict[str, Analysis]:
        """Run the chosen engine. Offline / Smart Hybrid fall back to the cloud automatically - but only when
        an AI key is set: if the offline AI is not installed or fails to load, the cloud does the whole job;
        photos the offline AI got wrong-footed on (errors, unsure) get a cloud second opinion."""
        from .capabilities import cloud_allowed, cloud_provider
        engine_name = self.s.get("engine", "offline")
        cloud = cloud_provider(self.s)
        if engine_name in ("gemini", "claude", "hybrid") and not cloud_allowed():
            engine_name = "offline"       # offline-only installation: nothing leaves this PC
        if engine_name in ("gemini", "claude"):
            return self._run_engine(files, engine_name, label)
        try:
            engine = self.engine_factory("offline", self.s, self.log)
        except Cancelled:
            raise
        except Exception as e:
            if not cloud:
                raise RuntimeError(f"The offline AI could not start ({e}). Install it with Recognition > "
                                   f"'Install offline AI', or add a Gemini / Claude key to use cloud AI.") from e
            if not self._fallback_logged:
                self.log(f"Offline AI unavailable ({e}) - using {cloud.title()} for these photos instead.")
                self._fallback_logged = True
            return self._run_engine(files, cloud, label)
        out = self._run_engine(files, "offline", label, engine=engine)
        if engine_name == "hybrid" or (self.s.get("cloud_fallback", True) and cloud):
            self._second_opinion(files, out, title="Smart Hybrid" if engine_name == "hybrid" else "Cloud fallback")
        return out

    def _second_opinion(self, files, out: dict, title: str = "Smart Hybrid") -> None:
        """Smart Hybrid: only photos the local AI was unsure about (the _Needs_Review ones) go to the cloud,
        as MegaDetector crops, with the local top-3 as hints. Cloud failures never stop the run."""
        unsure = [f for f in files if out[str(f.path)].decision.status == "review"]
        if not unsure:
            self.log(f"{title}: the offline AI was sure about every photo - no cloud calls needed.")
            return
        # most useful first: an animal was found, and the local AI was close to an answer
        def priority(f):
            a = out[str(f.path)]
            return (a.box is None, -(a.decision.guesses[0][2] if a.decision.guesses else 0.0))
        unsure.sort(key=priority)
        cap = int(self.s.get("hybrid_max_cloud", 0) or 0)
        chosen = unsure[:cap] if cap > 0 else unsure
        from .capabilities import cloud_provider
        cloud = cloud_provider(self.s)
        if not cloud:
            self.log(f"{title}: no cloud AI key set - unsure photos stay in _Needs_Review.")
            return
        total = len(files)
        self.log(f"{title}: {len(chosen)} of {total} photos ({len(chosen) / max(total, 1):.0%}) were unsure "
                 f"locally - asking {cloud.title()} for a second opinion"
                 + (f" (limit {cap}; {len(unsure) - len(chosen)} stay in review)." if len(chosen) < len(unsure) else "."))
        hints = {}
        if self.s.get("hybrid_send_hints", True):
            for f in chosen:
                g = out[str(f.path)].decision.guesses
                hints[str(f.path)] = [f"{c or s_} ({s_}) {p:.0%}" if c and s_ else f"{c or s_} {p:.0%}"
                                      for c, s_, p, _cat in g]
        if getattr(self, "_cloud_off", ""):
            self.log(f"{title}: skipped - {self._cloud_off}. These photos stay in _Needs_Review.")
            return
        try:
            second = self._run_engine(chosen, cloud, "Second opinion", known=out, hints=hints)
        except Cancelled:
            raise
        except Exception as e:
            # quota used up / not answering / key rejected: do not try again in this run
            self._cloud_off = (f"{cloud.title()} quota used up" if "quota" in str(e).lower()
                               else f"{cloud.title()} is not answering ({str(e)[:160]})")
            self.log(f"{title}: cloud second opinion skipped ({e}). Offline results are kept.")
            return
        self.cloud_calls += len(chosen)
        resolved = 0
        for f in chosen:
            key = str(f.path)
            local, a = out[key], second.get(key)
            if a is None:
                continue
            merged, seen = [], set()
            for g in list(a.decision.guesses) + list(local.decision.guesses):
                k = (g[1] or g[0]).lower()
                if k and k not in seen:
                    seen.add(k); merged.append(g)
            if a.decision.status == "sorted":
                local_names = {(g[1] or g[0]).lower() for g in local.decision.guesses}
                agree = (a.decision.scientific or a.decision.common).lower() in local_names
                a.decision.reason = "cloud second opinion" + (" - agrees with a local guess" if agree else "")
                a.decision.guesses = merged[:3]
                a.box = a.box or local.box
                out[key] = a
                self.cloud_resolved += 1
                resolved += 1
            else:
                local.decision.guesses = merged[:3]
                local.decision.reason = f"{local.decision.reason} - cloud also unsure"
        self.log(f"{title}: the cloud identified {resolved} of {len(chosen)}; "
                 f"{len(chosen) - resolved} stay in _Needs_Review.")
        if resolved < len(chosen):   # say why, so a silent failure never looks like "the AI was unsure"
            failed = unsure_conf = 0
            confs = []
            for f in chosen:
                a = second.get(str(f.path))
                if a is None or a.decision.status == "sorted":
                    continue
                if not a.pred.taxa and not a.pred.scene:
                    failed += 1
                else:
                    unsure_conf += 1
                    confs.append(max([t.score for t in a.pred.taxa] + list(a.pred.scene.values()) + [0.0]))
            parts = []
            if failed:
                parts.append(f"{failed} got no answer from {cloud.title()} (see the message above)")
            if unsure_conf:
                med = sorted(confs)[len(confs) // 2]
                parts.append(f"{unsure_conf} answered but below the species confidence "
                             f"{float(self.s.get('species_threshold', 0.5)):.0%} (typical {med:.0%}) - "
                             "usually too small, blurred or hidden")
            if parts:
                self.log(f"{title}: " + "; ".join(parts) + ".")

    def _run_engine(self, files, engine_name, label, known=None, hints=None, engine=None) -> dict[str, Analysis]:
        """Three stages overlap: CPU threads decode the next batch's previews and MegaDetector finds the
        animals in it, while the GPU (or cloud) identifies the current batch."""
        if engine is None:
            engine = self.engine_factory(engine_name, self.s, self.log)
        out: dict[str, Analysis] = {}
        bs = int(self.s.get("batch_size", 0) or 0) or int(getattr(engine, "batch", 0) or 0) or 8
        size = int(self.s.get("preview_max_size", 2048))
        batches = [files[i:i + bs] for i in range(0, len(files), bs)]
        stage = "cloud AI" if engine_name in ("gemini", "claude") else "species AI"

        cloud = engine_name in ("gemini", "claude")

        def prepare(batch, pool):
            loads = [pool.submit(self._load_timed, f, size, cloud) for f in batch]
            ready = []
            for f, fut in zip(batch, loads):
                if self._cancel.is_set():
                    return []
                img, err = fut.result()
                key = str(f.path)
                if err:
                    ready.append((f, None, err, [], None))
                    continue
                if known and key in known:
                    all_boxes, subj = known[key].pred.boxes, known[key].box
                else:
                    with self._timed("MegaDetector"):
                        all_boxes, subj = self._subject(img)
                ready.append((f, img, "", all_boxes, subj))
            return ready

        try:
            with ThreadPoolExecutor(max_workers=self.workers) as pool, ThreadPoolExecutor(max_workers=1) as det:
                queued = [det.submit(prepare, batches[0], pool)] if batches else []
                for bi, batch in enumerate(batches):
                    self._check()
                    if bi + 1 < len(batches):               # start on the next batch now
                        queued.append(det.submit(prepare, batches[bi + 1], pool))
                    self.progress(bi * bs, len(files), f"{label} {bi * bs + 1}-{bi * bs + len(batch)} of {len(files)}")
                    prepared = queued[bi].result()
                    queued[bi] = None                         # free this batch's images when done
                    self._check()
                    jobs, boxes = [], {}
                    for f, img, err, all_boxes, subj in prepared:
                        key = str(f.path)
                        if err:
                            p = Prediction(engine=engine_name, error=err)
                            out[key] = Analysis(p, self._decide(p))
                            continue
                        boxes[key] = (all_boxes, subj)
                        crop = None
                        if subj is not None:
                            x0, y0, x1, y1 = subj.padded(0.2, aspect=img.width / img.height)
                            crop = img.crop((int(x0 * img.width), int(y0 * img.height),
                                             int(x1 * img.width), int(y1 * img.height)))
                        jobs.append(Job(key, img, crop, self._checklist.get(key), self._region.get(key, ""),
                                        subj.area if subj is not None else 1.0, (hints or {}).get(key)))
                    if jobs:
                        with self._timed(stage):
                            preds = engine.predict(jobs)
                        for j in jobs:
                            p = preds.get(j.key) or Prediction(engine=engine_name, note="no answer")
                            p.boxes, subj = boxes[j.key]
                            p.detector_ran = self._get_detector() is not None
                            out[j.key] = Analysis(p, self._decide(p), subj)
                    if self._on_batch is not None and known is None:
                        self._on_batch({f.path.__str__(): out[str(f.path)] for f, *_ in prepared
                                        if str(f.path) in out})
            self.progress(len(files), len(files), f"{label}: done")
        finally:
            engine.close()
        return out

    def _load_timed(self, f, size, cloud=False):
        with self._timed("RAW previews"):
            return self._load(f, size, cloud)

    # ---------------------------------------------------------------- speed report
    TIPS = {
        "RAW previews": "Reading and decoding the RAW previews is the slowest step. Keep the photos on an internal "
                        "SSD (USB / network drives are much slower); a second Preview of the same folder is faster "
                        "because previews are cached.",
        "reading EXIF": "Reading the files themselves is the slowest step - the drive is slow (USB / network / hard "
                        "disk). Copy the shoot to an internal SSD first.",
        "MegaDetector": "Finding the animal (MegaDetector) is the slowest step. On a CPU it is the heaviest model: an "
                        "NVIDIA graphics card makes it many times faster; otherwise lower 'MegaDetector input size' "
                        "in More settings (e.g. 640) or turn 'Find the subject first' off.",
        "species AI": "Species recognition is the slowest step. It runs on {device}: an NVIDIA card (or Intel Arc / "
                      "Core Ultra graphics) speeds it up a lot; with bursts on, 'Identify keyframes only' also helps.",
        "cloud AI": "Waiting for the cloud AI is the slowest step (internet speed / the provider). Use Smart Hybrid or "
                    "the offline engine so fewer photos need the cloud.",
        "focus check": "The focus check is the slowest step: small, distant subjects need the full-resolution "
                       "preview. Turn the focus check off when you do not need it.",
    }

    def _speed_report(self, n: int, wall: float) -> dict:
        busy = dict(self.timing)
        device = "the CPU"
        eng = None
        try:
            from .engines import _offline_cache
            eng = next(iter(_offline_cache.values()), None)
        except Exception:
            pass
        if eng is not None and getattr(eng, "acc", None):
            device = eng.acc.get("name", device)
        top = max(busy, key=busy.get) if busy else ""
        parts = ", ".join(f"{k} {v:.0f}s" for k, v in sorted(busy.items(), key=lambda kv: -kv[1]) if v >= 0.5)
        text = (f"Speed: {n} photos in {wall:.0f}s ({wall / max(n, 1):.2f} s per photo, {self.workers} CPU threads"
                + (f", AI on {device}" if eng is not None else "") + ")."
                + (f" Time spent: {parts}." if parts else ""))
        tip = self.TIPS.get(top, "").replace("{device}", device) if top and busy[top] >= 0.25 * wall else ""
        if tip and top == "cloud AI" and self.s.get("engine") not in ("gemini", "claude"):
            tip = (f"Only the unsure photos went to the cloud ({self.cloud_calls}), but each one waited a long time - "
                   "usually the provider's rate limit (Gemini's free tier allows only a few photos a minute). "
                   "Limit them with 'Most photos sent to the cloud per run' in More settings, use a paid key, or "
                   "untick the cloud second opinion.")
        if tip:
            text += f" Bottleneck: {top}. {tip}"
        return {"wall": wall, "per_photo": wall / max(n, 1), "busy": busy, "bottleneck": top, "tip": tip,
                "device": device, "workers": self.workers, "text": text}

    def _decide(self, pred: Prediction) -> Decision:
        book = namebook.get(self.s)
        for t in pred.taxa:   # every species gets both names, spelled consistently
            t.common, t.scientific = book.complete(t.common, t.scientific)
        d = decide(pred, self.s)
        if pred.note and (d.status == "review" or "list" in pred.note):
            d.reason = f"{d.reason} - {pred.note}"
        d.guesses = top_guesses(pred)
        if self.s.get("learn_from_corrections", True):
            if self._learner is None:
                from .learning import Learner
                self._learner = Learner()
            try:
                d = self._learner.adjust(d, lambda g: guess_folder(g, self.s))
            except Exception:
                pass
        return d

    def _load(self, f, size, cloud=False):
        """The image the AI looks at. Normally the RAW's embedded preview (fastest). The JPEG shot with the
        RAW (identification only - never shown, copied or sorted) is used for the cloud check, when the RAW
        cannot be read, or everywhere if 'use_paired_jpeg' is on."""
        prefer_jpeg = self.s.get("use_paired_jpeg", False) or (cloud and self.s.get("cloud_use_jpeg", True))
        jpg = self._paired_jpeg(f) if prefer_jpeg else None
        if jpg is not None:
            try:
                return rawfiles.load_jpeg(jpg, size), ""
            except Exception:
                pass   # damaged / unreadable JPEG: use the RAW
        try:
            return rawfiles.load_preview(f.path, size), ""
        except Exception as e:
            jpg = self._paired_jpeg(f)          # RAW unreadable: the JPEG is the fallback
            if jpg is not None:
                try:
                    return rawfiles.load_jpeg(jpg, size), ""
                except Exception:
                    pass
            return None, f"could not read RAW: {e}"

    def _paired_jpeg(self, f):
        for j in getattr(f, "paired_jpegs", None) or []:
            if j.exists():
                return j
        return None

    def _smooth_bursts(self, items: list[PlanItem]) -> None:
        """Within a burst whose frames were all identified, unsure frames join the
        confident majority (e.g. a mid-wingbeat blur). Confident frames never change."""
        groups: dict[int, list[PlanItem]] = {}
        for it in items:
            if it.burst:
                groups.setdefault(it.burst, []).append(it)
        for members in groups.values():
            sure = [m for m in members if m.decision.status == "sorted"]
            if len(sure) < 2:
                continue
            folder, n = Counter(m.decision.folder for m in sure).most_common(1)[0]
            if n < 2 or n < 0.6 * len(sure):
                continue
            model = next(m.decision for m in sure if m.decision.folder == folder)
            for m in members:
                if m.decision.status == "review":
                    m.decision = replace(model, confidence=m.decision.confidence,
                                         reason=f"burst consensus ({n}/{len(members)} frames)")

    # ---------------------------------------------------------------- focus culling
    FOCUS_SCALE = 512      # every subject crop is measured at this size, so all frames are comparable

    def _cull(self, items: list[PlanItem]) -> None:
        cats = set(self.s.get("cull_categories", ["bird", "mammal"]))
        cand = [it for it in items if it.decision.status == "sorted" and it.decision.category in cats]
        if not cand:
            return
        total = len(cand)
        size = int(self.s.get("preview_max_size", 2048))
        if self._get_detector() is None:
            self.log("Focus check needs MegaDetector (it measures sharpness only inside the animal's box) - "
                     "skipped for this run. Turn on 'Find the subject first'.")
            return

        # 1. find the animal in frames that were labelled from their burst (previews decoded ahead in parallel)
        need = [it for it in cand if it.subject is None and not it.keyframe]
        if need:
            with ThreadPoolExecutor(max_workers=self.workers) as pool:
                for n, (it, (img, err)) in enumerate(zip(need, pool.map(lambda i: self._load_timed(i.raw, size),
                                                                        need))):
                    self._check()
                    if n % 5 == 0:
                        self.progress(n, len(need), f"Finding the subject {n + 1} of {len(need)}")
                    if img is None:
                        continue
                    with self._timed("MegaDetector"):
                        _boxes, subj = self._subject(img)
                    if subj is not None:
                        it.subject = (subj.x0, subj.y0, subj.x1, subj.y1)
                        it.box = subj.padded(0.1, square=False)

        # 2. sharpness inside the box - all CPU cores at once
        precise = bool(self.s.get("focus_full_res", False))

        def measure(it):
            if it.subject is None:
                return None   # no animal box: not rated (stays in the species folder itself)
            try:
                with self._timed("focus check"):
                    x0, y0, x1, y1 = it.subject
                    crop = None
                    if not precise:
                        # the cached preview is enough when the animal is big in the frame
                        from .previewcache import SIZE
                        prev = rawfiles.load_preview(it.raw.path, SIZE)
                        W, H = prev.size
                        if max((x1 - x0) * W, (y1 - y0) * H) >= self.FOCUS_SCALE:
                            crop = prev.crop((int(x0 * W), int(y0 * H), int(x1 * W), int(y1 * H)))
                    if crop is None:   # small, distant subject: decode the full-resolution preview
                        crop = rawfiles.load_region(it.raw.path, it.subject, target=self.FOCUS_SCALE * 2)
                    if max(crop.size) > self.FOCUS_SCALE:
                        crop = crop.copy()
                        crop.thumbnail((self.FOCUS_SCALE, self.FOCUS_SCALE))
                    return sharpness.peak_sharpness(crop)
            except Exception as e:
                self.log(f"Focus check failed for {it.raw.path.name}: {e}")
                return None

        self.progress(0, total, f"Checking focus on {total} photos")
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            for it, val in zip(cand, pool.map(measure, cand)):
                it.sharpness = val
        self._check()
        self.progress(total, total, "Focus check: done")

        burst_ratio = float(self.s.get("cull_burst_ratio", 0.6))
        folder_ratio = float(self.s.get("cull_folder_ratio", 0.35))
        rated = [it for it in cand if it.sharpness is not None]
        for it in rated:
            it.focus = "keeper"
        # 1. inside a burst: compare with the burst's sharpest frame
        bursts: dict[tuple, list[PlanItem]] = {}
        for it in rated:
            if it.burst:
                bursts.setdefault((it.burst, it.decision.folder), []).append(it)
        for members in bursts.values():
            if len(members) < 2:
                continue
            top = max(members, key=lambda m: m.sharpness)
            top.best = True
            for m in members:
                if top.sharpness > 0 and m.sharpness < burst_ratio * top.sharpness:
                    m.focus = "reject"
        # 2. across the species folder: catches missed-focus single shots
        folders: dict[str, list[PlanItem]] = {}
        for it in rated:
            folders.setdefault(it.decision.folder, []).append(it)
        for members in folders.values():
            if len(members) < 5:
                continue
            ref = float(np.percentile([m.sharpness for m in members], 90))
            for m in members:
                if ref > 0 and m.sharpness < folder_ratio * ref:
                    m.focus = "reject"
        rejects = [it for it in rated if it.focus == "reject"]
        for it in rated:
            it.decision = replace(it.decision, folder=with_focus(it.decision.folder, it.focus, self.s))
        unrated = len(cand) - len(rated)
        self.log(f"Focus check: {len(rated) - len(rejects)} sharp, {len(rejects)} culled"
                 + (f", {unrated} not checked (no animal box)." if unrated else "."))

    # ================================================================ applying
    def apply(self, plan: Plan) -> Path:
        t_apply = time.perf_counter()
        mode = transfer_mode(self.s)          # copy (default) | move | none (keywords only)
        tag = self.s.get("write_xmp", True)
        log_dir = plan.output_dir / LOG_FOLDER
        log_dir.mkdir(parents=True, exist_ok=True)
        if mode == "copy":
            self._check_space(plan)
        stamp = datetime.now().strftime("%Y-%m-%d %H-%M-%S")
        if (log_dir / f"moves {stamp}.json").exists():
            stamp += datetime.now().strftime(".%f")
        manifest_path = log_dir / f"moves {stamp}.json"
        backup_dir = log_dir / f"xmp backups {stamp}"
        ops: list[dict] = []

        def save_manifest(done=False):
            data = {"version": __version__, "created": stamp, "input": str(plan.input_dir),
                    "output": str(plan.output_dir), "mode": mode, "complete": done, "undone": False, "moves": ops}
            tmp = manifest_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
            os.replace(tmp, manifest_path)

        save_manifest()
        total = len(plan.items)
        problems = 0
        placed: list = []      # (item, where the photo is now) - for the life list
        verb = {"copy": "Copying", "move": "Moving", "none": "Tagging"}[mode]
        try:
            for n, it in enumerate(plan.items):
                self._check()
                if n % 10 == 0:
                    self.progress(n, total, f"{verb} {n + 1} of {total}")
                if not it.raw.path.exists():
                    problems += 1
                    self.log(f"Skipped {it.raw.path.name}: the RAW file is no longer there.")
                    continue
                target = it.raw
                if mode in ("copy", "move"):
                    target = self._place_item(it, plan.output_dir, ops, copy=(mode == "copy"))
                it.placed, it.placed_sidecars = target.path, list(target.sidecars)
                if tag and it.decision.status != "unreadable":
                    try:
                        # keywords go on the copy (originals untouched), on the moved file, or in place
                        self._tag(it, target, ops, backup_dir, len(ops))
                        it.placed_sidecars = list(target.sidecars)
                    except Exception as e:
                        problems += 1
                        self.log(f"Could not write keywords for {it.raw.path.name}: {e}")
                placed.append((it, target.path))
                if n % 25 == 0:
                    save_manifest()
        finally:
            save_manifest(done=not self._cancel.is_set())
            self._write_report(plan, log_dir / f"report {stamp}.csv")
            if self.s.get("life_list", False) and placed:
                try:
                    from .lifelist import LifeList
                    if self.s.get("place") and not self.s.get("place_point"):
                        try:            # the map needs the place's coordinates (looked up once)
                            info = self.location_factory(self.s, self.log).place_info(self.s["place"])
                            if info and info.get("lat") is not None:
                                self.s["place_point"] = [info["lat"], info["lng"]]
                        except Exception:
                            pass
                    new = LifeList().record(placed, self.s, run=stamp)
                    self.log(f"Life list: {new} new sightings added.")
                except Exception as e:   # the life list must never break a sort
                    self.log(f"Life list not updated: {e}")
        plan.applied_mode = mode
        self.progress(total, total, "Done")
        took = time.perf_counter() - t_apply
        what = {"copy": "Copied", "move": "Moved", "none": "Tagged"}[mode]
        self.log(f"{what} {total - problems if problems else total} photos."
                 + (f" {problems} problems (see above)." if problems else "")
                 + f" ({took:.0f}s; copying speed is set by the drives)." + f" Log: {manifest_path}")
        return manifest_path

    # ---------------------------------------------------------------- corrections after Apply
    def relocate(self, plan: Plan, items: list[PlanItem]) -> int:
        """Photos already copied / moved get a new name or folder: move them (with sidecars) inside the sorted
        folder, rewrite their keywords and life-list entry. Logged like a run, so Undo reverses it."""
        mode = plan.applied_mode or transfer_mode(self.s)
        tag = self.s.get("write_xmp", True)
        log_dir = plan.output_dir / LOG_FOLDER
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d %H-%M-%S.%f")
        manifest_path = log_dir / f"moves {stamp}.json"
        backup_dir = log_dir / f"xmp backups {stamp}"
        ops: list[dict] = []
        moved = 0
        for it in items:
            if it.placed is None:
                continue
            current = Path(it.placed)
            if mode in ("copy", "move") and current.exists():
                dest_dir = plan.output_dir / it.decision.folder
                if dest_dir.resolve() != current.parent.resolve():
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    new_main = _unique(dest_dir / current.name)
                    _move(current, new_main)
                    ops.append({"op": "move", "from": str(current), "to": str(new_main)})
                    new_side = []
                    for sc in it.placed_sidecars:
                        sc = Path(sc)
                        if sc.exists():
                            t = _unique(dest_dir / _rename_like(sc, current, new_main))
                            _move(sc, t)
                            ops.append({"op": "move", "from": str(sc), "to": str(t)})
                            new_side.append(t)
                    it.placed, it.placed_sidecars = new_main, new_side
                    moved += 1
                    d = current.parent
                    root = plan.output_dir.resolve()
                    while d.resolve() != root and root in d.resolve().parents and d.is_dir() and not any(d.iterdir()):
                        d.rmdir()
                        d = d.parent
            if tag and it.decision.status != "unreadable":
                rf = rawfiles.RawFile(Path(it.placed))
                rf.sidecars = [Path(x) for x in it.placed_sidecars]
                try:
                    self._tag(it, rf, ops, backup_dir, len(ops))
                    it.placed_sidecars = list(rf.sidecars)
                except Exception as e:
                    self.log(f"Could not update keywords for {it.raw.path.name}: {e}")
        data = {"version": __version__, "created": stamp, "input": str(plan.input_dir), "output": str(plan.output_dir),
                "mode": "move", "complete": True, "undone": False, "moves": ops, "correction": True}
        manifest_path.write_text(json.dumps(data, indent=1), encoding="utf-8")
        if self.s.get("life_list", False):
            try:
                from .lifelist import LifeList, photo_id
                ll = LifeList()
                for it in items:
                    ll.sightings.pop(photo_id(it.raw.path), None)
                ll.record([(it, it.placed) for it in items if it.placed is not None], self.s, run=plan.created)
            except Exception as e:
                self.log(f"Life list not updated: {e}")
        self.log(f"Corrected {len(items)} photo(s)" + (f"; {moved} moved to their new folder" if moved else "") + ".")
        return moved

    def reidentify(self, items: list[PlanItem], scope: str = "same", engine: str = "") -> int:
        """Identify these photos again: with your countries' species lists ("same"), with no list at all
        ("anywhere"), and/or another engine. Never fails because a list cannot be built - it then simply
        looks without one. Returns how many changed folder."""
        if not items:
            return 0
        saved = self.s
        if engine:
            self.s = dict(self.s, engine=engine)
        try:
            files = [it.raw for it in items]
            label = "no species list"
            if scope == "anywhere":
                self._checklist = {str(f.path): None for f in files}
                self._region = {str(f.path): "" for f in files}
            else:
                self._locations(files)
                label = "your countries" if any(self._checklist.values()) else "no species list"
            self.log(f"Re-identifying {len(items)} photo(s) ({label}).")
            out = self._analyze(files, label="Re-identifying")
            changed = 0
            for it in items:
                a = out.get(str(it.raw.path))
                if a is None:
                    continue
                old = it.decision.folder
                it.decision = replace(a.decision, reason=f"re-identified ({label}) - {a.decision.reason}")
                it.ai = it.decision
                it.keyframe = True
                if a.box is not None:
                    it.box = a.box.padded(0.1, square=False)
                    it.subject = (a.box.x0, a.box.y0, a.box.x1, a.box.y1)
                changed += old != it.decision.folder
            self.log(f"Re-identified {len(items)}: {changed} now in a different folder.")
            return changed
        finally:
            self.s = saved

    def suggest(self, items: list[PlanItem], n: int = 3, sample: int = 8, engine: str = "") -> list[tuple]:
        """Other species these photos could be: the AI looks again (no species list, so nothing is ruled out
        by place) at up to `sample` of the sharpest frames. Nothing is changed. [(common, sci, share, cat)]."""
        from .session import folder_alternatives
        if not items:
            return []
        pick = sorted(items, key=lambda i: (not i.best, not i.keyframe, -(i.sharpness or 0)))[:sample]
        saved = self.s
        self.s = dict(self.s, engine=engine or self.s.get("engine", "offline"), hybrid_max_cloud=len(pick))
        try:
            files = [it.raw for it in pick]
            self._checklist = {str(f.path): None for f in files}
            self._region = {str(f.path): "" for f in files}
            out = self._analyze(files, label="Looking again")
        finally:
            self.s = saved
        extra = []
        for a in out.values():
            for t in a.pred.taxa[:5]:
                extra.append((t.common, t.scientific, float(t.score), t.category))
        return folder_alternatives(items, n, extra=extra)

    def _files_for(self, it: PlanItem) -> list[Path]:
        files = list(it.files) if self.s.get("move_sidecars", True) else [it.raw.path]
        if self.s.get("move_paired_jpeg"):
            files += it.raw.paired_jpegs
        return files

    def _check_space(self, plan: Plan) -> None:
        """Copying needs room for every RAW again: stop before copying anything if it will not fit."""
        need = 0
        for it in plan.items:
            for f in self._files_for(it):
                try:
                    need += f.stat().st_size
                except OSError:
                    pass
        probe = plan.output_dir
        while not probe.exists() and probe.parent != probe:
            probe = probe.parent
        free = shutil.disk_usage(probe).free
        if need + 500 * 2**20 > free:
            raise RuntimeError(f"Not enough free space to copy: need {need / 2**30:.1f} GB, "
                               f"{free / 2**30:.1f} GB free on {probe.anchor or probe}. Free up space, choose another "
                               f"'Sorted into' folder, or switch Output to 'Move'.")

    def _tag(self, it: PlanItem, rf: rawfiles.RawFile, ops, backup_dir: Path, n: int):
        path = xmp.sidecar_for(rf.path, rf.sidecars)
        flat, hier = xmp.keywords_for(it.decision, it.focus, it.best, self.s.get("xmp_keyword_root", "Wildlife"),
                                      skip=focus_dir_names(self.s))
        label = self.s.get("xmp_reject_label", "") if it.focus == "reject" else ""
        created, previous = xmp.write_keywords(path, flat, hier, label)
        backup = None
        if previous is not None:
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup = backup_dir / f"{n:06d} {path.name}"
            backup.write_bytes(previous)
        ops.append({"op": "xmp", "path": str(path), "created": created, "backup": str(backup) if backup else None})
        if created and path not in rf.sidecars:
            rf.sidecars.append(path)

    def _place_item(self, it: PlanItem, output_dir: Path, ops, copy: bool) -> rawfiles.RawFile:
        """Copy or move a RAW with its sidecars; returns where it now is (for keyword writing)."""
        dest_dir = output_dir / it.decision.folder
        dest_dir.mkdir(parents=True, exist_ok=True)
        placed = rawfiles.RawFile(it.raw.path)
        main_target = None
        for src in self._files_for(it):
            if not src.exists():
                continue
            target = _unique(dest_dir / src.name) if main_target is None else \
                _unique(dest_dir / _rename_like(src, it.raw.path, main_target))
            if copy:
                shutil.copy2(src, target)
                ops.append({"op": "copy", "from": str(src), "to": str(target)})
            else:
                _move(src, target)
                ops.append({"op": "move", "from": str(src), "to": str(target)})
            if main_target is None:
                main_target = placed.path = target
            elif src.suffix.lower() in rawfiles.SIDECAR_EXTENSIONS:
                placed.sidecars.append(target)
        return placed

    @staticmethod
    def _write_report(plan: Plan, path: Path) -> None:
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["file", "destination", "status", "category", "common name", "scientific name",
                        "confidence", "reason", "engine", "identified by AI", "capture time", "GPS",
                        "burst", "sharpness", "focus", "best of burst", "top 3 guesses"])
            for it in plan.items:
                d = it.decision
                w.writerow([it.raw.path.name, d.folder, d.status, d.category, d.common, d.scientific,
                            f"{d.confidence:.2f}", d.reason, d.engine, "yes" if it.keyframe else "from burst",
                            it.raw.taken.isoformat(sep=" ") if it.raw.taken else "",
                            f"{it.raw.gps[0]:.5f}, {it.raw.gps[1]:.5f}" if it.raw.gps else "",
                            it.burst or "", f"{it.sharpness:.1f}" if it.sharpness is not None else "",
                            it.focus, "yes" if it.best else "",
                            " | ".join(f"{(g[0] or g[1])} {g[2]:.0%}" for g in d.guesses)])


def _rename_like(sidecar: Path, raw: Path, new_raw: Path) -> str:
    """Keep a sidecar's name in step with its RAW if the RAW had to be renamed."""
    if raw.name == new_raw.name:
        return sidecar.name
    if sidecar.name.lower().startswith(raw.name.lower()):  # IMG_1.NEF.xmp
        return new_raw.name + sidecar.name[len(raw.name):]
    return new_raw.stem + sidecar.suffix


def _unique(target: Path) -> Path:
    if not target.exists():
        return target
    i = 1
    while True:
        cand = target.with_name(f"{target.stem}_{i}{target.suffix}")
        if not cand.exists():
            return cand
        i += 1


def _move(src: Path, dst: Path) -> None:
    try:
        os.rename(src, dst)  # same drive: instant
    except OSError:
        shutil.move(str(src), str(dst))  # other drive: copy then delete


# ---------------------------------------------------------------------- review edits

_FOLDER_TO_CAT = {v: k for k, v in FOLDERS.items() if k not in ("amphibian", "invertebrate")}


def set_destination(item: PlanItem, folder: str, settings: dict) -> None:
    """Change where a photo goes (from the review screen). Keeps its Sharp / Culled subfolder."""
    parts = [safe_folder_name(p) for p in folder.replace("\\", "/").split("/") if p.strip()]
    names = focus_dir_names(settings)
    while len(parts) > 1 and parts[-1] in names:
        parts.pop()
    if not parts:
        return
    folder = "/".join(parts)
    if parts[0] == REVIEW_FOLDER or parts[0] in OLD_REVIEW_FOLDERS:
        item.decision = Decision(REVIEW_FOLDER, "review", item.decision.category, reason="sent to review by you",
                                 guesses=list(item.decision.guesses))
        item.focus, item.best = "", False
        return
    if parts[0] == UNCLEAR_FOLDER:
        item.decision = Decision(UNCLEAR_FOLDER, "unclear", item.decision.category, reason="set aside by you",
                                 engine="you", guesses=list(item.decision.guesses))
        item.focus, item.best = "", False
        return
    cat = {"Birds": "bird", "Mammals": "mammal"}.get(parts[0]) or _FOLDER_TO_CAT.get("/".join(parts[:2]), "other_life")
    common = scientific = ""
    if parts[0] in ("Birds", "Mammals") and len(parts) > 1:
        from .categories import Taxon, species_folder, split_species_folder
        common, scientific = split_species_folder(parts[1])
        # always both names: fill in the missing one (e.g. you typed only "Malabar Grey Hornbill")
        common, scientific = namebook.get(settings).complete(common, scientific)
        parts[1] = species_folder(Taxon(scientific, common, cat), settings.get("species_folder_format", "common_sci"))
        folder = "/".join(parts)
    if item.focus and cat in set(settings.get("cull_categories", ["bird", "mammal"])):
        folder = with_focus(folder, item.focus, settings)
    item.decision = Decision(folder, "sorted", cat, common, scientific, 1.0, "set by you", "you")


def set_focus(item: PlanItem, focus: str, settings: dict) -> None:
    """Mark a frame sharp (keeper) or culled (reject) by hand."""
    d = item.decision
    item.focus = focus
    folder = with_focus(d.folder, focus, settings) if d.status == "sorted" else d.folder
    item.decision = replace(d, folder=folder)


def location_known(settings: dict, files: list, sample: int = 15) -> bool:
    """Is there anything telling us where these photos were taken?"""
    if settings.get("place") or settings.get("countries") or settings.get("region_hint") or settings.get("ebird_regions") or settings.get("ebird_preset") \
            or settings.get("species_filter_file"):
        return True
    if settings.get("use_gps", False):
        for f in files[:sample]:
            try:
                if rawfiles.read_metadata(f.path)[1]:
                    return True
            except Exception:
                pass
    return False


# ---------------------------------------------------------------------- undo

def latest_manifest(output_dir) -> Path | None:
    logs = [Path(output_dir) / d for d in (LOG_FOLDER, *OLD_LOG_FOLDERS)]
    found = [p for d in logs if d.is_dir() for p in d.glob("moves *.json")]
    def newest(q):
        try:
            return (q.stat().st_mtime_ns, q.name)
        except OSError:
            return (0, q.name)
    for p in sorted(found, key=newest, reverse=True):
        try:
            if not json.loads(p.read_text(encoding="utf-8")).get("undone"):
                return p
        except (OSError, ValueError):
            continue
    return None


def undo(output_dir, log=print) -> int:
    """Reverse the most recent run: files go back, keywords are removed or restored."""
    path = latest_manifest(output_dir)
    if not path:
        log("Nothing to undo.")
        return 0
    data = json.loads(path.read_text(encoding="utf-8"))
    restored, tags, problems = 0, 0, 0
    touched_dirs = set()
    for m in reversed(data["moves"]):
        op = m.get("op", "move")  # 0.1.x logs have no "op"
        if op == "move":
            src, dst = Path(m["from"]), Path(m["to"])
            if dst.exists() and not src.exists():
                src.parent.mkdir(parents=True, exist_ok=True)
                _move(dst, src)
                touched_dirs.add(dst.parent)
                restored += 1
            else:
                problems += 1
        elif op == "copy":
            src, dst = Path(m["from"]), Path(m["to"])
            try:
                # only delete a copy we can verify: the original still exists and the sizes match
                if dst.exists() and src.exists() and dst.stat().st_size == src.stat().st_size:
                    dst.unlink()
                    touched_dirs.add(dst.parent)
                    restored += 1
                elif dst.exists():
                    problems += 1
            except OSError:
                problems += 1
        elif op == "xmp":
            p = Path(m["path"])
            try:
                if m.get("created"):
                    if p.exists():
                        p.unlink()  # a sidecar Vaanam created itself
                elif m.get("backup") and Path(m["backup"]).exists():
                    p.write_bytes(Path(m["backup"]).read_bytes())
                tags += 1
            except OSError:
                problems += 1
    root = Path(output_dir).resolve()
    for d in sorted(touched_dirs, key=lambda p: len(p.parts), reverse=True):
        while d.resolve() != root and root in d.resolve().parents and d.is_dir() and not any(d.iterdir()):
            d.rmdir()
            d = d.parent
    data["undone"] = True
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")
    try:  # that run's life-list sightings go too
        from .lifelist import LifeList
        lifelist_removed = LifeList().remove_run(data["created"]) if data.get("created") else 0
    except Exception:
        lifelist_removed = 0
    msg = (f"Removed {restored} copies (originals were never touched)" if data.get("mode") == "copy"
           else f"Restored {restored} files")
    if tags:
        msg += f" and keywords on {tags} sidecars"
    if lifelist_removed:
        msg += f"; {lifelist_removed} life-list sightings removed"
    log(msg + (f"; {problems} items could not be restored (moved or changed since)." if problems else "."))
    return restored
