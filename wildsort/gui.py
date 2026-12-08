# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Desktop window (PySide6 / Qt - Windows, macOS, Linux), styled after Lightroom's Library module.

Layout:  top bar (brand + actions) | left panel (source, recognition, location, output, eBird)
         | centre (filter bar, thumbnail grid / loupe) | right panel (photo info, assign, folders)
         | status bar (progress, summary, activity log)
Keys:    G grid, E / Enter loupe, Left/Right next photo, P keeper, X reject, R needs review, Esc back to grid.
"""
from __future__ import annotations

import os
import subprocess
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QSize, QThread, QTimer, Qt, Signal
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QCompleter, QDialog,
    QDialogButtonBox, QDockWidget, QInputDialog, QMenu, QRadioButton, QSizePolicy,
    QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QHBoxLayout, QLabel, QLineEdit, QListView,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
    QScrollArea, QSlider, QSpinBox, QSplitter, QStackedWidget, QToolButton, QVBoxLayout, QWidget,
)

from . import __version__, branding, gui_theme, previewcache, rawfiles, settings
from .accel import cpu_workers
from .categories import FOLDERS, REVIEW_FOLDER, UNCLEAR_FOLDER
from .engines import ENGINE_CHOICES
from .gui_grid import FILTER_TIPS, FILTERS, LoupeView, PhotoModel, Section, ThumbDelegate, ThumbLoader
from .gui_widgets import WelcomeDialog, run_bg
from .categories import Decision
from .gui_flow import GAP, PAD, WrapCheck, flow_bar
from .session import (LEAF_TOPS, EditHistory, NavHistory, ProgressClock, children, folder_tree, is_leaf, shot_summary,
                      stage_of)
from .sorter import (Cancelled, PlanItem, Sorter, accept_guess, base_folder, transfer_mode, default_output, focus_dir_names, find_undo_folder, latest_manifest,
                     set_destination, set_focus, undo)


class Worker(QObject):
    log = Signal(str)
    progress = Signal(int, int, str)
    items = Signal(object)            # PlanItems with new (provisional) results - the folders fill as it goes
    finished = Signal(object, str)    # plan, mode
    failed = Signal(str)
    suggested = Signal(object)        # "Wrong species?": other species the AI considered

    def __init__(self, s, input_dir, output_dir, mode, plan=None, targets=None, scope="same", engine=""):
        super().__init__()
        self.s, self.input_dir, self.output_dir, self.mode, self.plan = s, input_dir, output_dir, mode, plan
        self.targets, self.scope, self.engine = targets or [], scope, engine
        self.sorter = None

    def run(self):
        try:
            self.sorter = Sorter(self.s, log=self.log.emit,
                                 progress=lambda d, t, m="": self.progress.emit(d, t, m),
                                 on_update=self.items.emit)
            plan = self.plan
            if self.mode == "suggest":
                self.suggested.emit(self.sorter.suggest(self.targets, 3, engine=self.engine))
            elif self.mode == "reidentify":
                self.sorter.reidentify(self.targets, self.scope, self.engine)
                if plan is not None and plan.applied_mode:
                    self.sorter.relocate(plan, self.targets)
                self.items.emit(list(self.targets))
            else:
                if plan is None:
                    plan = self.sorter.plan(self.input_dir, self.output_dir or None)
                if self.mode == "sort":
                    self.sorter.apply(plan)
            self.finished.emit(plan, self.mode)
        except Cancelled:
            self.failed.emit("Stopped. Anything already copied or moved is recorded, so Undo still works.")
        except Exception as e:
            self.log.emit(traceback.format_exc())
            self.failed.emit(str(e))

    def cancel(self):
        if self.sorter:
            self.sorter.cancel()


class ProcWorker(QObject):
    """0.20: the same job as Worker, run in a separate worker process (engine_host) - a crash there leaves
    the window running. Same signals as Worker, so the window does not care which one runs."""
    log = Signal(str)
    progress = Signal(int, int, str)
    items = Signal(object)
    finished = Signal(object, str)
    failed = Signal(str)
    suggested = Signal(object)

    def __init__(self, s, input_dir, output_dir, mode, plan=None, targets=None, scope="same", engine=""):
        super().__init__()
        import pickle

        from .engine_host import Job
        self.mode, self.plan, self.targets = mode, plan, list(targets or [])
        self.fail_kind = ""
        # packed here, in the window's thread, so nothing changes the photos while they are being packed
        self.blob = pickle.dumps(Job(dict(s), str(input_dir), output_dir, mode,
                                     plan if mode in ("sort", "reidentify") else None,
                                     self.targets, scope, engine), protocol=pickle.HIGHEST_PROTOCOL)
        self.host = None

    def run(self):
        from .engine_host import Host
        self.host = Host(self.blob, self.log.emit, lambda d, t, m: self.progress.emit(d, t, m), self.items.emit,
                         self.suggested.emit, self._done, self._fail)
        try:
            self.host.run()
        except Exception as e:
            self.log.emit(traceback.format_exc())
            self._fail(f"The worker process could not run: {e}", "start")

    def _done(self, plan, targets):
        from .engine_host import merge_items, merge_plan
        if self.mode == "reidentify":
            merge_items(self.targets, targets or [])
            self.items.emit(list(self.targets))
            self.finished.emit(self.plan, self.mode)
        elif self.mode == "sort":
            self.finished.emit(merge_plan(self.plan, plan), self.mode)
        elif self.mode == "suggest":
            self.finished.emit(self.plan, self.mode)
        else:
            self.finished.emit(plan, self.mode)

    def _fail(self, msg, kind=""):
        self.fail_kind = kind
        self.failed.emit(msg)

    def cancel(self):
        if self.host is not None:
            self.host.cancel()


class SettingsDialog(QDialog):
    def __init__(self, s: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Vaanam settings")
        self.s = s
        self.resize(640, 780)
        outer = QVBoxLayout(self)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget(); scroll.setWidget(inner)
        outer.addWidget(scroll)
        form = QFormLayout(inner)
        form.setContentsMargins(16, 12, 16, 12)
        form.setVerticalSpacing(8)

        def spin(key, lo=0.05, hi=0.99):
            w = QDoubleSpinBox(); w.setRange(lo, hi); w.setSingleStep(0.05); w.setDecimals(2)
            w.setValue(float(s[key])); return w

        self.sp_thr = spin("species_threshold")
        self.cat_thr = spin("category_threshold")
        self.ovr_thr = spin("override_threshold")
        self.md_thr = spin("md_threshold")
        from .categories import FOLDER_FORMATS
        self.name_fmt = QComboBox()
        for key, example in FOLDER_FORMATS.items():
            self.name_fmt.addItem(example, key)
        self.name_fmt.setCurrentIndex(max(0, self.name_fmt.findData(s.get("species_folder_format", "common_sci"))))
        self.hy_max = QSpinBox(); self.hy_max.setRange(0, 100000); self.hy_max.setSpecialValueText("no limit")
        self.hy_max.setValue(int(s.get("hybrid_max_cloud", 0) or 0)); self.hy_max.setSuffix(" photos")
        self.hy_hints = QCheckBox("Tell the cloud the local AI's top-3 guesses (it still decides itself)")
        self.hy_hints.setChecked(bool(s.get("hybrid_send_hints", True)))
        self.md_empty = QCheckBox("Nothing detected at all \u2192 Landscapes (insects and flowers exempt)")
        self.md_empty.setChecked(bool(s.get("md_empty_to_landscapes", False)))
        self.md_model = QComboBox(); self.md_model.setEditable(True)
        self.md_model.addItems(["MDV5A", "MDV5B", "MDV1000-redwood", "MDV6"]); self.md_model.setCurrentText(s["md_model"])
        self.md_model.setToolTip("MDV5A is the default. MDV6 (Microsoft PytorchWildlife) is optional: install it with "
                                 "setup.bat --md6 first.")
        self.adv_md = QCheckBox("Find the animal first (MegaDetector) - recommended")
        self.adv_md.setChecked(bool(s.get("use_megadetector", True)))
        self.adv_bursts = QCheckBox("Group bursts (same scene within a few seconds)")
        self.adv_bursts.setChecked(bool(s.get("burst_grouping", True)))
        self.adv_kf = QCheckBox("Identify only a few keyframes per burst (much faster)")
        self.adv_kf.setChecked(bool(s.get("burst_keyframes", True)))
        self.adv_fallback = QCheckBox("Ask the cloud AI when the offline AI is unsure (needs a key)")
        self.adv_fallback.setChecked(bool(s.get("cloud_fallback", True)))
        from .capabilities import megadetector_available as _md_ok, offline_available as _off_ok
        if not (_off_ok() and _md_ok()):
            self.adv_md.setChecked(False); self.adv_md.setEnabled(False)
            self.adv_md.setText("Find the animal first (MegaDetector) - needs the offline AI (Hybrid install)")
        if not _off_ok():
            self.adv_fallback.setEnabled(False)
        self.adv_tamil = QCheckBox("Show Tamil names (\u0ba4\u0bae\u0bbf\u0bb4\u0bcd) of birds and mammals in the app "
                                   "(folders stay English)")
        self.adv_tamil.setChecked(bool(s.get("show_tamil_names", True)))
        self.adv_gps = QCheckBox("Use the GPS in photos instead of the place typed in the left panel")
        self.adv_gps.setChecked(bool(s.get("use_gps", False)))
        self.kf = QSpinBox(); self.kf.setRange(1, 5); self.kf.setValue(int(s["keyframes_per_burst"]))
        self.gap = QDoubleSpinBox(); self.gap.setRange(0.1, 10); self.gap.setValue(float(s["burst_gap_seconds"])); self.gap.setSuffix(" s")
        self.radius = QSpinBox(); self.radius.setRange(20, 1000); self.radius.setSuffix(" km"); self.radius.setValue(int(s["gps_radius_km"]))
        self.filter = QLineEdit(s["species_filter_file"]); self.filter.setPlaceholderText("optional - replaces the automatic checklist")
        fbtn = QPushButton("Browse..."); fbtn.clicked.connect(self._pick_filter)
        frow = QHBoxLayout(); frow.addWidget(self.filter); frow.addWidget(fbtn)
        self.cull_on = QCheckBox("Check focus on birds and mammals (sharpness detection and culling)")
        self.cull_on.setChecked(bool(s.get("culling", False)))
        from .capabilities import megadetector_available, offline_available
        if not (offline_available() and megadetector_available()):
            self.cull_on.setChecked(False); self.cull_on.setEnabled(False)
            self.cull_on.setText("Check focus on birds and mammals (needs the offline AI \u2013 not installed)")
        self.cull_mode = QComboBox()
        self.cull_mode.addItem("Two subfolders in each species folder: Sharp and Culled", "subfolders")
        self.cull_mode.addItem("Keep in the species folder; only tag Sharp / Culled in .xmp", "flag")
        self.cull_mode.setCurrentIndex(max(0, self.cull_mode.findData(
            "flag" if s.get("cull_mode") == "flag" else "subfolders")))
        self.sharp_name = QLineEdit(s.get("cull_sharp_folder", "Sharp"))
        self.culled_name = QLineEdit(s.get("cull_reject_folder", "Culled"))
        self.burst_ratio = spin("cull_burst_ratio")
        self.folder_ratio = spin("cull_folder_ratio")
        for w in (self.cull_mode, self.sharp_name, self.culled_name, self.burst_ratio, self.folder_ratio):
            self.cull_on.toggled.connect(w.setEnabled)
            w.setEnabled(self.cull_on.isChecked())
        self.kw_root = QLineEdit(s["xmp_keyword_root"])
        self.reject_label = QComboBox(); self.reject_label.setEditable(True)
        self.reject_label.addItems(["", "Red", "Yellow", "Green", "Blue", "Purple"]); self.reject_label.setCurrentText(s["xmp_reject_label"])
        self.sidecars = QCheckBox("Move .xmp and other sidecar files with their RAW"); self.sidecars.setChecked(s["move_sidecars"])
        self.jpegs = QCheckBox("Also move a JPEG shot together with the RAW (RAW+JPEG)"); self.jpegs.setChecked(s["move_paired_jpeg"])
        self.device = QComboBox(); self.device.addItems(["auto", "cuda", "xpu", "mps", "cpu"]); self.device.setCurrentText(s["device"])
        self.device.setToolTip("auto picks NVIDIA (cuda), then Intel Arc / Core Ultra graphics (xpu), then Apple (mps), then CPU")
        self.perf = QComboBox()
        self.perf.addItem("Automatic (light settings on a slow PC without a usable graphics card)", "auto")
        self.perf.addItem("Full quality always", "full")
        self.perf.addItem("Light - about twice as fast (1 keyframe per burst, smaller previews)", "light")
        self.perf.setCurrentIndex(max(0, self.perf.findData(s.get("performance_mode", "auto"))))
        self.precision = QComboBox()
        self.precision.addItem("Fast (half precision on the graphics card)", "auto")
        self.precision.addItem("Exact (full precision, slower)", "fp32")
        self.precision.setCurrentIndex(max(0, self.precision.findData(s.get("precision", "auto"))))
        self.batch = QSpinBox(); self.batch.setRange(0, 256); self.batch.setSpecialValueText("auto (by graphics memory)")
        self.batch.setValue(int(s.get("batch_size", 0) or 0))
        self.md_size = QComboBox()
        for label, v in (("auto (1280 on NVIDIA, 960 otherwise)", 0), ("640 - fastest, misses tiny birds", 640),
                         ("960", 960), ("1280 - finds the smallest subjects", 1280)):
            self.md_size.addItem(label, v)
        self.md_size.setCurrentIndex(max(0, self.md_size.findData(int(s.get("md_image_size", 0) or 0))))
        self.workers = QSpinBox(); self.workers.setRange(0, 64); self.workers.setSpecialValueText(f"auto ({cpu_workers({})})")
        self.workers.setValue(int(s.get("workers", 0) or 0))
        self.pc_on = QCheckBox("Keep a preview cache (second looks at a folder are many times faster)")
        self.pc_on.setChecked(bool(s.get("preview_cache", True)))
        self.pc_gb = QDoubleSpinBox(); self.pc_gb.setRange(0.5, 1000); self.pc_gb.setSuffix(" GB"); self.pc_gb.setDecimals(1)
        self.pc_gb.setSingleStep(1.0)
        self.pc_gb.setValue(float(s.get("preview_cache_gb", 4.0)))
        self.pc_gb.setToolTip("4 GB holds roughly 6,000-10,000 previews. Raise it if you revisit big shoots often.")
        self.pc_full = QComboBox()
        self.pc_full.addItem("Reset the cache (start again empty)", "reset")
        self.pc_full.addItem("Remove the oldest previews only", "oldest")
        self.pc_full.setCurrentIndex(max(0, self.pc_full.findData(s.get("preview_cache_full", "reset"))))
        self.pc_free = QLabel(self._free_text()); self.pc_free.setStyleSheet("color: gray")
        self.pc_clear = QPushButton(); self._cache_label()
        self.pc_clear.clicked.connect(self._clear_cache)
        self.full_res = QCheckBox("Focus check always reads full resolution (slower; only for very small subjects)")
        self.full_res.setChecked(bool(s.get("focus_full_res", False)))
        self.hybrid = QComboBox(); self.hybrid.addItems(["gemini", "claude"]); self.hybrid.setCurrentText(s["hybrid_cloud"])
        self.gmodel = QLineEdit(s["gemini_model"])
        self.cmodel = QLineEdit(s["claude_model"])

        form.addRow(QLabel("<b>Identification</b>"))
        form.addRow(self.adv_md)
        form.addRow(self.adv_bursts)
        form.addRow(self.adv_kf)
        form.addRow(self.adv_fallback)
        form.addRow(self.adv_gps)
        form.addRow(self.adv_tamil)
        form.addRow(QLabel("<b>Confidence</b>"))
        form.addRow("Species folder needs at least", self.sp_thr)
        form.addRow("Group folder needs at least", self.cat_thr)
        form.addRow("Species beats 'landscape' at", self.ovr_thr)
        form.addRow("Species folder names", self.name_fmt)
        form.addRow(QLabel("<b>MegaDetector</b>"))
        form.addRow("Model", self.md_model)
        form.addRow("Animal box needs at least", self.md_thr)
        form.addRow(self.md_empty)
        form.addRow(QLabel("<b>Bursts</b>"))
        form.addRow("Frames closer than", self.gap)
        form.addRow("Keyframes identified per burst", self.kf)
        form.addRow(QLabel("<b>Location</b>"))
        form.addRow("Checklist radius around GPS", self.radius)
        form.addRow("Own species list", frow)
        form.addRow(QLabel("<b>Focus check (off by default)</b>"))
        form.addRow(self.cull_on)
        form.addRow("Sharp / culled photos go", self.cull_mode)
        form.addRow("Sharp subfolder name", self.sharp_name)
        form.addRow("Culled subfolder name", self.culled_name)
        form.addRow("Cull below this share of the burst's sharpest", self.burst_ratio)
        form.addRow("Cull below this share of the folder's typical", self.folder_ratio)
        form.addRow(QLabel("<b>Keywords and files</b>"))
        form.addRow("Top keyword", self.kw_root)
        form.addRow("Colour label for rejects", self.reject_label)
        form.addRow(self.sidecars)
        form.addRow(self.jpegs)
        form.addRow(QLabel("<b>Engines</b>"))
        form.addRow("Offline device", self.device)
        form.addRow(QLabel("<b>Speed</b>"))
        form.addRow("Performance", self.perf)
        form.addRow("AI precision", self.precision)
        form.addRow("Photos per AI batch", self.batch)
        form.addRow("MegaDetector input size", self.md_size)
        form.addRow("CPU threads for decoding", self.workers)
        form.addRow(self.pc_on)
        form.addRow("Preview cache limit", self.pc_gb)
        form.addRow("When the limit is reached", self.pc_full)
        form.addRow("", self.pc_free)
        form.addRow("", self.pc_clear)
        form.addRow(self.full_res)
        tip = QLabel("To find out what limits speed on this PC, run benchmark.bat in the Vaanam folder (see README).")
        tip.setWordWrap(True); tip.setStyleSheet("color: gray")
        form.addRow(tip)
        form.addRow("Smart Hybrid uses", self.hybrid)
        form.addRow("Most photos sent to the cloud per run", self.hy_max)
        form.addRow(self.hy_hints)
        form.addRow("Gemini model", self.gmodel)
        form.addRow("Claude model", self.cmodel)
        form.addRow(QLabel("<b>Appearance</b>"))
        self.theme = QComboBox()
        self.theme.addItem("Dark (like Lightroom)", "dark"); self.theme.addItem("Light", "light")
        self.theme.setCurrentIndex(max(self.theme.findData(s.get("theme", "dark")), 0))
        self.text_size = QComboBox()
        sizes = ((0.9, "Small"), (1.0, "Normal"), (1.15, "Large"), (1.3, "Extra large"))
        for v, label in sizes:
            self.text_size.addItem(label, v)
        cur = float(s.get("text_scale", 1.0) or 1.0)
        self.text_size.setCurrentIndex(min(range(len(sizes)), key=lambda i: abs(sizes[i][0] - cur)))
        self.refphotos = QCheckBox("Show iNaturalist reference photos next to the AI's guesses")
        self.refphotos.setChecked(bool(s.get("reference_photos", True)))
        self.refphotos.setToolTip("Downloads one picture per look-alike species (once) so you can compare quickly")
        form.addRow("Theme", self.theme)
        form.addRow("Text size", self.text_size)
        form.addRow(self.refphotos)
        logo_btn = QPushButton("Logo and app icon...")
        logo_btn.setToolTip("Choose a logo or use your own picture: window, taskbar, shortcuts")
        logo_btn.clicked.connect(self._logo)
        form.addRow("", logo_btn)
        note = QLabel("API keys (eBird, Gemini, Claude) are set with the 'API keys' button in the top bar.")
        note.setWordWrap(True); note.setStyleSheet("color: gray")
        form.addRow(note)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _logo(self):
        main = self.parent()
        if main is not None and hasattr(main, "_logo_dialog"):
            main._logo_dialog()

    def _cache_label(self):
        try:
            mb = previewcache.size_bytes() / 1e6
        except Exception:
            mb = 0
        self.pc_clear.setText(f"Clear preview cache ({mb:,.0f} MB)")

    def _free_text(self) -> str:
        import shutil
        try:
            d = previewcache.cache_dir()
            probe = next((p for p in [d, *d.parents] if p.exists()), d)
            free = shutil.disk_usage(probe).free / 2**30
            return f"Cache folder: {d}  -  {free:,.0f} GB free on that drive"
        except Exception:
            return ""

    def _clear_cache(self):
        previewcache.clear()
        self._cache_label()

    def _pick_filter(self):
        f, _ = QFileDialog.getOpenFileName(self, "Species list (one scientific name per line)", "", "Text (*.txt)")
        if f:
            self.filter.setText(f)

    def values(self) -> dict:
        return {
            "species_threshold": self.sp_thr.value(), "category_threshold": self.cat_thr.value(),
            "override_threshold": self.ovr_thr.value(), "md_threshold": self.md_thr.value(),
            "md_model": self.md_model.currentText().strip() or "MDV5A",
            "keyframes_per_burst": self.kf.value(), "burst_gap_seconds": self.gap.value(),
            "gps_radius_km": self.radius.value(), "species_filter_file": self.filter.text().strip(),
            "cull_burst_ratio": self.burst_ratio.value(), "cull_folder_ratio": self.folder_ratio.value(),
            "xmp_keyword_root": self.kw_root.text().strip() or "Wildlife",
            "xmp_reject_label": self.reject_label.currentText().strip(),
            "move_sidecars": self.sidecars.isChecked(), "move_paired_jpeg": self.jpegs.isChecked(),
            "device": self.device.currentText(), "hybrid_cloud": self.hybrid.currentText(),
            "use_megadetector": self.adv_md.isChecked(), "burst_grouping": self.adv_bursts.isChecked(),
            "burst_keyframes": self.adv_kf.isChecked(), "cloud_fallback": self.adv_fallback.isChecked(),
            "use_gps": self.adv_gps.isChecked(), "show_tamil_names": self.adv_tamil.isChecked(),
            "precision": self.precision.currentData(), "performance_mode": self.perf.currentData(), "batch_size": self.batch.value(),
            "md_image_size": self.md_size.currentData(), "workers": self.workers.value(),
            "preview_cache": self.pc_on.isChecked(), "preview_cache_gb": self.pc_gb.value(),
            "preview_cache_full": self.pc_full.currentData(),
            "focus_full_res": self.full_res.isChecked(),
            "gemini_model": self.gmodel.text().strip(), "claude_model": self.cmodel.text().strip(),
            "culling": self.cull_on.isChecked(), "cull_mode": self.cull_mode.currentData(),
            "md_empty_to_landscapes": self.md_empty.isChecked(),
            "species_folder_format": self.name_fmt.currentData(),
            "hybrid_max_cloud": self.hy_max.value(), "hybrid_send_hints": self.hy_hints.isChecked(),
            "cull_sharp_folder": self.sharp_name.text().strip() or "Sharp",
            "cull_reject_folder": self.culled_name.text().strip() or "Culled",
            "theme": self.theme.currentData() or "dark", "text_scale": float(self.text_size.currentData() or 1.0),
            "reference_photos": self.refphotos.isChecked(),
        }


def _form(*rows, margins=(12, 10, 12, 12)) -> QWidget:
    """A panel body: label/widget rows (a None label spans the row)."""
    w = QWidget()
    f = QFormLayout(w)
    f.setContentsMargins(*margins)
    f.setVerticalSpacing(7)
    f.setLabelAlignment(Qt.AlignLeft)
    for label, widget in rows:
        if label is None:
            f.addRow(widget)
        else:
            lab = QLabel(label); lab.setObjectName("dim")
            f.addRow(lab, widget)
    return w


def _stack_form(*rows, margins=(12, 10, 12, 12)) -> QWidget:
    """A panel body with each label above its field, so long labels and long choices are never clipped."""
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(*margins)
    v.setSpacing(5)
    for label, widget in rows:
        if label is not None:
            lab = QLabel(label); lab.setObjectName("dim")
            v.addWidget(lab)
        v.addWidget(widget)
        if isinstance(widget, (QCheckBox, QLabel)):
            widget.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
    return w


FILES_HERE = "//files"     # explorer: "the photos directly in this folder" (before Identify)
START_PAGE = 19          # the start page is shown again once for 0.19 (it now asks for the cloud key)


def _px(v, default: int) -> int:
    """A size from Qt as a plain int (the test stand-in returns placeholders)."""
    return v if isinstance(v, int) else default


def _wide_button() -> QPushButton:
    """A button that takes the panel's width (its text is cut inside it, never widening the panel)."""
    b = QPushButton("")
    b.setStyleSheet("text-align: left; padding: 5px 10px;")
    b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    b.setMinimumHeight(34)
    return b


def _hbox(*widgets, stretch_first=True) -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6)
    for i, x in enumerate(widgets):
        h.addWidget(x, 1 if (i == 0 and stretch_first) else 0)
    return w


class RenameDialog(QDialog):
    """Give a folder's photos another species name: type to search, or type any name."""

    def __init__(self, names: list[str], folder: str, count: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Rename species")
        self.setMinimumWidth(420)
        v = QVBoxLayout(self)
        head = QLabel(f"<b>{folder.split('/')[-1]}</b> - {count} photo(s)")
        head.setWordWrap(True); v.addWidget(head)
        self.group = QComboBox()
        self.group.addItem("Bird", "Birds"); self.group.addItem("Mammal", "Mammals")
        if folder.startswith("Mammals"):
            self.group.setCurrentIndex(1)
        self.name = QComboBox(); self.name.setEditable(True); self.name.setInsertPolicy(QComboBox.NoInsert)
        self.name.addItems(names)
        self.name.setEditText("")
        comp = QCompleter(names, self)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setFilterMode(Qt.MatchContains)
        self.name.setCompleter(comp)
        self.name.lineEdit().setPlaceholderText("Type: common or scientific name, e.g. Malabar Grey Hornbill")
        f = QFormLayout(); f.addRow("Group", self.group); f.addRow("Species", self.name)
        v.addLayout(f)
        note = QLabel("The other name is filled in automatically. Photos already sorted are moved to the new folder "
                      "(Undo reverses it).")
        note.setWordWrap(True); note.setObjectName("dim"); v.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def folder(self) -> str:
        name = self.name.currentText().strip()
        return f"{self.group.currentData()}/{name}" if name else ""


class ReidentifyDialog(QDialog):
    """Identify again - with the same species list, a bigger one, none, or the cloud AI."""

    def __init__(self, s: dict, count: int, has_cloud: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Re-identify with AI")
        self.setMinimumWidth(420)
        v = QVBoxLayout(self)
        v.addWidget(QLabel(f"<b>{count} photo(s)</b> will be identified again."))
        place = s.get("place") or "no place chosen"
        self.scopes = {}
        box = QLabel("Species lists:"); box.setObjectName("dim"); v.addWidget(box)
        for key, text in (("anywhere", "No list - any species in the world (best for vagrants and odd birds)"),
                          ("same", f"The lists for {place} as a hint")):
            rb = QRadioButton(text); rb.setToolTip(text); self.scopes[key] = rb; v.addWidget(rb)
        self.scopes["anywhere"].setChecked(True)
        lab = QLabel("Identify with:"); lab.setObjectName("dim"); v.addWidget(lab)
        self.engine = QComboBox()
        self.engine.addItem("Same as before", "")
        self.engine.addItem("This PC (offline AI)", "offline")
        if has_cloud:
            self.engine.addItem("This PC + cloud for unsure photos", "hybrid")
            self.engine.addItem("Cloud AI (Gemini / Claude)", "cloud")
        v.addWidget(self.engine)
        self.has_cloud = has_cloud
        self.s = s
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Re-identify")
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def choice(self) -> tuple[str, str]:
        scope = next((k for k, rb in self.scopes.items() if rb.isChecked()), "same")
        engine = self.engine.currentData() or ""
        if engine == "cloud":
            from .capabilities import cloud_provider
            engine = cloud_provider(self.s) or ""
        return scope, engine


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.s = settings.load()
        previewcache.configure(self.s)
        import threading   # trim the preview cache to its limit without delaying the window
        threading.Thread(target=previewcache.prune, daemon=True).start()
        from .capabilities import cloud_allowed, cloud_provider, megadetector_available, offline_available
        self.offline_ok = offline_available()
        self.cloud_ok = cloud_allowed()
        if not self.cloud_ok and self.s.get("engine") in ("gemini", "claude", "hybrid"):
            self.s["engine"] = "offline"     # offline-only installation
        self.md_ok = self.offline_ok and megadetector_available()
        if not self.offline_ok and self.s.get("engine") in ("offline", "hybrid"):
            # online-only installation: use the cloud AI that has a key (Gemini if none yet)
            self.s["engine"] = cloud_provider(self.s) or "gemini"
        self.plan = None
        self._last_plan = None
        self._thread = None
        self.worker = None
        self._loaded_key = None
        self._current_folder = ""
        self._reviewing = False
        self._fx_items, self._fx_alts = [], []
        self.history = EditHistory()      # Ctrl+Z takes back corrections, newest first
        self.clock = ProgressClock()      # speed and time left in the status bar
        self.nav = NavHistory()           # back / forward through the sorted folders
        self.setWindowTitle(f"Vaanam {__version__}")
        self.setWindowIcon(gui_theme.app_icon(self.s))
        scr = QApplication.primaryScreen()
        avail = scr.availableGeometry() if scr is not None else None
        if avail is not None and avail.width() > 0:   # fit the screen (laptops at 125-150 % scaling)
            self.resize(min(1600, int(avail.width() * 0.94)), min(1000, int(avail.height() * 0.92)))
        else:
            self.resize(1500, 950)
        self.setMinimumSize(760, 520)     # every panel shrinks and wraps - the window never outgrows the screen
        QApplication.instance().installEventFilter(_WHEEL_GUARD)

        central = QWidget(); central.setObjectName("central")
        root = QVBoxLayout(central); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)
        root.addWidget(self._build_top_bar())
        root.addWidget(self._build_steps())
        split = QSplitter(Qt.Horizontal); split.setObjectName("mainSplit")
        split.setHandleWidth(6)
        split.setChildrenCollapsible(False)
        split.addWidget(self._build_left())
        split.addWidget(self._build_centre())
        split.addWidget(self._build_right())
        split.setStretchFactor(0, 0); split.setStretchFactor(1, 1); split.setStretchFactor(2, 0)
        self.split = split
        root.addWidget(split, 1)
        self.setCentralWidget(central)
        self._build_activity()          # docked at the bottom: keeps its height, drag its edge to resize
        try:
            self.logo.setPixmap(branding.qpixmap(self.s, 40))
        except Exception:
            pass
        self.setWindowTitle(f"{self.s.get('brand_title') or 'Vaanam'} {__version__}")
        self._build_status_bar()
        self._shortcuts()
        try:
            self._build_menu()
        except Exception:
            traceback.print_exc()
        self._restore_splits()
        self._busy(False)
        if self.input.text().strip():
            QTimer.singleShot(200, self._load_folder)
        self.left_scroll.setVisible(bool(self.s.get("show_left_panel", False)))   # the setup asks instead
        self._update_session()
        if self.s.get("setup_at_start", True) or not (self.s.get("setup_done") or self.s.get("welcome_done")):
            QTimer.singleShot(400, self._setup)
        QTimer.singleShot(2500, self._update_lists)     # your places' species lists: refreshed once a week
        QTimer.singleShot(4000, self._update_disk)      # how much disk space Vaanam uses

    def _restore_splits(self):
        """Panel sizes from last time (or sensible ones), always fitted to this window."""
        w = max(_px(self.width(), 1400), 760)
        sizes = [int(x) for x in (self.s.get("split_sizes") or []) if isinstance(x, (int, float))]
        if len(sizes) != 3 or sum(sizes) <= 0:
            left = min(max(int(w * 0.2), 240), 360)
            right = min(max(int(w * 0.22), 250), 380)
            sizes = [left, max(w - left - right, 300), right]
        else:
            scale = w / sum(sizes)
            sizes = [max(int(x * scale), 160) for x in sizes]
        self.split.setSizes(sizes)

    def _save_splits(self):
        try:
            self.s["split_sizes"] = [int(x) for x in self.split.sizes()]
            if self.log_dock.isVisible():
                self.s["log_height"] = _px(self.log_dock.height(), 170)
            settings.save(self.s)
        except Exception:
            pass

    # ================================================================ building
    def _build_top_bar(self):
        bar = QWidget(); bar.setObjectName("topBar"); bar.setFixedHeight(58)
        h = QHBoxLayout(bar); h.setContentsMargins(PAD, 6, PAD, 6); h.setSpacing(GAP)
        self.logo = _ClickLabel(); self.logo.setFixedSize(40, 40)
        self.logo.setToolTip("Change the logo and app icon")
        self.logo.setCursor(Qt.PointingHandCursor)
        self.logo.clicked.connect(self._logo_dialog)
        self.brand = QLabel(self.s.get("brand_title") or "Vaanam"); self.brand.setObjectName("brand")
        from .capabilities import install_mode
        kind = {"hybrid": "Hybrid install", "online": "Online install", "offline": "Offline install"}.get(
            install_mode(), "")
        sub = QLabel(f"வானம்  ·  wildlife RAW sorter  ·  {__version__}"
                     + (f"  ·  {kind}" if kind else ""))
        sub.setObjectName("brandSub")
        sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)    # shortens instead of widening the window
        sub.setToolTip("Hybrid: offline AI on this PC + cloud AI when a key is set.\n"
                       "Online: cloud AI only - add the offline AI with Identify > Install offline AI.")
        bw = QWidget(); bv = QVBoxLayout(bw); bv.setContentsMargins(0, 0, 0, 0); bv.setSpacing(0)
        bv.addWidget(self.brand); bv.addWidget(sub)
        bw.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        bw.setMinimumWidth(90)
        h.addWidget(self.logo)
        h.addWidget(bw, 1)
        self.mod_labels = []
        self.btn_preview = QPushButton("Identify"); self.btn_preview.setObjectName("primary")
        self.btn_preview.setToolTip("Group the bursts and identify the photos. Folders fill in as it goes. "
                                    "Nothing is copied or moved yet.")
        self.btn_apply = QPushButton("Finalise")
        self.btn_apply.setToolTip("When the folders look right: copy / move the photos into them, and let "
                                  "Vaanam learn from your corrections")
        self.btn_sort = QPushButton("Sort now"); self.btn_sort.setVisible(False)
        self.btn_cancel = QPushButton("Stop"); self.btn_cancel.setObjectName("danger")
        self.btn_undo = QPushButton("Undo")
        self.btn_undo.setToolTip("Put every file of the last finalised sort back")
        self.btn_open = QPushButton("Open folder")
        self.btn_open.setToolTip("Open the sorted folder in Explorer")
        self.btn_preview.clicked.connect(lambda: self._start("preview"))
        self.btn_apply.clicked.connect(self._finalise)
        self.btn_sort.clicked.connect(self._sort_now)
        self.btn_cancel.clicked.connect(self._cancel)
        self.btn_undo.clicked.connect(self._undo)
        self.btn_open.clicked.connect(self._open_output)
        for b in (self.btn_preview, self.btn_apply, self.btn_cancel, self.btn_undo, self.btn_open):
            b.setMinimumHeight(30)
            h.addWidget(b)
        return bar

    STEPS = (
        ("1  Identify", "Group the bursts and identify every photo"),
        ("2  Check species folders", "Open each species folder; fix a wrong one with 'Wrong species?' on the right"),
        ("3  Review unsure", "Go through the photos Vaanam was unsure about, with photos of each guess to compare"),
        ("4  Finalise", "Copy the photos into the folders and learn from your corrections"),
    )

    def _build_steps(self):
        bar = QWidget(); bar.setObjectName("stepBar")
        h = QHBoxLayout(bar); h.setContentsMargins(PAD, 4, PAD, 4); h.setSpacing(4)
        self.step_btns = []
        fns = (lambda: self._start("preview"), self._go_folders, self._review_start, self._finalise)
        for i, (title, tip) in enumerate(self.STEPS):
            b = QToolButton(); b.setText(title); b.setObjectName("step"); b.setToolTip(tip)
            b.setProperty("state", "")
            b.clicked.connect(fns[i])
            self.step_btns.append(b)
            h.addWidget(b)
            if i < len(self.STEPS) - 1:
                arrow = QLabel("›"); arrow.setObjectName("dim"); h.addWidget(arrow)
        self.step_note = QLabel("")
        self.step_note.setObjectName("dim")
        self.step_note.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        h.addSpacing(GAP)
        h.addWidget(self.step_note, 1)
        # this session in one line - photos, place, month - and the setup one click away
        self.session_label = QLabel(""); self.session_label.setObjectName("dim")
        self.session_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.session_label.setTextFormat(Qt.RichText)
        self.btn_session = QToolButton(); self.btn_session.setText("Change…"); self.btn_session.setObjectName("crumb")
        self.btn_session.setToolTip("Photos, place, month, species list and options - the setup (Ctrl+N)")
        self.btn_session.clicked.connect(lambda: self._setup(ask_keys=False))
        h.addWidget(self.session_label, 1)
        h.addWidget(self.btn_session)
        return bar

    def _update_session(self):
        import html
        from .geo import MONTHS
        s = self.s
        folder = Path(s.get("last_input") or "").name or "no photo folder"
        month = int(s.get("trip_month") or 0)
        place = (s.get("place") or "").split(",")[0] or "no place"
        when = MONTHS[month - 1][:3] if month else "any month"
        self.session_label.setText(f"📁 {html.escape(folder)}  ·  📍 {html.escape(place)}  ·  {when}")
        self.session_label.setToolTip(f"Photos: {s.get('last_input') or '-'}\nSorted into: "
                                      f"{s.get('output_folder') or 'Vaanam Sorted inside the photo folder'}\n"
                                      f"Place: {s.get('place') or 'none (the AI alone)'}\nMonth: "
                                      f"{MONTHS[month - 1] if month else 'any'}")

    def _setup(self, ask_keys=None):
        """The step-by-step setup: keys (first time), photos, place and month, species list, options, begin."""
        if self._thread is not None and self._thread.isRunning():
            self.status.setText("Wait for the current job to finish (or Stop it) before a new session.")
            return
        from .gui_setup import SetupWizard
        engines = []
        for i in range(self.engine.count()):
            item = self.engine.model().item(i)
            if item is None or item.isEnabled():
                engines.append((self.engine.itemData(i), self.engine.itemText(i)))
        try:
            dlg = SetupWizard(self.s, self, engines, cloud=self.cloud_ok, ask_keys=ask_keys)
        except Exception:
            self._log(traceback.format_exc())
            return
        dlg.exec()
        self.s.update(welcome_done=True, first_run_done=True, start_page_seen=START_PAGE)
        settings.save(self.s)
        self._apply_settings_to_widgets()
        if dlg.begin:
            QTimer.singleShot(50, lambda: self._start("preview"))

    def _apply_settings_to_widgets(self):
        """After the setup: the (hidden) settings panel and the window follow what was chosen."""
        s = self.s
        changed = self.input.text().strip() != (s.get("last_input") or "")
        self.input.setText(s.get("last_input", ""))
        self.output.setText(s.get("output_folder", ""))
        self.recursive.blockSignals(True); self.recursive.setChecked(bool(s.get("include_subfolders")))
        self.recursive.blockSignals(False)
        self.transfer.setCurrentIndex(max(0, self.transfer.findData(transfer_mode(s))))
        self.tag.setChecked(bool(s.get("write_xmp", True))); self.life.setChecked(bool(s.get("life_list")))
        self._sync_region()
        self._grey_cloud_engines()
        self.engine.setCurrentIndex(max(self.engine.findData(s.get("engine", "offline")), 0))
        self._update_key_state()
        self._update_session()
        if self.input.text().strip() and (changed or not self.model.all):
            self._load_folder(force=True)

    def _update_steps(self):
        if not hasattr(self, "step_btns"):
            return
        plan = self.plan or self._last_plan
        unsure = sum(1 for i in self.model.all if i.decision.status == "review") if plan is not None else 0
        finalised = plan is not None and bool(getattr(plan, "finalised", False))
        if plan is None:
            states, note = ["active", "", "", ""], "Press Identify (or Change… to choose the photos, place and month)."
        elif finalised:
            states, note = ["done", "done", "done", "done"], "Finalised. Corrections still move the sorted files."
        elif self._reviewing:
            states, note = ["done", "done", "active", ""], "Pick a guess, type a name, or Skip (it goes to Unclear and rejects)."
        elif unsure:
            states = ["done", "active", "next", ""]
            note = "Check the species folders, then review the unsure photos."
        else:
            states, note = ["done", "active", "done", "next"], "Check the species folders, then Finalise."
        self.step_btns[2].setText(self.STEPS[2][0] + (f"  ({unsure})" if unsure else ""))
        for b, st in zip(self.step_btns, states):
            b.setProperty("state", st)
            b.style().unpolish(b); b.style().polish(b)
        busy = self._thread is not None and self._thread.isRunning()
        self.step_btns[0].setEnabled(not busy)
        for b in self.step_btns[1:]:
            b.setEnabled(plan is not None and not busy)
        self.step_note.setText(note)

    ENGINE_NAMES = {
        "offline": "This PC (offline AI)",
        "hybrid": "This PC + cloud for unsure photos",
        "gemini": "Google Gemini (cloud)",
        "claude": "Anthropic Claude (cloud)",
    }

    def _build_left(self):
        s = self.s
        # --- 1. photos
        self.input = QLineEdit(s.get("last_input", "")); self.input.setPlaceholderText("Folder with your RAW photos")
        self.input.editingFinished.connect(self._load_folder)
        bin_ = QPushButton("Browse…"); bin_.clicked.connect(lambda: self._pick(self.input))
        self.output = QLineEdit(s.get("output_folder", ""))
        self.output.setPlaceholderText("(new folder 'Vaanam Sorted' inside the photo folder)")
        bout = QPushButton("Browse…"); bout.clicked.connect(lambda: self._pick(self.output))
        self.recursive = WrapCheck("Include subfolders"); self.recursive.setChecked(s["include_subfolders"])
        self.recursive.toggled.connect(lambda _x: self._load_folder(force=True))
        self.dest_hint = QLabel(""); self.dest_hint.setObjectName("dim"); self.dest_hint.setWordWrap(True)
        src = _stack_form(("Photo folder", _hbox(self.input, bin_)), ("Sort into", _hbox(self.output, bout)),
                          (None, self.recursive), (None, self.dest_hint))

        # --- 2. where: one box; matching places appear as you type
        from .gui_extras import PlaceBox
        self.place_box = PlaceBox(s)
        self.place_box.changed.connect(self._place_changed)
        loc = _stack_form((None, self.place_box))

        # --- 3. identify with
        self.engine = QComboBox()
        for key, _label in ENGINE_CHOICES:
            self.engine.addItem(self.ENGINE_NAMES.get(key, key), key)
            self.engine.setItemData(self.engine.count() - 1, _label, Qt.ToolTipRole)
        if not self.offline_ok:   # online-only installation: offline engines shown but greyed out
            for i in range(self.engine.count()):
                if self.engine.itemData(i) in ("offline", "hybrid"):
                    item = self.engine.model().item(i)
                    item.setEnabled(False)
                    item.setText(item.text() + "  (not installed)")
        self._grey_cloud_engines()
        self.engine.setCurrentIndex(max(self.engine.findData(s.get("engine", "offline")), 0))
        self.engine.currentIndexChanged.connect(lambda _i: self._engine_changed())
        self.key_state = QLabel(""); self.key_state.setObjectName("dim"); self.key_state.setWordWrap(True)
        b_key = QPushButton("Cloud AI key…"); b_key.clicked.connect(lambda: self._keys())
        b_key.setToolTip("Gemini (free key) or Claude: the cloud AI for unsure photos or for everything")
        self.use_jpeg = WrapCheck("Cloud check uses the JPEG shot with the RAW")
        self.use_jpeg.setToolTip("RAW+JPEG shooting: Vaanam identifies from the RAW (fastest). Photos sent to the "
                                 "cloud for a second opinion use the JPEG (more detail), and the JPEG is the "
                                 "fallback if a RAW cannot be read. JPEGs are never shown, copied or sorted.")
        self.use_jpeg.setChecked(bool(s.get("cloud_use_jpeg", True)))
        self.btn_cloud = QPushButton("Turn on cloud AI…")
        self.btn_cloud.setToolTip("This is an offline-only installation. Turn on Gemini / Claude as an option.")
        self.btn_cloud.clicked.connect(self._enable_cloud)
        self.btn_cloud.setVisible(not self.cloud_ok)
        self.btn_offline = QPushButton("Install offline AI…")
        self.btn_offline.setToolTip("Add BioCLIP 2 + MegaDetector to this online-only installation (about 10 GB)")
        self.btn_offline.clicked.connect(self._install_offline)
        self.btn_offline.setVisible(not self.offline_ok)
        rec = _stack_form(("Identify with", self.engine), (None, _hbox(self.key_state, b_key)),
                          (None, self.use_jpeg), (None, self.btn_offline), (None, self.btn_cloud))
        self._update_key_state()

        # --- 4. output
        self.transfer = QComboBox()
        self.transfer.addItem("Copy (originals untouched)", "copy")
        self.transfer.addItem("Move", "move")
        self.transfer.addItem("Keywords only (files stay put)", "none")
        self.transfer.setCurrentIndex(max(0, self.transfer.findData(transfer_mode(s))))
        self.tag = WrapCheck("Write species keywords (.xmp for Lightroom)"); self.tag.setChecked(s["write_xmp"])
        self.life = WrapCheck("Add sightings to my life list"); self.life.setChecked(bool(s.get("life_list", False)))
        self.cull_note = QLabel(""); self.cull_note.setObjectName("dim"); self.cull_note.setWordWrap(True)
        self._update_cull_note()
        bset = QPushButton("More settings…"); bset.clicked.connect(self._settings)
        out = _stack_form(("Files", self.transfer), (None, self.tag), (None, self.life), (None, self.cull_note),
                          (None, bset))

        body = QWidget(); body.setObjectName("leftPanel")
        v = QVBoxLayout(body); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        for title, w in (("1  Photos", src), ("2  Where were they taken?", loc), ("3  Identify", rec),
                         ("4  Output", out)):
            v.addWidget(Section(title, w, True))
        v.addStretch(1)
        for combo in (self.engine, self.transfer):   # shrink with the panel, never clip
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(6)
        scroll = QScrollArea(); scroll.setObjectName("leftScroll"); scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame); scroll.setWidget(body)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)   # if ever too narrow: scroll, never cut
        scroll.setMinimumWidth(200)
        self._left_width = 300
        self.left_scroll = scroll
        self._update_dest_hint()
        self.output.textChanged.connect(lambda _t: self._update_dest_hint())
        return scroll

    def _countries(self) -> list[str]:
        return list(self.s.get("countries") or [])

    def _add_country(self):
        pass

    def _remove_country(self):
        pass

    def _countries_changed(self):
        self._place_changed()

    def _place_changed(self):
        self.s["region_hint"] = self.s.get("place", "")
        settings.save(self.s)

    def _update_key_state(self):
        from .capabilities import cloud_provider
        prov = cloud_provider(self.s)
        if not self.cloud_ok:
            self.key_state.setText("Cloud AI: off (offline installation)")
        elif prov:
            self.key_state.setText(f"Cloud AI key: {prov.title()} ✓")
        else:
            self.key_state.setText("Cloud AI key: not set - unsure photos stay on this PC")

    def _build_centre(self):
        w = QWidget()
        v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        # explorer bar: back / forward / up and where you are (like a file explorer)
        nb = QWidget(); nb.setObjectName("navBar")
        nh = QHBoxLayout(nb); nh.setContentsMargins(PAD, 4, PAD, 4); nh.setSpacing(4)
        self.nav_back = QToolButton(); self.nav_back.setText("←"); self.nav_back.setToolTip("Back  (Alt+Left)")
        self.nav_fwd = QToolButton(); self.nav_fwd.setText("→"); self.nav_fwd.setToolTip("Forward  (Alt+Right)")
        self.nav_up = QToolButton(); self.nav_up.setText("↑"); self.nav_up.setToolTip("Up one folder  (Alt+Up)")
        for b in (self.nav_back, self.nav_fwd, self.nav_up):
            b.setObjectName("navButton"); nh.addWidget(b)
        self.nav_back.clicked.connect(self._nav_back)
        self.nav_fwd.clicked.connect(self._nav_forward)
        self.nav_up.clicked.connect(self._nav_upwards)
        self.crumbs = QWidget()
        self.crumb_lay = QHBoxLayout(self.crumbs); self.crumb_lay.setContentsMargins(GAP, 0, 0, 0)
        self.crumb_lay.setSpacing(2)
        self.crumbs.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        nh.addWidget(self.crumbs, 1)
        # what to show (was a strip of filter buttons) and a search box - on the same bar, like an explorer
        self.filter_combo = QComboBox(); self.filter_combo.setObjectName("filterCombo")
        for key, name in FILTERS:
            self.filter_combo.addItem("Show: " + ("All photos" if key == "all" else name), key)
            self.filter_combo.setItemData(self.filter_combo.count() - 1, FILTER_TIPS.get(key, ""), Qt.ToolTipRole)
        self.filter_combo.setToolTip("Which photos to show in this folder")
        self.filter_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.filter_combo.setMinimumContentsLength(16)
        self.filter_combo.currentIndexChanged.connect(
            lambda _i: self._set_filter(key=self.filter_combo.currentData() or "all"))
        nh.addWidget(self.filter_combo)
        self.search = QLineEdit(); self.search.setPlaceholderText("\U0001F50E  species (English / Tamil) or file…")
        self.search.setMinimumWidth(120); self.search.setMaximumWidth(240)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda t: self._set_filter(text=t))
        nh.addWidget(self.search)
        self.nav_bar = nb
        v.addWidget(nb)
        # what is in the open species folder, in plain words: names + how many photos and bursts
        self.folder_head = QLabel(""); self.folder_head.setObjectName("folderHead")
        self.folder_head.setWordWrap(True); self.folder_head.setTextFormat(Qt.RichText)
        self.folder_head.setVisible(False)
        v.addWidget(self.folder_head)

        # grid
        self.loader = ThumbLoader(workers=cpu_workers(self.s))
        self.model = PhotoModel(self.loader)
        self.model.tamil = self._tamil          # the search box finds Tamil names too
        self.delegate = ThumbDelegate(self.loader)
        self.grid = QListView(); self.grid.setObjectName("grid")
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setMovement(QListView.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.setSpacing(4)
        self.grid.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.grid.setMouseTracking(True)
        # drag photos onto a folder on the right (setMovement(Static) above switched dragging off)
        self.grid.setDragEnabled(True)
        self.grid.setDragDropMode(QAbstractItemView.DragOnly)
        self.grid.setDefaultDropAction(Qt.CopyAction)
        self.grid.setModel(self.model)
        self.grid.setItemDelegate(self.delegate)
        self.grid.selectionModel().selectionChanged.connect(lambda *_: self._selection_changed())
        self.grid.doubleClicked.connect(lambda _i: self._show_loupe())
        self.empty = QLabel("Choose your photos with File > New sorting session (Ctrl+N).\n"
                            "The photo folder opens here like a file explorer; then press Identify.")
        self.empty.setAlignment(Qt.AlignCenter); self.empty.setObjectName("dim"); self.empty.setWordWrap(True)
        self.loupe = LoupeView()
        self.stack = QStackedWidget()
        self.stack.addWidget(self.empty)   # 0
        self.stack.addWidget(self.grid)    # 1
        self.stack.addWidget(self.loupe)   # 2
        self.stack.addWidget(self._build_review())   # 3: review: sorter + photos of each guess
        from .gui_extras import SpeciesGallery
        self.gallery = SpeciesGallery()    # 4: folders explorer
        self.gallery.open_folder.connect(self._navigate)
        self.stack.addWidget(self.gallery)
        v.addWidget(self.stack, 1)

        # toolbar under the grid (wraps when narrow)
        tb, h = flow_bar()
        self.toolbar = tb
        self.view_folders = QToolButton(); self.view_folders.setText("▣  Folders  (F)")
        self.view_folders.setToolTip("The sorted folders, like a file explorer (back / forward above)")
        self.view_grid = QToolButton(); self.view_grid.setText("▦  All photos  (G)")
        self.view_loupe = QToolButton(); self.view_loupe.setText("▢  Loupe  (E)")
        for b in (self.view_folders, self.view_grid, self.view_loupe):
            b.setObjectName("viewToggle"); b.setCheckable(True); h.addWidget(b)
        self.view_gallery = self.view_folders           # (0.18 name)
        self.view_grid.setChecked(True)
        self.view_folders.clicked.connect(self._go_folders)
        self.view_grid.clicked.connect(self._show_all)
        self.view_loupe.clicked.connect(self._show_loupe)
        self.btn_zoom = QToolButton(); self.btn_zoom.setText("⌖  Zoom  (Z)")
        self.btn_zoom.setObjectName("viewToggle"); self.btn_zoom.setCheckable(True)
        self.btn_zoom.setToolTip("Loupe: zoom to the detected animal at 100 % (Z)")
        self.btn_zoom.toggled.connect(self._zoom_toggled)
        h.addWidget(self.btn_zoom)
        self.btn_compare = QToolButton(); self.btn_compare.setText("◫  Compare  (C)")
        self.btn_compare.setObjectName("viewToggle")
        self.btn_compare.setToolTip("Select 2-4 photos (or a burst) and compare them side by side, zoomed to the animal")
        self.btn_compare.clicked.connect(self._compare)
        h.addWidget(self.btn_compare)
        self.stack_toggle = QToolButton(); self.stack_toggle.setText("▤  Stack bursts")
        self.stack_toggle.setObjectName("viewToggle"); self.stack_toggle.setCheckable(True)
        self.stack_toggle.setChecked(bool(self.s.get("stack_bursts", True)))
        self.stack_toggle.setToolTip("Show each burst as one stacked thumbnail (click its ×N badge to open it). "
                                     "Changes to a closed stack apply to every frame in it.")
        self.stack_toggle.toggled.connect(self._stack_toggled)
        h.addWidget(self.stack_toggle)
        self.btn_review = QPushButton("Review unsure"); self.btn_review.setObjectName("primary")
        self.btn_review.setToolTip("Go through the photos Vaanam was unsure about, one at a time, with photos "
                                   "of each guess beside them (1/2/3 accept a guess, type a name, Space skips to Unclear)")
        self.btn_review.clicked.connect(self._review_start)
        h.addWidget(self.btn_review)
        self.count_label = QLabel(""); self.count_label.setObjectName("dim"); h.addWidget(self.count_label)
        sz = QWidget(); szh = QHBoxLayout(sz); szh.setContentsMargins(0, 0, 0, 0); szh.setSpacing(GAP)
        lab = QLabel("Size"); lab.setObjectName("dim"); szh.addWidget(lab)
        self.size_slider = QSlider(Qt.Horizontal); self.size_slider.setRange(140, 360); self.size_slider.setValue(210)
        self.size_slider.setFixedWidth(110)
        self.size_slider.valueChanged.connect(self._thumb_size)
        szh.addWidget(self.size_slider)
        h.addWidget(sz)
        v.addWidget(tb)
        self._thumb_size(self.size_slider.value())
        return w

    # ================================================================ folders explorer
    @staticmethod
    def _folder_display(path: str) -> str:
        leaf = path.split("/")[-1] if path else "Sorted"
        return {REVIEW_FOLDER: "Needs review", UNCLEAR_FOLDER: "Unclear and rejects"}.get(leaf, leaf.lstrip("_"))

    def _input_mode(self) -> bool:
        """Before Identify the explorer shows the photo folder itself; after, the sorted folders."""
        return self.plan is None and self._last_plan is None and not getattr(self, "_sorted_view", False)

    def _input_tree(self):
        """The photo folder and its subfolders -> the RAW files in each (subfolders included)."""
        root = Path(self.input.text().strip() or ".")
        tree: dict[str, list] = {"": []}
        for it in self.model.all:
            sd = getattr(it, "src_dir", None)
            if sd is None:
                try:
                    sd = Path(it.raw.path).parent.relative_to(root).as_posix()
                except ValueError:
                    sd = ""
                sd = "" if sd == "." else sd
                it.src_dir = sd
            tree[""].append(it)
            parts = [x for x in sd.split("/") if x]
            for i in range(1, len(parts) + 1):
                tree.setdefault("/".join(parts[:i]), []).append(it)
        return tree

    def _tree(self):
        if self._input_mode():
            return self._input_tree()
        return folder_tree(self.model.all, lambda f: base_folder(f, self.s))

    def _go_folders(self):
        if self._reviewing:
            self._review_end()
        self._navigate(self.nav.current or "", record=self.nav.current is None)

    def _navigate(self, path, record: bool = True):
        """Open a folder: groups (Birds, Mammals...) show their folders as cards, a species shows its photos."""
        path = path or ""
        tree = self._tree()
        files_of = path[:-len(FILES_HERE)] if path.endswith(FILES_HERE) else None
        if path not in tree and files_of is None:
            path = ""
        if self._input_mode():
            return self._navigate_input(path, tree, files_of, record)
        if record:
            self.nav.go(path)
        else:
            self.nav.current = path
        self._current_folder = path
        self.nav_bar.setVisible(True)
        for b in (self.view_folders, self.view_grid, self.view_loupe):
            b.setChecked(b is self.view_folders)
        self._update_folder_head(tree)
        if is_leaf(tree, path):
            self.model.set_filter(None, None, path)
            self.stack.setCurrentIndex(1)
            self._update_counts(); self._selection_changed()
        else:
            self.model.set_filter(None, None, path)
            self._fill_explorer(tree, path)
            self.stack.setCurrentIndex(4)
        self._update_nav()
        self._update_folder_actions()
        self._mark_folder_in_list(path)

    def _navigate_input(self, path, tree, files_of, record):
        """Before Identify: the photo folder like a file explorer - its subfolders as cards, then the photos."""
        if record:
            self.nav.go(path)
        else:
            self.nav.current = path
        self._current_folder = path
        self.nav_bar.setVisible(True)
        self.folder_head.setVisible(False)
        for b in (self.view_folders, self.view_grid, self.view_loupe):
            b.setChecked(b is self.view_folders)
        kids = children(tree, path) if files_of is None else []
        if files_of is not None or not kids:
            self.model.set_filter(None, None, ("src=" + files_of) if files_of is not None else ("src:" + path))
            self.stack.setCurrentIndex(1 if self.model.all else 0)
            self._update_counts(); self._selection_changed()
        else:
            cards = []
            here = [it for it in tree.get(path, []) if getattr(it, "src_dir", "") == path]
            if here:
                cards.append((path + FILES_HERE, f"Photos in this folder\n{len(here)} RAW file{'s' if len(here) != 1 else ''}", here[0], ""))
            for child in kids:
                members = tree[child]
                cards.append((child, f"{child.split('/')[-1]}\n{len(members)} RAW file{'s' if len(members) != 1 else ''}", members[0], child))
            self.gallery.fill_cards(cards)
            self.stack.setCurrentIndex(4)
        self._update_nav()
        self._update_folder_actions()

    def _fill_explorer(self, tree=None, path=None):
        if self._input_mode():
            return self._navigate(self._current_folder, record=False)
        from .tripreport import _cover
        tree = tree if tree is not None else self._tree()
        path = self._current_folder if path is None else path
        cards = []
        for child in children(tree, path):
            members = tree[child]
            name = self._folder_display(child)
            top = child.split("/")[0]
            d = members[0].decision
            if top in ("Birds", "Mammals") and child.count("/") == 1 and (d.common or d.scientific):
                tamil = self._tamil(d.scientific)
                lines = [d.common or d.scientific, tamil, d.scientific if d.common else "", shot_summary(members)]
            else:
                kids = children(tree, child)
                lines = [name, f"{len(kids)} species" if kids and top in ("Birds", "Mammals") else
                         (f"{len(kids)} folders" if kids and top not in LEAF_TOPS else ""), shot_summary(members)]
            cards.append((child, "\n".join(x for x in lines if x), _cover(members), child))
        self.gallery.fill_cards(cards)
        if not cards:
            self.status.setText("No sorted folders yet.")

    def _update_folder_head(self, tree=None):
        """Above the photos of a folder: its names and '24 photos: 3 bursts + 2 single shots'."""
        import html
        if self._input_mode():
            self.folder_head.setVisible(False)
            return
        tree = tree if tree is not None else self._tree()
        path = self._current_folder
        items = tree.get(path) or []
        if not path or not items or self._reviewing:
            self.folder_head.setVisible(False)
            return
        d = items[0].decision
        top = path.split("/")[0]
        if top in ("Birds", "Mammals") and path.count("/") == 1 and (d.common or d.scientific):
            tamil = self._tamil(d.scientific)
            names = (f"<b>{html.escape(d.common or d.scientific)}</b>"
                     + (f"&nbsp;&nbsp;<span style='font-size:115%'>{html.escape(tamil)}</span>" if tamil else "")
                     + (f"&nbsp;&nbsp;<i>{html.escape(d.scientific)}</i>" if d.common and d.scientific else ""))
        else:
            names = f"<b>{html.escape(self._folder_display(path))}</b>"
        self.folder_head.setText(f"{names}&nbsp;&nbsp;\u2014&nbsp;&nbsp;{html.escape(shot_summary(items))}")
        self.folder_head.setToolTip("A burst is two or more frames shot in a row; it counts once. "
                                    "Single shots are photos taken on their own.")
        self.folder_head.setVisible(True)

    def _update_nav(self):
        self.nav_back.setEnabled(bool(self.nav.back))
        self.nav_fwd.setEnabled(bool(self.nav.fwd))
        self.nav_up.setEnabled(bool(self._current_folder))
        while self.crumb_lay.count():
            item = self.crumb_lay.takeAt(0)
            if item.widget() is not None:          # hide first: deleteLater alone left it drawn for a moment
                item.widget().hide()
                item.widget().deleteLater()
        cur = self._current_folder
        files = cur.endswith(FILES_HERE)
        cur = cur[:-len(FILES_HERE)] if files else cur
        parts = [p for p in cur.split("/") if p]
        inp = self._input_mode()
        root = ("\U0001F4C1 " + (Path(self.input.text().strip()).name or "Photos")) if inp else "Sorted"
        for i in range(len(parts) + 1):
            target = "/".join(parts[:i])
            b = QToolButton(); b.setObjectName("crumb")
            b.setText((target.split("/")[-1] if inp else self._folder_display(target)) if i else root)
            b.clicked.connect(lambda _c=False, t=target: self._navigate(t))
            self.crumb_lay.addWidget(b)
            if i < len(parts) or files:
                sep = QLabel("›"); sep.setObjectName("dim"); self.crumb_lay.addWidget(sep)
        if files:
            lab = QLabel("photos here"); lab.setObjectName("dim"); self.crumb_lay.addWidget(lab)
        self.crumb_lay.addStretch(1)

    def _nav_back(self):
        p = self.nav.go_back()
        if p is not None:
            self._navigate(p, record=False)

    def _nav_forward(self):
        p = self.nav.go_forward()
        if p is not None:
            self._navigate(p, record=False)

    def _nav_upwards(self):
        cur = self._current_folder
        if cur.endswith(FILES_HERE):
            return self._navigate(cur[:-len(FILES_HERE)])
        up = NavHistory.up(cur)
        if up is not None:
            self._navigate(up)

    def _mark_folder_in_list(self, path):
        for i in range(self.folders.count()):
            it = self.folders.item(i)
            it.setSelected((it.data(Qt.UserRole) or "") == path)

    def _show_all(self):
        """Every photo of the shoot (no folder)."""
        self._current_folder = ""
        for b in (self.view_folders, self.view_grid, self.view_loupe):
            b.setChecked(b is self.view_grid)
        self.nav_bar.setVisible(True)
        self.folder_head.setVisible(False)
        self.model.set_filter(None, None, "")
        if self.model.all:
            self.stack.setCurrentIndex(1)
        self._update_counts(); self._update_folder_actions()

    def _build_right(self):
        # --- photo info
        self.i_file = QLabel("No photo selected"); self.i_file.setObjectName("fileTitle"); self.i_file.setWordWrap(True)
        self.i_species = QLabel(""); self.i_species.setObjectName("species"); self.i_species.setWordWrap(True)
        self.i_sci = QLabel(""); self.i_sci.setObjectName("sci"); self.i_sci.setWordWrap(True)
        self.i_conf = QProgressBar(); self.i_conf.setObjectName("confidence"); self.i_conf.setRange(0, 100)
        self.i_conf.setTextVisible(False); self.i_conf.setFixedHeight(6)
        self.i_conf_lab = QLabel(""); self.i_conf_lab.setObjectName("dim")
        self.i_rows = {}
        info = QWidget(); f = QFormLayout(info); f.setContentsMargins(PAD, 10, PAD, PAD); f.setVerticalSpacing(5)
        f.setRowWrapPolicy(QFormLayout.WrapLongRows)
        self.i_tamil = QLabel(""); self.i_tamil.setObjectName("tamil"); self.i_tamil.setWordWrap(True)
        self.i_tamil.setToolTip("Tamil name (shown in Vaanam only - folders and keywords stay English)")
        f.addRow(self.i_file); f.addRow(self.i_species); f.addRow(self.i_tamil); f.addRow(self.i_sci)
        f.addRow(self.i_conf); f.addRow(self.i_conf_lab)
        for key in ("Folder", "Why", "Engine", "Taken", "Burst", "Focus"):
            lab = QLabel(key); lab.setObjectName("dim")
            val = QLabel("–"); val.setWordWrap(True); val.setTextInteractionFlags(Qt.TextSelectableByMouse)
            val.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            self.i_rows[key] = val
            f.addRow(lab, val)
        self.i_rows["GPS"] = QLabel("")      # (not shown: the GPS in the photos is not used)

        # --- assign (photo by photo)
        self.dest = QComboBox(); self.dest.setEditable(True); self.dest.setInsertPolicy(QComboBox.NoInsert)
        self.dest.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.dest.setMinimumContentsLength(6)
        self.dest.setToolTip("Pick a folder, or type e.g.  Birds/Malabar Grey Hornbill (Ocyceros griseus)")
        self.btn_send = QPushButton("Send selected here"); self.btn_send.setObjectName("primary")
        self.btn_send.clicked.connect(lambda: self._edit("dest", self.dest.currentText().strip()))
        self.btn_keep = QPushButton("✓ Keeper  P"); self.btn_keep.setObjectName("flagKeep")
        self.btn_rej = QPushButton("✕ Reject  X"); self.btn_rej.setObjectName("flagReject")
        self.btn_rev = QPushButton("? Review  R"); self.btn_rev.setObjectName("flagReview")
        self.btn_unc = QPushButton("Unclear  U"); self.btn_unc.setObjectName("flagReview")
        self.btn_unc.setToolTip("No clear animal (only a wing, cut off): set aside in Unclear and rejects")
        self.btn_keep.clicked.connect(lambda: self._edit("focus", "keeper"))
        self.btn_rej.clicked.connect(lambda: self._edit("focus", "reject"))
        self.btn_rev.clicked.connect(lambda: self._edit("dest", REVIEW_FOLDER))
        self.btn_unc.clicked.connect(lambda: self._edit("dest", UNCLEAR_FOLDER))
        flags_w, flags = flow_bar("plain")
        flags.setContentsMargins(0, 0, 0, 0)
        for b in (self.btn_keep, self.btn_rej, self.btn_rev, self.btn_unc):
            flags.addWidget(b)
        self.guess_label = QLabel("AI's top guesses – click to accept:"); self.guess_label.setObjectName("dim")
        self.guess_label.setWordWrap(True)
        self.guess_btns = []
        guess_box = QWidget(); gv = QVBoxLayout(guess_box); gv.setContentsMargins(0, 0, 0, 0); gv.setSpacing(4)
        gv.addWidget(self.guess_label)
        for i in range(3):
            b = _wide_button(); b.setObjectName("chip")
            b.clicked.connect(lambda _c=False, i=i: self._accept_guess(i))
            self.guess_btns.append(b)
            gv.addWidget(b)
        self.assign_hint = QLabel("Press Identify first, then correct anything here.")
        self.assign_hint.setObjectName("dim"); self.assign_hint.setWordWrap(True)
        self.btn_reid_sel = QPushButton("Re-identify selected with AI…")
        self.btn_reid_sel.clicked.connect(lambda: self._reidentify(scope_items="selected"))
        assign = _stack_form((None, guess_box), (None, self.dest), (None, self.btn_send), (None, flags_w),
                             (None, self.btn_reid_sel), (None, self.assign_hint))
        self.assign_controls = [self.dest, self.btn_send, self.btn_keep, self.btn_rej, self.btn_rev, self.btn_unc,
                                self.btn_reid_sel, *self.guess_btns]

        # --- this folder: wrong species? three alternatives or type the name - every photo in it changes
        self.fx_title = QLabel("Open a species folder to check it."); self.fx_title.setObjectName("species")
        self.fx_title.setWordWrap(True)
        self.fx_sub = QLabel(""); self.fx_sub.setObjectName("dim"); self.fx_sub.setWordWrap(True)
        self.fx_start = QPushButton("Wrong species? Re-identify…"); self.fx_start.setObjectName("primary")
        self.fx_start.setToolTip("Three other species the AI considered for these photos - or type the right "
                                 "one. Every RAW in the folder is changed together.")
        self.fx_start.clicked.connect(self._fx_begin)
        self.fx_box = QWidget()
        fb = QVBoxLayout(self.fx_box); fb.setContentsMargins(0, 0, 0, 0); fb.setSpacing(GAP)
        self.fx_pick = QLabel(""); self.fx_pick.setObjectName("dim"); self.fx_pick.setWordWrap(True)
        fb.addWidget(self.fx_pick)
        self.fx_opts = []
        for i in range(3):
            b = _wide_button(); b.setObjectName("chip")
            b.clicked.connect(lambda _c=False, i=i: self._fx_choose(i))
            self.fx_opts.append(b); fb.addWidget(b)
        self.fx_ask = QPushButton("Ask the AI again (no location limit)")
        self.fx_ask.setToolTip("The AI looks at the sharpest photos of this folder again, without any species "
                               "list, and suggests other species")
        self.fx_ask.clicked.connect(self._fx_ask_ai)
        fb.addWidget(self.fx_ask)
        self.fx_group = QComboBox(); self.fx_group.addItem("Bird", "Birds"); self.fx_group.addItem("Mammal", "Mammals")
        self.fx_name = QComboBox(); self.fx_name.setEditable(True); self.fx_name.setInsertPolicy(QComboBox.NoInsert)
        self.fx_name.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.fx_name.setMinimumContentsLength(6)
        self.fx_name.lineEdit().setPlaceholderText("or type the species…")
        self.fx_name.lineEdit().returnPressed.connect(self._fx_typed)
        fx_ok = QPushButton("Use this name"); fx_ok.clicked.connect(self._fx_typed)
        fx_look = QPushButton("See photos"); fx_look.clicked.connect(self._fx_lookup)
        fx_look.setToolTip("Photos of the typed (or current) species, downloaded from iNaturalist")
        fb.addWidget(_hbox(self.fx_group, self.fx_name))
        fb.addWidget(_hbox(fx_ok, fx_look, stretch_first=False))
        self.fx_unclear = QPushButton("None - move all to Unclear and rejects")
        self.fx_unclear.clicked.connect(lambda: self._fx_apply(UNCLEAR_FOLDER, "Unclear and rejects"))
        fb.addWidget(self.fx_unclear)
        self.fx_box.setVisible(False)
        fix = _stack_form((None, self.fx_title), (None, self.fx_sub), (None, self.fx_start), (None, self.fx_box))

        # --- destination folders with counts (click to open; drop photos on a species)
        try:
            from .gui_extras import FolderDropList
            self.folders = FolderDropList()
            self.folders.dropped.connect(self._drop_on_folder)
            self.folders.setToolTip("Click a folder to open it. Drag photos from the grid onto a species "
                                    "to file them there. Right-click for more.")
        except Exception:
            traceback.print_exc()
            self.folders = QListWidget()
        self.folders.setMinimumHeight(200)
        self.folders.setWordWrap(True)
        self.folders.setTextElideMode(Qt.ElideNone)
        self.folders.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.folders.itemClicked.connect(self._folder_clicked)
        self.folders.setContextMenuPolicy(Qt.CustomContextMenu)
        self.folders.customContextMenuRequested.connect(self._folder_menu)
        fw = QWidget(); fv = QVBoxLayout(fw); fv.setContentsMargins(PAD, GAP, PAD, PAD)
        fv.addWidget(self.folders)

        body = QWidget(); body.setObjectName("rightPanel")
        v = QVBoxLayout(body); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        self.sec_folder = Section("This folder", fix, True)
        v.addWidget(self.sec_folder)
        v.addWidget(Section("Photo", info, True))
        v.addWidget(Section("Assign", assign, True))
        v.addWidget(Section("Folders", fw, True))
        v.addStretch(1)
        scroll = QScrollArea(); scroll.setObjectName("rightScroll"); scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame); scroll.setWidget(body); scroll.setMinimumWidth(250)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.right_scroll = scroll
        self._update_folder_actions()
        return scroll

    def _build_activity(self):
        """The Activity log: a panel docked at the bottom. It keeps its height while you work; drag its top
        edge to make it taller or shorter. Hidden until you open it (or something goes wrong)."""
        self.logbox = QPlainTextEdit(); self.logbox.setObjectName("activity"); self.logbox.setReadOnly(True)
        self.logbox.setMaximumBlockCount(5000)
        self.logbox.setMinimumHeight(50)
        dock = QDockWidget("Activity", self)
        dock.setObjectName("activityDock")
        dock.setAllowedAreas(Qt.BottomDockWidgetArea)
        dock.setFeatures(QDockWidget.DockWidgetClosable)
        dock.setWidget(self.logbox)
        dock.visibilityChanged.connect(self._dock_visibility)
        self.addDockWidget(Qt.BottomDockWidgetArea, dock)
        dock.hide()
        self.log_dock = dock
        return dock

    def _build_status_bar(self):
        """The slim bottom line: what is happening, progress, time elapsed and left. One line, fixed height."""
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        sb.setFixedHeight(26)
        self.status = QLabel("Ready"); self.summary = QLabel("")
        self.status.setWordWrap(False)                      # one line: the bar never changes height
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.status.setTextInteractionFlags(Qt.NoTextInteraction)
        self.bar = QProgressBar(); self.bar.setObjectName("mainProgress")
        self.bar.setFixedWidth(220); self.bar.setFixedHeight(14)
        self.bar.setTextVisible(True); self.bar.setFormat("%p%"); self.bar.setAlignment(Qt.AlignCenter)
        self.bar_lab = QLabel("")
        self.btn_log = QToolButton(); self.btn_log.setText("Activity \u25b4"); self.btn_log.setCheckable(True)
        self.btn_log.setObjectName("viewToggle")
        self.btn_log.toggled.connect(self._toggle_log)
        self.btn_log.setToolTip("The Activity log: details of the run (Ctrl+L)")
        sb.addWidget(self.status, 1)
        self.lists_label = QLabel(""); self.lists_label.setObjectName("dim")
        self.lists_label.setToolTip("Vaanam keeps the species lists of your places and their countries and "
                                    "refreshes them once a week, in the background")
        self.disk_label = _ClickLabel(""); self.disk_label.setObjectName("dim")
        self.disk_label.setCursor(Qt.PointingHandCursor)
        self.disk_label.setToolTip("Disk space used by Vaanam - click for details and to free space")
        self.disk_label.clicked.connect(self._disk_info)
        sb.addPermanentWidget(self.disk_label)
        sb.addPermanentWidget(self.lists_label)
        sb.addPermanentWidget(self.summary)
        sb.addPermanentWidget(self.bar_lab)
        sb.addPermanentWidget(self.bar)
        sb.addPermanentWidget(self.btn_log)
        # copyright and terms: top right of the window
        self.copyright = _ClickLabel(f"{COPYRIGHT}  \u00b7  free software (GPL v3)  ")
        self.copyright.setObjectName("dim")
        self.copyright.setCursor(Qt.PointingHandCursor)
        self.copyright.setToolTip("About Vaanam, its licence and disclaimer")
        self.copyright.clicked.connect(self._about)
        self.menuBar().setCornerWidget(self.copyright, Qt.TopRightCorner)

    def _shortcuts(self):
        def sc(key, fn):
            QShortcut(QKeySequence(key), self, activated=fn)

        def rv(fn_review, fn_else):
            return lambda: fn_review() if self._reviewing else fn_else()
        sc("G", self._show_all)
        sc("F", self._go_folders)
        sc("E", self._show_loupe)
        sc("Return", rv(lambda: None, self._show_loupe))
        sc("Escape", rv(self._review_end, self._escape))
        sc("Space", rv(self._review_skip, lambda: None))
        sc("Backspace", rv(lambda: self._review_step(-1), self._nav_upwards))
        sc("Alt+Left", self._nav_back)
        sc("Alt+Right", self._nav_forward)
        sc("Alt+Up", self._nav_upwards)
        sc("S", self._toggle_current_stack)
        sc("P", lambda: self._edit("focus", "keeper"))
        sc("X", lambda: self._edit("focus", "reject"))
        sc("R", lambda: self._edit("dest", REVIEW_FOLDER))
        sc("U", rv(self._review_skip, lambda: self._edit("dest", UNCLEAR_FOLDER)))
        sc("Right", rv(lambda: self._review_step(1), lambda: self._step(1)))
        sc("Left", rv(lambda: self._review_step(-1), lambda: self._step(-1)))
        sc("Ctrl+A", self.grid.selectAll)
        sc("V", self._open_viewer)
        sc("Z", lambda: self.btn_zoom.toggle())
        sc("C", self._compare)
        sc("Y", self._go_folders)
        sc("Ctrl+Z", self._undo_edit)
        sc("Ctrl+L", self.btn_log.toggle)
        for i in range(3):
            sc(str(i + 1), lambda i=i: self._review_accept(i) if self._reviewing else self._accept_guess(i))

    def _build_menu(self):
        """File, Edit, View, Tools, Options, About - like any Windows program. Keys shown on the right."""
        from PySide6.QtGui import QAction, QActionGroup
        mb = self.menuBar()
        mb.clear()

        def act(menu, text, fn, key="", tip="", shortcut="", checkable=False, checked=False):
            a = QAction(text + (f"\t{key}" if key else ""), self)
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))      # only keys no other shortcut uses
            if tip:
                a.setStatusTip(tip); a.setToolTip(tip)
            a.setCheckable(checkable)
            if checkable:
                a.setChecked(checked)
                a.toggled.connect(fn)
            else:
                a.triggered.connect(lambda _c=False: fn())
            menu.addAction(a)
            return a

        f = mb.addMenu("&File")
        act(f, "New sorting session…", lambda: self._setup(ask_keys=False), shortcut="Ctrl+N",
            tip="Photos, place and month, species list, options - step by step")
        act(f, "Open photo folder…", lambda: self._pick(self.input), shortcut="Ctrl+O",
            tip="Choose the folder with your RAW photos")
        act(f, "Sort into folder…", lambda: self._pick(self.output), tip="Where the sorted folders go")
        act(f, "Open sorted folder", self._open_output, tip="Show the sorted folders in Explorer")
        f.addSeparator()
        act(f, "Identify", lambda: self._start("preview"), shortcut="F5", tip="Step 1: identify every photo")
        act(f, "Finalise", self._finalise, tip="Step 4: copy the photos into their folders and learn")
        act(f, "Stop", self._cancel)
        act(f, "Undo last sort", self._undo, tip="Put every file of the last finalised sort back")
        f.addSeparator()
        act(f, "Trip report…", self._trip_report, tip="A web page of this shoot to share")
        f.addSeparator()
        act(f, "Exit", self.close, shortcut="Ctrl+Q")

        e = mb.addMenu("&Edit")
        act(e, "Undo last correction", self._undo_edit, key="Ctrl+Z")
        act(e, "Select all photos", self.grid.selectAll, key="Ctrl+A")
        e.addSeparator()
        act(e, "Mark keeper", lambda: self._edit("focus", "keeper"), key="P")
        act(e, "Mark reject", lambda: self._edit("focus", "reject"), key="X")
        act(e, "Send to Needs review", lambda: self._edit("dest", REVIEW_FOLDER), key="R")
        act(e, "Send to Unclear and rejects", lambda: self._edit("dest", UNCLEAR_FOLDER), key="U")
        e.addSeparator()
        act(e, "Wrong species? Re-identify this folder…", self._fx_begin)
        act(e, "Re-identify selected photos with AI…", lambda: self._reidentify(scope_items="selected"))

        v = mb.addMenu("&View")
        act(v, "Folders", self._go_folders, key="F")
        act(v, "All photos", self._show_all, key="G")
        act(v, "Loupe", self._show_loupe, key="E")
        act(v, "Zoom to the animal", lambda: self.btn_zoom.toggle(), key="Z")
        act(v, "Compare selected", self._compare, key="C")
        act(v, "Review unsure photos", self._review_start)
        v.addSeparator()
        act(v, "Back", self._nav_back, key="Alt+Left")
        act(v, "Forward", self._nav_forward, key="Alt+Right")
        act(v, "Up one folder", self._nav_upwards, key="Alt+Up")
        v.addSeparator()
        act(v, "Activity panel", self.btn_log.toggle, key="Ctrl+L")
        act(v, "Settings panel (left)", self._toggle_left, checkable=True,
            checked=bool(self.s.get("show_left_panel", False)))
        theme = v.addMenu("Theme")
        g = QActionGroup(self); g.setExclusive(True)
        self.theme_actions = {}
        for key, label in (("dark", "Dark"), ("light", "Light")):
            a = QAction(label, self); a.setCheckable(True); a.setChecked(self.s.get("theme", "dark") == key)
            a.triggered.connect(lambda _c=False, k=key: self._set_look(theme=k))
            g.addAction(a); theme.addAction(a); self.theme_actions[key] = a
        size = v.addMenu("Text size")
        g2 = QActionGroup(self); g2.setExclusive(True)
        cur = float(self.s.get("text_scale", 1.0) or 1.0)
        for val, label in ((0.9, "Small"), (1.0, "Normal"), (1.15, "Large"), (1.3, "Extra large")):
            a = QAction(label, self); a.setCheckable(True); a.setChecked(abs(cur - val) < 0.05)
            a.triggered.connect(lambda _c=False, x=val: self._set_look(scale=x))
            g2.addAction(a); size.addAction(a)

        tl = mb.addMenu("&Tools")
        act(tl, "RAW viewer", self._open_viewer, key="V")
        act(tl, "Life List…", self._life_list, tip="Year and trip lists, map, eBird export")
        act(tl, "Trip report…", self._trip_report)
        act(tl, "Corrections log…", self._learning_log, tip="What you corrected and what Vaanam learned")
        act(tl, "Species lists…", self._lists_info, tip="The species lists of your places kept in Vaanam")
        act(tl, "Disk space…", self._disk_info, tip="How much space Vaanam uses; delete the review photos")
        act(tl, "Error logs…", self._open_error_logs, tip="The error log (always on): one file per day")

        o = mb.addMenu("&Options")
        eng = o.addMenu("Identify with")
        g3 = QActionGroup(self); g3.setExclusive(True)
        self.engine_actions = []
        for i in range(self.engine.count()):
            item = self.engine.model().item(i)
            a = QAction(self.engine.itemText(i), self); a.setCheckable(True)
            a.setEnabled(item.isEnabled() if item is not None else True)
            a.setChecked(i == self.engine.currentIndex())
            a.triggered.connect(lambda _c=False, i=i: self.engine.setCurrentIndex(i))
            g3.addAction(a); eng.addAction(a); self.engine_actions.append(a)
        self.engine.currentIndexChanged.connect(self._sync_engine_menu)
        act(o, "Keys (eBird, Gemini, Claude)…", lambda: self._keys())
        act(o, "Where and when the photos were taken…", lambda: self._setup(ask_keys=False),
            tip="The place and month whose species lists guide the AI")
        o.addSeparator()
        act(o, "Show Tamil names", lambda on: self._toggle_setting("show_tamil_names", on), checkable=True,
            checked=bool(self.s.get("show_tamil_names", True)))
        act(o, "Put frames without a clear animal in Unclear and rejects",
            lambda on: self._toggle_setting("unclear_folder", on), checkable=True,
            checked=bool(self.s.get("unclear_folder", True)))
        act(o, "Check every burst frame (slower, more thorough)",
            lambda on: self._toggle_setting("check_every_frame", on), checkable=True,
            checked=bool(self.s.get("check_every_frame", True)))
        act(o, "Learn from my corrections", lambda on: self._toggle_setting("learn_from_corrections", on),
            checkable=True, checked=bool(self.s.get("learn_from_corrections", True)))
        act(o, "Run the photo work in a separate process (recommended)",
            lambda on: self._toggle_setting("worker_process", on), checkable=True,
            checked=bool(self.s.get("worker_process", True)))
        act(o, "Reference photos next to the AI's guesses", lambda on: self._toggle_setting("reference_photos", on),
            checkable=True, checked=bool(self.s.get("reference_photos", True)))
        o.addSeparator()
        act(o, "Update species lists now", lambda: self._update_lists(force=True),
            tip="Download your places' species lists again (otherwise once a week)")
        act(o, "Create a desktop shortcut", self._desktop_shortcut)
        act(o, "Logo and app icon…", self._logo_dialog)
        act(o, "More settings…", self._settings, tip="Confidence levels, bursts, focus check, speed, folder names")

        h = mb.addMenu("&About")
        act(h, "User guide", lambda: self._open_doc("docs/USER-GUIDE.md"))
        act(h, "What's new", lambda: self._open_doc("CHANGELOG.md"))
        act(h, "Setup, step by step (with keys)…", lambda: self._setup(ask_keys=True))
        h.addSeparator()
        act(h, "Check for updates…", self._check_updates, tip="Look for a newer Vaanam on GitHub")
        act(h, "Report a problem…", self._report_problem,
            tip="Open a GitHub issue with the version and the end of the error log filled in")
        h.addSeparator()
        act(h, "Licence (GNU GPL v3)", lambda: self._open_doc("LICENSE"))
        act(h, "Third-party notices", lambda: self._open_doc("THIRD-PARTY-NOTICES.md"))
        act(h, "About Vaanam", self._about)

    def _toggle_left(self, on):
        self.s["show_left_panel"] = bool(on)
        settings.save(self.s)
        self.left_scroll.setVisible(bool(on) and not self._reviewing)

    # ---- disk space
    def _update_disk(self):
        from . import storage
        from .gui_widgets import run_bg

        def done(u):
            self._disk = u
            self.disk_label.setText(f"Vaanam: {storage.human(u['total'])}  ")
        run_bg(self, storage.usage, done, lambda _m: None)

    def _disk_info(self):
        from html import escape as html_escape

        from . import storage
        u = storage.usage()
        self._disk = u
        rows = "".join(f"<tr><td>{html_escape(name)}</td><td align=right>{storage.human(n)}</td></tr>"
                       for _k, name, n, _f in u["parts"])
        box = QMessageBox(self); box.setWindowTitle("Disk space used by Vaanam"); box.setTextFormat(Qt.RichText)
        box.setText(f"<table cellspacing=6>{rows}<tr><td><b>Total</b></td><td align=right><b>"
                    f"{storage.human(u['total'])}</b></td></tr></table>"
                    "<p>The photos of each guess are downloaded for review and deleted after Finalise "
                    "(Options in the setup). The species index is never deleted.</p>")
        b_rev = box.addButton("Delete review photos", QMessageBox.ActionRole)
        b_prev = box.addButton("Clear preview cache", QMessageBox.ActionRole)
        box.addButton("Close", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is b_rev:
            n = storage.clear_review_photos()
            self.status.setText(f"Review photos deleted - {storage.human(n)} freed.")
        elif box.clickedButton() is b_prev:
            n = storage.clear_previews()
            self.status.setText(f"Preview cache cleared - {storage.human(n)} freed.")
        self._update_disk()

    def _sync_engine_menu(self, i):
        for j, a in enumerate(getattr(self, "engine_actions", [])):
            a.setChecked(j == i)

    def _set_look(self, theme=None, scale=None):
        """Theme and text size, straight away (View menu)."""
        if theme:
            self.s["theme"] = theme
        if scale:
            self.s["text_scale"] = float(scale)
        settings.save(self.s)
        self._apply_branding()
        for k, a in getattr(self, "theme_actions", {}).items():
            a.setChecked(k == self.s.get("theme", "dark"))

    def _toggle_setting(self, key, on):
        self.s[key] = bool(on)
        settings.save(self.s)
        if key == "show_tamil_names":
            self._refresh_folders(); self._show_info(self._current()); self._update_folder_actions()
            if on:
                self._fetch_tamil()
        self.status.setText("Saved. " + ("It applies from the next Identify." if key in
                                         ("unclear_folder", "check_every_frame", "learn_from_corrections") else ""))

    def _focus_countries(self):
        self.left_scroll.setVisible(True)
        self.left_scroll.ensureWidgetVisible(self.place_box)
        self.place_box.line.setFocus()

    def _open_doc(self, rel):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        from . import APP_DIR
        path = APP_DIR / rel
        if sys.platform.startswith("win") and not path.suffix:     # LICENSE has no extension: use Notepad
            try:
                subprocess.Popen(["notepad.exe", str(path)])
                return
            except OSError:
                pass
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _update_lists(self, force: bool = False):
        """The species lists of your recent places (and their countries): refreshed once a week in the
        background at startup - a sort never waits for a download. They are never deleted."""
        from . import worldlists
        if getattr(self, "_lists_busy", False):
            return
        if not force and not worldlists.needs_update(self.s):
            return
        import threading
        self._lists_busy = True
        sig = _ListSignals(self)
        self._list_sig = sig
        sig.msg.connect(self.lists_label.setText)
        sig.log.connect(self._log)
        sig.done.connect(self._lists_done)
        s_copy = dict(self.s)

        def work():
            try:
                res = worldlists.update(s_copy, log=sig.log.emit, force=force,
                                        progress=lambda d, n, m: sig.msg.emit(f"{m}  {d}/{n}"))
            except Exception as e:
                res = {"updated": 0, "kept": 0, "failed": [str(e)]}
            sig.done.emit({**res, "lists_updated": s_copy.get("lists_updated", 0)})
        self.lists_label.setText("Species lists: updating…")
        threading.Thread(target=work, daemon=True, name="vaanam-lists").start()   # never blocks closing

    def _lists_done(self, res):
        self._lists_busy = False
        if res.get("lists_updated"):
            self.s["lists_updated"] = res["lists_updated"]
            settings.save(self.s)
        self.lists_label.setText("")
        if res.get("updated"):
            self.status.setText(f"Species lists of your places updated ({res['updated']}).")
        elif res.get("failed"):
            self.status.setText("Species lists could not be updated (no internet?) - the saved ones are used.")

    def _lists_info(self):
        from datetime import datetime

        from . import worldlists
        rows = worldlists.status()
        when = float(self.s.get("lists_updated", 0) or 0)
        lines = ["<table cellspacing=6><tr><th align=left>List</th><th align=right>Species</th>"
                 "<th align=left>Updated</th></tr>"]
        for name, n, age in rows:
            lines.append(f"<tr><td>{name}</td><td align=right>{n:,}</td><td>"
                         + ("not yet" if age is None else ("today" if age < 1 else f"{age:.0f} days ago"))
                         + "</td></tr>")
        if not rows:
            lines.append("<tr><td colspan=3>None yet - choose a place in the setup (Change… at the top).</td></tr>")
        lines.append("</table><p>For each place: the species recorded around it in the trip's month and the "
                     "months either side (migrants included), those recorded there at other times, eBird's list "
                     "of the district (with an eBird key) and the country's list as the fallback - iNaturalist "
                     "research-grade sightings. Only a hint: the AI decides. Refreshed once a week when Vaanam "
                     "starts; never deleted.</p>"
                     + (f"<p style='color:gray'>Last full update: {datetime.fromtimestamp(when):%d %b %Y %H:%M}</p>"
                        if when else ""))
        box = QMessageBox(self); box.setWindowTitle("Species lists"); box.setTextFormat(Qt.RichText)
        box.setText("".join(lines))
        b_up = box.addButton("Update now", QMessageBox.ActionRole)
        box.addButton("Close", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is b_up:
            self._update_lists(force=True)

    def _check_updates(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from . import updates
        self.status.setText("Looking for a newer Vaanam…")

        def done(r):
            if r.get("private"):
                msg = ("The Vaanam repository is private, so this check needs you signed in to GitHub. "
                       "Open the Releases page in your browser?")
                if QMessageBox.question(self, "Updates", msg) == QMessageBox.Yes:
                    QDesktopServices.openUrl(QUrl(updates.RELEASES))
            elif r.get("error"):
                self.status.setText(f"Could not check for updates ({r['error']}).")
            elif updates.is_newer(r.get("version", ""), __version__):
                if QMessageBox.question(self, "Updates", f"Vaanam {r['version']} is available (you have "
                                        f"{__version__}).\n\nOpen the download page?") == QMessageBox.Yes:
                    QDesktopServices.openUrl(QUrl(r.get("url") or updates.RELEASES))
            else:
                self.status.setText(f"Vaanam {__version__} is the newest version.")
        run_bg(self, updates.latest, done, lambda m: self.status.setText(f"Could not check for updates ({m})."))

    def _report_problem(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from . import updates
        QDesktopServices.openUrl(QUrl(updates.issue_url(__version__, updates.log_tail())))
        self.status.setText("A new GitHub issue is open in your browser - add what happened and send it.")

    def _after_crash(self, details: str):
        """Vaanam did not close normally last time: say so and where the log is."""
        box = QMessageBox(self)
        box.setWindowTitle("Vaanam")
        box.setIcon(QMessageBox.Warning)
        box.setText("Vaanam did not close normally last time.\n\nWhat happened is saved in the error log "
                    "(Error logs folder). If it keeps happening, send the newest log file to Varun.")
        if details:
            box.setDetailedText(details)
        b_open = box.addButton("Open error logs", QMessageBox.ActionRole)
        box.addButton("OK", QMessageBox.AcceptRole)
        box.exec()
        if box.clickedButton() is b_open:
            self._open_error_logs()

    def _open_error_logs(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from . import errorlog
        errorlog.DIR.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(errorlog.DIR)))

    def _desktop_shortcut(self):
        """Put a Vaanam shortcut on the desktop (Windows) / in the applications menu (Linux)."""
        from . import APP_DIR
        import subprocess
        if sys.platform.startswith("win"):
            ico = APP_DIR / "user_data" / "branding" / "logo.ico"
            if not ico.exists():
                ico = APP_DIR / "assets" / "vaanam.ico"
            pyw = APP_DIR / ".venv" / "Scripts" / "pythonw.exe"
            if not pyw.exists():
                pyw = Path(sys.executable).with_name("pythonw.exe")
            ps = ("$w=New-Object -ComObject WScript.Shell; "
                  "$p=[Environment]::GetFolderPath('Desktop')+'\\Vaanam.lnk'; "
                  "$s=$w.CreateShortcut($p); "
                  f"$s.TargetPath='{pyw}'; $s.Arguments='-m wildsort'; $s.WorkingDirectory='{APP_DIR}'; "
                  f"$s.Description='Vaanam wildlife RAW sorter'; $s.IconLocation='{ico},0'; $s.Save(); "
                  "Write-Output $p")
            try:
                r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                                   capture_output=True, text=True, timeout=60,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                ok = r.returncode == 0
                msg = (r.stdout or r.stderr or "").strip()
            except Exception as e:
                ok, msg = False, str(e)
        else:
            sh = APP_DIR / "vaanam.sh"
            desk = Path.home() / "Desktop" if (Path.home() / "Desktop").is_dir() else \
                Path.home() / ".local" / "share" / "applications"
            try:
                desk.mkdir(parents=True, exist_ok=True)
                p = desk / "vaanam.desktop"
                p.write_text("[Desktop Entry]\nType=Application\nName=Vaanam\nComment=Wildlife RAW sorter\n"
                             f"Exec={sh}\nIcon={APP_DIR / 'assets' / 'vaanam.png'}\nTerminal=false\n"
                             "Categories=Graphics;Photography;\n", encoding="utf-8")
                p.chmod(0o755)
                ok, msg = True, str(p)
            except OSError as e:
                ok, msg = False, str(e)
        if ok:
            self.status.setText(f"Shortcut created: {msg}")
        else:
            self._log(f"Could not create the shortcut: {msg}")
            QMessageBox.warning(self, "Shortcut", f"Could not create the shortcut:\n{msg}")

    def _escape(self):
        """Esc: from the loupe back to the photos; from a folder's photos back to the folders."""
        if self.stack.currentIndex() == 2:
            return self._show_grid()
        if self.nav_bar.isVisible() and self._current_folder:
            return self._nav_upwards()

    # ================================================================ library
    def _load_folder(self, force: bool = False):
        """Show the folder's RAW files straight away (before anything is identified)."""
        folder = self.input.text().strip()
        self._update_dest_hint()
        if self._thread is not None and self._thread.isRunning():
            return
        key = (folder, self.recursive.isChecked())
        if not force and key == self._loaded_key and self.model.all:
            return   # same folder: keep the preview / selection
        self._loaded_key = key
        if not folder or not Path(folder).is_dir():
            self.model.set_items([]); self._after_items_changed()
            return
        recursive = self.recursive.isChecked()
        out = default_output(folder, {**self.s, "output_folder": self.output.text().strip()})
        skip = {out} if Path(out).resolve() != Path(folder).resolve() else set()

        def scan():
            return rawfiles.scan(Path(folder), recursive, skip)

        def done(files):
            if self.plan is not None or self._last_plan is not None:
                return
            items = [PlanItem(f, Decision("", "pending", reason="not identified yet")) for f in files]
            self.loader.clear_queue()
            self.model.set_items(items)
            self._after_items_changed()
            self.nav = NavHistory()
            self._sorted_view = False
            self._navigate("")
            self.status.setText(f"{len(files)} RAW files in {folder}. Press Identify to identify them.")
        self.plan = None; self._last_plan = None
        run_bg(self, scan, done, lambda m: self.status.setText(f"Cannot read folder: {m}"))

    def _after_items_changed(self):
        n = len(self.model.all)
        if self.stack.currentIndex() not in (3, 4):
            self.stack.setCurrentIndex(2 if self.view_loupe.isChecked() and n else (1 if n else 0))
        self._refresh_folders()
        self._update_counts()
        self._selection_changed()

    def _update_counts(self):
        shown, total = self.model.rowCount(), len(self.model.all)
        sel = len(self._selected())
        txt = f"{shown} of {total} photos" if shown != total else f"{total} photos"
        self.count_label.setText(txt + (f"  ·  {sel} selected" if sel else ""))
        plan = self.plan or self._last_plan
        if plan is not None:
            rev = sum(1 for i in plan.items if i.decision.status == "review")
            unc = sum(1 for i in plan.items if i.decision.status == "unclear")
            species = len({(i.decision.scientific or i.decision.common).lower() for i in plan.items
                           if i.decision.status == "sorted" and i.decision.category in ("bird", "mammal")
                           and (i.decision.scientific or i.decision.common)})
            self.summary.setText(f"{len(plan.items)} photos  ·  {species} species  ·  {rev} unsure  ·  "
                                 f"{unc} unclear   ")
        else:
            self.summary.setText("")
        self._update_steps()

    def _refresh_folders(self):
        """Folder list with counts at every level (Birds > species), like Lightroom's Folders panel."""
        self.folders.clear()
        counts: dict[str, int] = {}
        species: set[str] = set()
        sci_of: dict[str, str] = {}
        for it in self.model.all:
            if it.decision.status == "pending" or not it.decision.folder:
                continue
            base = base_folder(it.decision.folder, self.s)
            if it.decision.scientific and it.decision.status == "sorted":
                sci_of[base] = it.decision.scientific
            parts = base.split("/")
            for i in range(1, len(parts) + 1):
                prefix = "/".join(parts[:i])
                counts[prefix] = counts.get(prefix, 0) + 1
            species.add(base)
        all_item = QListWidgetItem(f"All photos    {len(self.model.all)}")
        all_item.setData(Qt.UserRole, "")
        self.folders.addItem(all_item)
        for f in sorted(counts, key=lambda x: (not x.startswith("_"), x.lower().split("/"))):
            depth = f.count("/")
            tamil = self._tamil(sci_of.get(f, "")) if depth == 1 and f.split("/")[0] in ("Birds", "Mammals") else ""
            item = QListWidgetItem(("    " * depth) + f"{self._folder_display(f)}    {counts[f]}"
                                   + ("\n" + "    " * depth + f"{tamil}" if tamil else ""))
            item.setData(Qt.UserRole, f)
            item.setToolTip(f)
            self.folders.addItem(item)
            if f == self._current_folder:
                item.setSelected(True)
        if self.stack.currentIndex() == 4:
            self._fill_explorer()
        if self.folder_head.isVisible() or (self._current_folder and self.nav_bar.isVisible()):
            self._update_folder_head()
        known = sorted(species | set(FOLDERS.values()) | {REVIEW_FOLDER, UNCLEAR_FOLDER})
        cur = self.dest.currentText()
        self.dest.clear(); self.dest.addItems(known); self.dest.setEditText(cur)

    def _folder_clicked(self, item):
        path = item.data(Qt.UserRole) or ""
        if not path:
            return self._show_all()
        if self.plan is None and self._last_plan is None:
            self._current_folder = path
            self._set_filter(folder=path)
            return
        self._navigate(path)

    def _folder_items(self, folder: str):
        return [it for it in self.model.all
                if folder and (it.decision.folder == folder or it.decision.folder.startswith(folder + "/"))]

    def _update_folder_actions(self):
        f = self._current_folder
        plan = self.plan
        species = f.count("/") >= 1 and f.split("/")[0] in ("Birds", "Mammals")
        busy = self._thread is not None and self._thread.isRunning()
        items = self._folder_items(f) if f else []
        n = len(items)
        can = plan is not None and not busy and n > 0 and (species or f.startswith(REVIEW_FOLDER)
                                                           or f.startswith(UNCLEAR_FOLDER))
        self.fx_start.setEnabled(can)
        if not f or plan is None:
            self.fx_title.setText("Open a species folder to check it." if plan is not None
                                  else "Folders appear while the photos are identified.")
            self.fx_sub.setText("")
            self.fx_box.setVisible(False)
            self._fx_items = []
            return
        d = items[0].decision if items else None
        if species and d is not None:
            self.fx_title.setText(d.common or d.scientific or self._folder_display(f))
            tamil = self._tamil(d.scientific)
            self.fx_sub.setText("\n".join(x for x in (tamil, d.scientific if d.common else "",
                                                       shot_summary(items)) if x))
        else:
            self.fx_title.setText(self._folder_display(f))
            self.fx_sub.setText(shot_summary(items))
        if [id(i) for i in items] != [id(i) for i in self._fx_items]:
            self.fx_box.setVisible(False)       # another folder: start again

    def _folder_menu(self, pos):
        item = self.folders.itemAt(pos)
        if item is None:
            return
        self._folder_clicked(item)
        m = QMenu(self)
        a2 = m.addAction("Wrong species? Re-identify…"); a2.setEnabled(self.fx_start.isEnabled())
        a2.triggered.connect(self._fx_begin)
        a3 = m.addAction("Re-identify with AI (choose how)…"); a3.setEnabled(self.fx_start.isEnabled())
        a3.triggered.connect(lambda: self._reidentify(scope_items="folder"))
        if self.plan is not None and self.plan.applied_mode in ("copy", "move"):
            a4 = m.addAction("Open in Explorer")
            a4.triggered.connect(lambda: self._open_path(self.plan.output_dir / self._current_folder))
        m.exec(self.folders.mapToGlobal(pos))

    def _open_path(self, target):
        target = str(target)
        if sys.platform.startswith("win"):
            os.startfile(target)  # noqa
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])

    def _species_names(self) -> list[str]:
        """Names to pick from: species already in this shoot + the area's checklist (if downloaded)."""
        names = set()
        for it in self.model.all:
            d = it.decision
            if d.status == "sorted" and (d.common or d.scientific) and d.category in ("bird", "mammal"):
                names.add(f"{d.common} ({d.scientific})" if d.common and d.scientific else (d.common or d.scientific))
        try:
            from .location import _slug, load_cached
            for key in (f"region_{_slug(self.s.get('region_hint', ''))}",):
                c = load_cached(key, max_age_days=0)
                if c is not None:
                    for sci, common, cat in c.species.values():
                        if cat in ("bird", "mammal"):
                            names.add(f"{common} ({sci})" if common else sci)
        except Exception:
            pass
        return sorted(names, key=str.lower)

    def _rename_folder(self):
        """(Older entry point) - the 'This folder' panel now does this."""
        self._fx_begin()

    # ================================================================ this folder: wrong species?
    def _fx_begin(self):
        items = self._folder_items(self._current_folder)
        if self.plan is None or not items:
            return
        from .session import folder_alternatives
        self._fx_items = items
        self._fx_alts = folder_alternatives(items, 3)
        names = self._species_names()
        self.fx_name.clear(); self.fx_name.addItems(names); self.fx_name.setEditText("")
        comp = QCompleter(names, self); comp.setCaseSensitivity(Qt.CaseInsensitive); comp.setFilterMode(Qt.MatchContains)
        self.fx_name.setCompleter(comp)
        d = items[0].decision
        self.fx_group.setCurrentIndex(1 if d.category == "mammal" else 0)
        self._fx_show()
        self.fx_box.setVisible(True)
        if not self._fx_alts:
            self._fx_ask_ai()

    def _fx_show(self):
        n = len(self._fx_items)
        self.fx_pick.setText(f"Pick the right species - all {n} photo(s) in this folder change:" if self._fx_alts
                             else "No other guesses yet - ask the AI again, or type the species.")
        for i, b in enumerate(self.fx_opts):
            if i < len(self._fx_alts):
                common, sci, share, _cat = self._fx_alts[i]
                tamil = self._tamil(sci)
                b.setText(f"{common or sci}   {share:.0%}" + (f"\n{sci}" if common and sci else "")
                          + (f"   {tamil}" if tamil else ""))
                b.setToolTip(f"File all {n} photo(s) as {common or sci} ({sci})")
                icon = None
                if self.s.get("reference_photos", True) and sci:
                    try:
                        from .gui_extras import reference_icon
                        icon, credit = reference_icon(sci)
                        if credit:
                            b.setToolTip(b.toolTip() + "\n" + credit)
                    except Exception:
                        icon = None
                if icon is not None:
                    b.setIcon(icon); b.setIconSize(QSize(64, 44))
                else:
                    b.setIcon(QIcon())
                b.setVisible(True)
            else:
                b.setVisible(False)
        if len(self._fx_alts) > 0:
            self._fetch_refphotos(self._fx_alts)

    def _fx_ask_ai(self):
        if not self._fx_items or (self._thread is not None and self._thread.isRunning()):
            return
        self.fx_pick.setText("The AI is looking again (no location limit)…")
        self._start("suggest", use_plan=True, targets=list(self._fx_items))

    def _fx_suggested(self, alts):
        self._fx_alts = list(alts or [])
        self._fx_show()
        if not self._fx_alts:
            self.fx_pick.setText("The AI has no other suggestion - type the species (See photos shows what it looks like).")

    def _fx_choose(self, i):
        if i >= len(self._fx_alts):
            return
        g = self._fx_alts[i]
        from .sorter import guess_folder
        self._fx_apply(guess_folder(g, self.s), g[0] or g[1])

    def _fx_typed(self):
        name = self.fx_name.currentText().strip()
        if not name:
            return
        self._fx_apply(f"{self.fx_group.currentData()}/{name}", name)

    def _fx_lookup(self):
        """Photos of the typed (or the folder's) species in a small window - no web browser."""
        name = self.fx_name.currentText().strip()
        if not name and self._fx_items:
            d = self._fx_items[0].decision
            name = d.scientific or d.common
        if not name:
            return
        from .gui_extras import SpeciesPhotosDialog
        self._fx_photos = SpeciesPhotosDialog(name, self, self._tamil)
        self._fx_photos.show()

    def _fx_apply(self, target, label):
        items = self._fx_items or self._folder_items(self._current_folder)
        if not items or self.plan is None:
            return
        self.history.push(items, f"folder to {label}")
        for it in items:
            set_destination(it, target, self.s)
        self.fx_box.setVisible(False)
        self._fx_items = []
        self._after_edit(items, f"All {len(items)} photo(s) are now {label}.")
        new = base_folder(items[0].decision.folder, self.s) if items else ""
        self._navigate(new if new in self._tree() else NavHistory.up(self._current_folder) or "")

    def _reidentify(self, scope_items="folder"):
        plan = self.plan
        if plan is None:
            return
        items = self._folder_items(self._current_folder) if scope_items == "folder" else self._selected()
        if not items:
            return
        from .capabilities import cloud_provider
        dlg = ReidentifyDialog(self.s, len(items), bool(cloud_provider(self.s)), self)
        if not dlg.exec():
            return
        scope, engine = dlg.choice()
        self._collect()
        self._start("reidentify", use_plan=True, targets=items, scope=scope, engine=engine)

    def _after_edit(self, items, msg):
        """Refresh after a correction; photos already copied / moved are moved to their new folder now."""
        if self.plan is not None and self.plan.applied_mode:
            try:
                Sorter(self.s, log=self._log).relocate(self.plan, items)
                msg += " Files moved in the sorted folder."
            except Exception as e:
                self._log(traceback.format_exc())
                QMessageBox.warning(self, "Vaanam", f"Could not move the files: {e}")
        else:
            msg += " Nothing is copied until Apply."
        self.model.refresh_items(items)
        self._refresh_folders()
        self._selection_changed()
        self._update_folder_actions()
        self.status.setText(msg)
        self._fetch_tamil()

    def _set_filter(self, key=None, text=None, folder=None):
        self.model.set_filter(key, text, folder)
        if self.stack.currentIndex() == 0 and self.model.all:
            self.stack.setCurrentIndex(1)
        self._update_counts()
        self._selection_changed()

    def _thumb_size(self, v):
        self.delegate.cell = v
        self.grid.setGridSize(QSize(v + 6, int(v * 0.86) + 50))
        self.grid.doItemsLayout()

    # ================================================================ selection / views
    def _selected(self):
        """The selected photos - a collapsed burst stands for all of its frames."""
        rows = sorted(i.row() for i in self.grid.selectionModel().selectedIndexes())
        out = []
        for r in rows:
            it = self.model.item(r)
            if it is not None:
                out.extend(self.model.stacked_members(it))
        return out

    def _current(self):
        idx = self.grid.currentIndex()
        it = self.model.item(idx.row()) if idx.isValid() else None
        sel = self._selected()
        return it if it in sel else (sel[0] if sel else None)

    def _selection_changed(self):
        sel = self._selected()
        it = self._current()
        editable = self.plan is not None and bool(sel)
        for w in self.assign_controls:
            w.setEnabled(editable)
        self.assign_hint.setText(
            "Press Identify first, then correct anything here." if self.plan is None else
            (f"{len(sel)} photos selected – changes apply to all of them." if len(sel) > 1 else
             "Pick or type a folder, or flag with P / X / R."))
        self._show_info(it)
        if self.stack.currentIndex() == 2:
            self.loupe.show_item(it)
        self._update_counts()

    def _show_guesses(self, it):
        guesses = list(it.decision.guesses) if it is not None else []
        self._guesses = guesses
        self.guess_label.setVisible(bool(guesses))
        for i, b in enumerate(self.guess_btns):
            if i < len(guesses):
                common, sci, score, _cat = guesses[i]
                name = f"{common} ({sci})" if common and sci else (common or sci)
                b.setText(f"{i + 1}.  {common or sci}   {score:.0%}" + (f"\n     {sci}" if common and sci else ""))
                tip = f"File the selected photo(s) as {name}"
                icon = None
                if self.s.get("reference_photos", True) and sci:
                    try:
                        from .gui_extras import reference_icon
                        icon, credit = reference_icon(sci)
                        if credit:
                            tip += "\n" + credit
                    except Exception:
                        icon = None
                if icon is not None:
                    b.setIcon(icon); b.setIconSize(QSize(64, 44))
                else:
                    b.setIcon(QIcon())
                b.setToolTip(tip)
                b.setVisible(True)
            else:
                b.setVisible(False)
        if len(guesses) > 1:       # several look-alikes: fetch their reference photos to compare
            self._fetch_refphotos(guesses)

    def _accept_guess(self, i):
        if self.plan is None or i >= len(getattr(self, "_guesses", [])):
            return
        guess = self._guesses[i]
        sel = self._selected()
        self.history.push(sel, f"accept {guess[0] or guess[1]}")
        for it in sel:
            accept_guess(it, i, guess, self.s)
        self._after_edit(sel, f"Filed {len(sel)} photo(s) as {guess[0] or guess[1]}.")

    def _show_info(self, it):
        self._show_guesses(it)
        if it is None:
            self.i_file.setText("No photo selected"); self.i_species.setText(""); self.i_sci.setText("")
            self.i_tamil.setText("")
            self.i_conf.setValue(0); self.i_conf_lab.setText("")
            for v in self.i_rows.values():
                v.setText("–")
            return
        d = it.decision
        self.i_file.setText(it.raw.path.name)
        title = d.common or (d.folder.split("/")[-1] if d.folder else "")
        if d.folder and title in focus_dir_names(self.s):
            title = base_folder(d.folder, self.s).split("/")[-1]
        self.i_species.setText(title or ("Not identified yet" if d.status == "pending" else "–"))
        self.i_sci.setText(d.scientific or "")
        self.i_tamil.setText(self._tamil_line(d.scientific))
        self.i_conf.setValue(int(d.confidence * 100))
        self.i_conf_lab.setText(f"{d.confidence:.0%} confidence" if d.status != "pending" else "")
        r = self.i_rows
        r["Folder"].setText(d.folder or "–")
        r["Why"].setText(d.reason or "–")
        r["Engine"].setText(d.engine or "–")
        r["Taken"].setText(it.raw.taken.strftime("%d %b %Y  %H:%M:%S.%f")[:-4] if it.raw.taken else "–")
        r["GPS"].setText(f"{it.raw.gps[0]:.5f}, {it.raw.gps[1]:.5f}" if it.raw.gps else "–")
        r["Burst"].setText(f"#{it.burst} of {it.burst_size} frames" + ("" if it.keyframe else " (labelled from burst)")
                           if it.burst else "single shot" if d.status != "pending" else "–")
        r["Focus"].setText({"keeper": "keeper", "reject": "reject (soft)"}.get(it.focus, "–")
                           + ("  ★ best of burst" if it.best else ""))
        self.dest.setEditText(base_folder(d.folder, self.s) if d.folder else "")

    def _toggle_current_stack(self):
        idx = self.grid.currentIndex()
        it = self.model.item(idx.row()) if idx.isValid() else None
        if it is not None and it.burst:
            self.model.toggle_stack(it.burst)

    def _stack_toggled(self, on):
        self.s["stack_bursts"] = bool(on)
        self.model.set_stacking(on)
        self._update_counts()

    # ================================================================ review mode
    def _build_review(self):
        """Review: the sorter on the left, photos of each guess on the right (no web browser). Nothing else."""
        page = QSplitter(Qt.Horizontal); page.setObjectName("mainSplit"); page.setHandleWidth(6)
        page.setChildrenCollapsible(False)
        left = QWidget(); left.setObjectName("reviewPage")
        v = QVBoxLayout(left); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        self.rv_loupe = LoupeView()
        v.addWidget(self.rv_loupe, 1)
        bar = QWidget(); bar.setObjectName("leftPanel")
        g = QVBoxLayout(bar); g.setContentsMargins(PAD, 10, PAD, PAD); g.setSpacing(GAP)
        self.rv_title = QLabel(""); self.rv_title.setObjectName("species"); self.rv_title.setWordWrap(True)
        self.rv_count = QLabel(""); self.rv_count.setObjectName("dim"); self.rv_count.setWordWrap(True)
        g.addWidget(self.rv_title); g.addWidget(self.rv_count)
        self.rv_guess = []
        for i in range(3):
            b = _wide_button(); b.setObjectName("chip"); b.setMinimumHeight(42)
            b.clicked.connect(lambda _c=False, i=i: self._review_accept(i))
            self.rv_guess.append(b)
            g.addWidget(b)
        self.rv_group = QComboBox(); self.rv_group.addItem("Bird", "Birds"); self.rv_group.addItem("Mammal", "Mammals")
        self.rv_name = QComboBox(); self.rv_name.setEditable(True); self.rv_name.setInsertPolicy(QComboBox.NoInsert)
        self.rv_name.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.rv_name.setMinimumContentsLength(8)
        self.rv_name.lineEdit().setPlaceholderText("or type the species and press Enter")
        self.rv_name.lineEdit().returnPressed.connect(self._review_typed)
        rv_ok = QPushButton("Use this name"); rv_ok.clicked.connect(self._review_typed)
        rv_find = QToolButton(); rv_find.setText("\U0001F50E")
        rv_find.setToolTip("Show photos of the typed species next to the guesses")
        rv_find.clicked.connect(self._review_find)
        g.addWidget(_hbox(self.rv_group, self.rv_name, rv_ok, rv_find, stretch_first=False))
        self.rv_other = QComboBox()
        self.rv_other.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.rv_other.setMinimumContentsLength(8)
        for label, folder in (("Not wildlife: people", "Not Wildlife/People"), ("Not wildlife: landscape", "Not Wildlife/Landscapes"),
                              ("Other nature: insect / spider", "Other Nature/Insects & Spiders"),
                              ("Other nature: reptile / amphibian", "Other Nature/Reptiles & Amphibians"),
                              ("Other nature: flower / plant", "Other Nature/Flowers & Plants")):
            self.rv_other.addItem(label, folder)
        rv_other_ok = QPushButton("File as"); rv_other_ok.clicked.connect(
            lambda: self._review_file(self.rv_other.currentData()))
        g.addWidget(_hbox(self.rv_other, rv_other_ok))
        nav_w, nav = flow_bar("plain"); nav.setContentsMargins(0, 0, 0, 0)
        b_back = QPushButton("◀ Back"); b_back.clicked.connect(lambda: self._review_step(-1))
        b_later = QPushButton("Later ▶"); b_later.clicked.connect(lambda: self._review_step(1))
        b_later.setToolTip("Leave it unsure for now and go to the next one  (Right arrow)")
        b_skip = QPushButton("Skip → Unclear and rejects"); b_skip.setObjectName("primary")
        b_skip.setToolTip("No clear bird: set it (and its burst) aside in 'Unclear and rejects' and go on  (Space)")
        b_skip.clicked.connect(self._review_skip)
        b_end = QPushButton("End review"); b_end.clicked.connect(self._review_end)
        for b in (b_back, b_later, b_skip, b_end):
            nav.addWidget(b)
        g.addWidget(nav_w)
        hint = QLabel("1 / 2 / 3 accept a guess  ·  Space skip  ·  ← → back / later  ·  "
                      "the whole burst is filed together  ·  Esc ends review")
        hint.setObjectName("dim"); hint.setWordWrap(True)
        g.addWidget(hint)
        v.addWidget(bar)
        page.addWidget(left)
        from .gui_extras import GuessPhotos
        self.rv_photos = GuessPhotos()         # three photos of each guess, side by side with the photo
        self.rv_photos.accept.connect(lambda i: self._review_typed_species() if i == 3 else self._review_accept(i))
        self.rv_photos.more.connect(lambda sci: self._review_fetch([sci], n=6))
        self.rv_photos.enabled = bool(self.s.get("reference_photos", True))
        page.addWidget(self.rv_photos)
        page.setStretchFactor(0, 1); page.setStretchFactor(1, 1)
        self.rv_split = page
        self._rv_queue, self._rv_pos = [], 0
        return page

    def _review_queue(self):
        """Unsure photos, one per burst (a decision covers the whole burst), in shooting order."""
        seen, queue = set(), []
        for it in self.model.all:
            if it.decision.status != "review" or it.decision.folder.startswith(REVIEW_FOLDER + "/_Unreadable"):
                continue
            if it.burst:
                if it.burst in seen:
                    continue
                seen.add(it.burst)
            queue.append(it)
        return queue

    def _review_members(self, it):
        if not it.burst:
            return [it]
        return [m for m in self.model.all if m.burst == it.burst and m.decision.status == "review"] or [it]

    def _review_start(self):
        if self.plan is None:
            self.status.setText("Press Identify first - then review the photos Vaanam was unsure about.")
            return
        self._rv_queue, self._rv_pos = self._review_queue(), 0
        if not self._rv_queue:
            QMessageBox.information(self, "Review", "Nothing to review - every photo was identified.")
            return
        names = self._species_names()
        self.rv_name.clear(); self.rv_name.addItems(names); self.rv_name.setEditText("")
        comp = QCompleter(names, self); comp.setCaseSensitivity(Qt.CaseInsensitive); comp.setFilterMode(Qt.MatchContains)
        self.rv_name.setCompleter(comp)
        self._reviewing = True
        self._review_layout(True)
        self.stack.setCurrentIndex(3)
        w = max(_px(self.rv_split.width(), 800), 800)
        self.rv_split.setSizes([w // 2, w - w // 2])
        self._update_steps()
        self._review_show()

    def _review_layout(self, on: bool):
        """Review mode shows only the sorter and the guesses' photos: the side panels and bars step aside."""
        for wdg in (self.right_scroll, self.toolbar, self.nav_bar, self.folder_head):
            wdg.setVisible(not on)
        self.left_scroll.setVisible(not on and bool(self.s.get("show_left_panel", False)))

    def _review_find(self):
        """The typed name's photos in the fourth row of the photo panel (name looked up on iNaturalist)."""
        name = self.rv_name.currentText().strip()
        if not name:
            return
        self.rv_photos.set_typed(name, None)
        from . import refphotos
        from .gui_widgets import run_bg

        def found(hit):
            if not self._reviewing:
                return
            if not hit:
                return self.rv_photos.set_typed(name, "")
            sci, common = hit
            self.rv_photos.set_typed(common or name, sci)
            self._review_fetch([sci])
        run_bg(self, lambda: refphotos.resolve(name), found)

    def _review_typed_species(self):
        """'File as this species' under the typed name's photos."""
        typed = self.rv_photos.typed
        if not typed:
            return
        common, sci = typed
        name = common or sci
        if sci and common and common.lower() != sci.lower():
            name = common
        if not name:
            return
        self.rv_name.setEditText(name)
        self._review_typed()

    def _review_fetch(self, names, n=3, then=None):
        """Download photos of these species in the background (never the same species twice at once); each
        row of the photo panel fills in as its species arrives."""
        if not self.s.get("reference_photos", True):
            return False
        flying = self.__dict__.setdefault("_rv_flying", set())
        names = [s for s in dict.fromkeys(names) if s and (s, n) not in flying]
        if not names:
            return False
        from .gui_extras import fetch_sets_bg
        flying.update((s, n) for s in names)

        def each(sci, state):
            flying.discard((sci, n))
            self.rv_photos.set_state(sci, state)

        def done(_n):
            for s in names:
                flying.discard((s, n))
            if then and self._reviewing:
                then()
        keep = self.__dict__.setdefault("_rv_sigs", [])
        keep.append(fetch_sets_bg(names, done, n=n, on_each=each))
        del keep[:-12]                   # (the relays must live until their thread is done; a few is plenty)
        return True

    def _review_prefetch(self):
        """Photos of this photo's guesses first, then those of the next few photos (each species once)."""
        from . import refphotos
        now = [s for s in self.rv_photos.species() if self.rv_photos.states.get(s) != "offline"]
        q = self._rv_queue[self._rv_pos + 1:self._rv_pos + 4]
        ahead = [g[1] for it in q for g in (it.decision.guesses or [])[:3] if g[1]]
        ahead = [s for s in ahead if self.rv_photos.states.get(s) not in ("offline", "none")]
        now, ahead = refphotos.missing_sets(now), refphotos.missing_sets(ahead)
        if now:
            self._review_fetch(now, then=lambda: self._review_fetch(ahead) if ahead else None)
        elif ahead:
            self._review_fetch(ahead)

    def _review_skip(self):
        """Skip: no clear bird - the photo (and its burst) goes to Unclear and rejects, and the next one shows."""
        if not self._reviewing or not self._rv_queue:
            return
        self._review_apply(lambda m: set_destination(m, UNCLEAR_FOLDER, self.s), "Unclear and rejects")

    def _review_show(self):
        if not self._rv_queue:
            return self._review_end()
        self._rv_pos = max(0, min(self._rv_pos, len(self._rv_queue) - 1))
        it = self._rv_queue[self._rv_pos]
        self.rv_loupe.show_item(it)
        n = len(self._review_members(it))
        d = it.decision
        self.rv_title.setText(f"{it.raw.path.name}" + (f"  ·  burst of {n}" if n > 1 else ""))
        done = sum(1 for q in self._rv_queue if q.decision.status != "review")
        self.rv_count.setText(f"{self._rv_pos + 1} of {len(self._rv_queue)}  ·  {done} filed"
                              + (f"  ·  {d.reason}" if d.reason and d.status == "review" else
                                 f"  ·  now: {self._folder_display(d.folder)}"))
        guesses = list(d.guesses)
        self._rv_guesses = guesses
        for i, b in enumerate(self.rv_guess):
            if i < len(guesses):
                common, sci, score, _cat = guesses[i]
                tamil = self._tamil(sci)
                b.setText(f"{i + 1}.  {common or sci}   {score:.0%}\n     {sci}" + (f"   {tamil}" if tamil else ""))
                b.setToolTip(f"File as {common or sci} ({sci})")
                b.setVisible(True)
            else:
                b.setVisible(False)
        self.rv_group.setCurrentIndex(1 if (guesses and guesses[0][3] == "mammal") else 0)
        self.rv_name.setEditText("")
        self.rv_photos.enabled = bool(self.s.get("reference_photos", True))
        self.rv_photos.show_guesses(guesses, self._tamil)
        self._review_prefetch()
        self.rv_loupe.setFocus()

    def _review_apply(self, fn, label):
        it = self._rv_queue[self._rv_pos]
        members = self._review_members(it)
        self.history.push(members, f"file as {label}")
        for m in members:
            fn(m)
        self._after_edit(members, f"Filed {len(members)} photo(s) as {label}.")
        self._review_next()

    def _review_next(self):
        """The next photo still unsure after this one (wrapping round to any left 'for later')."""
        q = self._rv_queue
        for j in list(range(self._rv_pos + 1, len(q))) + list(range(0, self._rv_pos + 1)):
            if q[j].decision.status == "review":
                self._rv_pos = j
                return self._review_show()
        filed = len(q)
        self.status.setText(f"Review finished - all {filed} filed. Check the folders, then Finalise.")
        self._review_end()

    def _review_accept(self, i):
        if not getattr(self, "_reviewing", False) or i >= len(getattr(self, "_rv_guesses", [])):
            return
        g = self._rv_guesses[i]
        self._review_apply(lambda m: accept_guess(m, i, g, self.s), g[0] or g[1])

    def _review_typed(self):
        name = self.rv_name.currentText().strip()
        if not name:
            return
        folder = f"{self.rv_group.currentData()}/{name}"
        self._review_apply(lambda m: set_destination(m, folder, self.s), name)

    def _review_file(self, folder):
        self._review_apply(lambda m: set_destination(m, folder, self.s), folder.split("/")[-1])

    def _review_step(self, delta):
        if not self._reviewing or not self._rv_queue:
            return
        pos = self._rv_pos + delta
        if pos >= len(self._rv_queue):
            left = sum(1 for q in self._rv_queue if q.decision.status == "review")
            if left:
                pos = next(j for j, q in enumerate(self._rv_queue) if q.decision.status == "review")
            else:
                return self._review_end()
        self._rv_pos = max(pos, 0)
        self._review_show()

    def _review_end(self):
        if not self._reviewing:
            return
        self._reviewing = False
        self._review_layout(False)
        self.model.set_filter()
        self._refresh_folders(); self._update_counts()
        if self.plan is not None:
            self._navigate(self._current_folder if self._current_folder in self._tree() else "", record=False)
        else:
            self.stack.setCurrentIndex(1 if self.model.all else 0)

    # ================================================================ summary card
    def _summary_card(self, plan, mode):
        """What came out of the run, with the next step one click away."""
        items = plan.items
        if not items:
            return
        sorted_ = [i for i in items if i.decision.status == "sorted"]
        review = [i for i in items if i.decision.status == "review"]
        unclear = [i for i in items if i.decision.status == "unclear"]
        unread = [i for i in items if i.decision.status == "unreadable"]
        species = {}
        for i in sorted_:
            if i.decision.category in ("bird", "mammal") and (i.decision.scientific or i.decision.common):
                species.setdefault(i.decision.category, set()).add((i.decision.scientific or i.decision.common).lower())
        seen: dict[str, str] = {}
        for i in sorted_:            # species new for the life list (worked out before Finalise recorded them)
            key = (i.decision.scientific or i.decision.common).lower()
            if key and key in self.model.lifers and key not in seen:
                seen[key] = i.decision.common or i.decision.scientific
        lifers = list(seen.values())
        bursts = len({i.burst for i in items if i.burst})
        sp = plan.speed or {}
        lines = [
            f"<h3>{'Finalised' if mode == 'sort' else 'Identified'}: {len(items)} photos</h3>",
            f"<p><b>{len(species.get('bird', ()))}</b> bird species &nbsp; · &nbsp; "
            f"<b>{len(species.get('mammal', ()))}</b> mammal species &nbsp; · &nbsp; {bursts} bursts</p>",
            f"<p><b>{len(review)}</b> unsure &nbsp; · &nbsp; <b>{len(unclear)}</b> without a clear animal "
            f"(Unclear and rejects)" + (f" &nbsp; · &nbsp; {len(unread)} unreadable" if unread else "") + "</p>",
        ]
        if mode == "sort" and getattr(plan, "learned", None):
            n, kept = plan.learned
            lines.append(f"<p>Vaanam learned from <b>{n}</b> correction(s) ({kept} AI answers kept as they were). "
                         "See Tools > Corrections log.</p>")
        if mode != "sort":
            lines.append("<p><b>Next:</b> 2 check the species folders (they are open now), 3 review the unsure "
                         "photos, 4 Finalise.</p>")
        if lifers:
            lines.append("<p><b>New for your life list:</b> " + ", ".join(sorted(lifers)[:12])
                         + (f" and {len(lifers) - 12} more" if len(lifers) > 12 else "") + "</p>")
        if sp.get("wall"):
            lines.append(f"<p style='color:gray'>Took {sp['wall'] / 60:.1f} min ({sp['per_photo']:.2f} s per photo)"
                         + (f"; slowest step: {sp['bottleneck']}" if sp.get("tip") else "") + "</p>")
        box = QMessageBox(self)
        box.setWindowTitle("Summary")
        box.setTextFormat(Qt.RichText)
        box.setText("".join(lines))
        b_folders = box.addButton("Check folders", QMessageBox.AcceptRole) if mode != "sort" else None
        b_review = box.addButton(f"Review unsure ({len(review)})", QMessageBox.ActionRole) if review else None
        b_trip = box.addButton("Trip report", QMessageBox.ActionRole) if sorted_ and mode == "sort" else None
        box.addButton("Close", QMessageBox.RejectRole)
        box.exec()
        clicked = box.clickedButton()
        if b_trip is not None and clicked is b_trip:
            self._trip_report()
        elif b_review is not None and clicked is b_review:
            self._review_start()
        elif b_folders is not None and clicked is b_folders:
            self._go_folders()

    def _show_grid(self):
        """Back from the loupe to the photos (of the open folder, if one is open)."""
        for b in (self.view_folders, self.view_grid, self.view_loupe):
            b.setChecked(b is (self.view_folders if self._current_folder else self.view_grid))
        if self.model.all:
            self.stack.setCurrentIndex(1)
            idx = self.grid.currentIndex()
            if idx.isValid():
                self.grid.scrollTo(idx)

    def _show_loupe(self):
        if not self.model.rowCount() or self._reviewing:
            return
        for b in (self.view_folders, self.view_grid, self.view_loupe):
            b.setChecked(b is self.view_loupe)
        if not self.grid.currentIndex().isValid():
            self.grid.setCurrentIndex(self.model.index(0))
        self.stack.setCurrentIndex(2)
        self.loupe.show_item(self._current())

    def _step(self, delta):
        n = self.model.rowCount()
        if not n:
            return
        idx = self.grid.currentIndex()
        row = min(max((idx.row() if idx.isValid() else -1) + delta, 0), n - 1)
        self.grid.setCurrentIndex(self.model.index(row))
        self.grid.scrollTo(self.model.index(row))

    # ================================================================ 0.18: gallery, zoom, compare, undo, drag
    def _show_gallery(self):
        """(0.18 name) The folders explorer."""
        self._go_folders()

    def _fill_gallery(self):
        if self.stack.currentIndex() == 4:
            self._fill_explorer()

    def _gallery_open(self, folder):
        if folder:
            self._navigate(folder)

    def _zoom_toggled(self, on):
        self.loupe.set_zoom(on)
        if on and self.stack.currentIndex() == 1:
            self._show_loupe()

    def _compare(self):
        sel = self._selected()
        if len(sel) < 2:
            it = self._current()
            sel = self.model.stacked_members(it) if it is not None else []
            if len(sel) < 2 and it is not None and it.burst:
                sel = [m for m in self.model.all if m.burst == it.burst]
        if len(sel) < 2:
            self.status.setText("Select 2 to 4 photos (Ctrl+click), or a burst, then press C to compare them.")
            return
        sel = sorted(sel, key=lambda m: (not m.best, -(m.sharpness or 0)))[:4]
        try:
            from .gui_extras import CompareDialog
            CompareDialog(sel, self._flag_items, self).exec()
        except Exception:
            self._log(traceback.format_exc())

    def _flag_items(self, items, focus):
        if self.plan is None:
            self.status.setText("Press Identify first; then you can flag keepers and rejects.")
            return
        self.history.push(items, "flag")
        for it in items:
            set_focus(it, focus, self.s)
        self._after_edit(items, f"Marked {len(items)} photo(s) {focus}.")

    def _drop_on_folder(self, folder):
        """Photos dragged from the grid onto a folder on the right."""
        sel = self._selected()
        if self.plan is None or not sel or not folder:
            if self.plan is None:
                self.status.setText("Press Identify first; then drag photos onto a folder to file them there.")
            return
        target = base_folder(folder, self.s) if "/" in folder else folder
        if "/" not in folder and folder != REVIEW_FOLDER:
            self.status.setText("Drop the photos on a species or a sub-folder (or _Needs_Review), not on a group.")
            return
        self.history.push(sel, f"move to {target.split('/')[-1]}")
        for it in sel:
            set_destination(it, target, self.s)
        self._after_edit(sel, f"Filed {len(sel)} photo(s) in {target.split('/')[-1]}.")

    def _undo_edit(self):
        """Ctrl+Z: take back the last correction (rename, guess, drag, flag)."""
        if self._thread is not None and self._thread.isRunning():
            return
        items, label = self.history.undo()
        if not items:
            self.status.setText("Nothing to undo. (Undo in the top bar puts a whole sort back.)")
            return
        self._after_edit(items, f"Undone: {label} ({len(items)} photo(s)).")

    def _mark_lifers(self, items):
        """Species in this shoot that are not on the life list yet get a NEW badge."""
        try:
            from .lifelist import LifeList
            known = LifeList().known()
        except Exception:
            known = set()
        self.model.lifers = {(it.decision.scientific or it.decision.common).lower() for it in items
                             if it.decision.status == "sorted" and it.decision.category in ("bird", "mammal")
                             and (it.decision.scientific or it.decision.common)
                             and (it.decision.scientific or it.decision.common).lower() not in known}

    def _trip_report(self):
        items = list(self.model.all)
        if self.plan is None or not any(i.decision.status == "sorted" for i in items):
            QMessageBox.information(self, "Trip report", "Identify a shoot first - the report lists its species.")
            return
        from datetime import datetime
        out = self.plan.output_dir if Path(self.plan.output_dir).is_dir() else Path(self.input.text().strip())
        name = f"Vaanam trip report {datetime.now():%Y-%m-%d}.html"
        f, _ = QFileDialog.getSaveFileName(self, "Save trip report", str(Path(out) / name), "Web page (*.html)")
        if not f:
            return
        from .tripreport import build
        self.status.setText("Writing the trip report…")
        QApplication.processEvents()
        try:
            path = build(items, self.s, Path(f), tamil=self._tamil)
        except Exception as e:
            self._log(traceback.format_exc())
            QMessageBox.warning(self, "Trip report", f"Could not write the report: {e}")
            return
        self.status.setText(f"Trip report saved: {path}")
        self._open_path(path)

    def _learning_log(self):
        try:
            from .gui_extras import LearningDialog
            LearningDialog(self).exec()
        except Exception:
            self._log(traceback.format_exc())

    def _finalise(self):
        """Step 4: copy / move the photos into their folders and learn from the corrections."""
        plan = self.plan or self._last_plan
        if plan is None:
            self.status.setText("Press Identify first.")
            return
        if self._reviewing:
            self._review_end()
        unsure = sum(1 for i in plan.items if i.decision.status == "review")
        if unsure and QMessageBox.question(
                self, "Finalise", f"{unsure} photo(s) are still unsure. Finalise anyway? They go to the "
                                  "'_Needs_Review' folder (you can still correct them later).") != QMessageBox.Yes:
            return
        if plan.applied_mode:
            self._learn(plan)
            plan.finalised = True
            self.status.setText("Finalised." + self._learn_note(plan))
            self._update_steps()
            self._after_finalise()
            return
        self._start("sort", use_plan=True)

    def _after_finalise(self):
        """The photos of each guess were only needed for review: delete them (the species index stays)."""
        if not self.s.get("clear_review_photos", True):
            return self._update_disk()
        from . import storage
        from .gui_widgets import run_bg

        def done(n):
            if n:
                self._log(f"Review photos deleted after Finalise - {storage.human(n)} freed.")
            self._update_disk()
        run_bg(self, storage.clear_review_photos, done, lambda _m: None)

    def _learn(self, plan):
        if not self.s.get("learn_from_corrections", True):
            plan.learned = None
            return
        try:
            from .learning import Learner
            plan.learned = Learner().record(plan.items, plan.output_dir, self.s.get("region_hint", ""))
            for it in plan.items:            # learned once: later finalising of the same shoot adds nothing twice
                it.ai = it.decision
        except Exception:
            self._log(traceback.format_exc())
            plan.learned = None

    @staticmethod
    def _learn_note(plan) -> str:
        n = (getattr(plan, "learned", None) or (0, 0))[0]
        return f" Vaanam learned from {n} correction(s) - see Tools > Corrections log." if n else ""

    def _first_run(self):
        """The start page: photo folder, where you shot, which AI and its cloud key - all on one page."""
        try:
            from .gui_extras import FirstRunDialog
            engines = [(self.engine.itemData(i), self.engine.itemText(i)) for i in range(self.engine.count())]
            dlg = FirstRunDialog(self.s, engines, self, cloud=self.cloud_ok)
        except Exception:
            self._log(traceback.format_exc())
            return self._keys(first_run=True)
        ok = dlg.exec()
        if ok:
            self.s.update(dlg.values())
        self.s.update(welcome_done=True, first_run_done=True, start_page_seen=START_PAGE)
        settings.save(self.s)
        if not ok:
            return
        self.input.setText(self.s.get("last_input", ""))
        self._sync_region()
        self.engine.setCurrentIndex(max(self.engine.findData(self.s.get("engine", "offline")), 0))
        self._grey_cloud_engines()
        self._update_key_state()
        if self.input.text().strip():
            self._load_folder(force=True)

    def _fetch_refphotos(self, guesses):
        """Download reference photos of the guessed species in the background (once per species)."""
        if not self.s.get("reference_photos", True) or getattr(self, "_ref_busy", False):
            return
        from . import refphotos
        todo = refphotos.missing([g[1] for g in guesses if g[1]])
        if not todo:
            return
        try:
            from .gui_extras import _RefJob, _RefSignals
        except Exception:
            return
        self._ref_busy = True
        self._ref_signals = _RefSignals()
        self._ref_signals.done.connect(self._refphotos_done)
        from PySide6.QtCore import QThreadPool
        QThreadPool.globalInstance().start(_RefJob(todo, self._ref_signals))

    def _refphotos_done(self, n):
        self._ref_busy = False
        if n:
            self._show_guesses(self._current())
            if self.fx_box.isVisible():
                self._fx_show()

    def _toggle_log(self, on):
        if on:
            self.log_dock.show()
            h = int(self.s.get("log_height", 0) or 0) or 170
            try:
                self.resizeDocks([self.log_dock], [max(60, min(h, 600))], Qt.Vertical)
            except Exception:
                pass
        else:
            if self.log_dock.isVisible():
                self.s["log_height"] = _px(self.log_dock.height(), 170)
            self.log_dock.hide()
        self.btn_log.setText("Activity \u25be" if on else "Activity \u25b4")

    def _dock_visibility(self, visible):
        if hasattr(self, "btn_log") and self.btn_log.isChecked() != bool(visible):
            self.btn_log.blockSignals(True); self.btn_log.setChecked(bool(visible)); self.btn_log.blockSignals(False)
            self.btn_log.setText("Activity \u25be" if visible else "Activity \u25b4")

    # ================================================================ editing
    def _edit(self, action, value):
        if self.plan is None or not value:
            if self.plan is None and self.model.all:
                self.status.setText("Press Identify first; then you can correct folders and flags.")
            return
        sel = self._selected()
        if not sel:
            return
        self.history.push(sel, "flag" if action == "focus" else f"move to {value.split('/')[-1]}")
        for it in sel:
            if action == "dest":
                set_destination(it, value, self.s)
            else:
                set_focus(it, value, self.s)
        self._after_edit(sel, f"Changed {len(sel)} photo(s).")
        if self.stack.currentIndex() == 2 and len(sel) == 1 and action == "focus":
            self._step(1)   # flag and move on, like Lightroom with caps lock

    # ================================================================ settings plumbing
    def _pick(self, line: QLineEdit):
        d = QFileDialog.getExistingDirectory(self, "Choose folder", line.text() or str(Path.home()))
        if d:
            line.setText(os.path.normpath(d))
            if line is self.input:
                self.plan = None; self._last_plan = None
                self._load_folder(force=True)
            self._update_dest_hint()

    def _update_dest_hint(self):
        folder = self.input.text().strip()
        if not folder:
            self.dest_hint.setText("")
            return
        out = default_output(folder, {**self.s, "output_folder": self.output.text().strip()})
        self.dest_hint.setText(f"Sorted folders will be created in:\n{out}")

    def _collect(self):
        if self.place_box.text() != (self.s.get("place") or ""):
            self.place_box._typed()
        self.s.update({
            "engine": self.engine.currentData(), "include_subfolders": self.recursive.isChecked(),
            "cloud_use_jpeg": self.use_jpeg.isChecked(), "region_hint": self.s.get("place", ""),
            "transfer": self.transfer.currentData(), "write_xmp": self.tag.isChecked(),
            "life_list": self.life.isChecked(),
            "output_folder": self.output.text().strip(), "last_input": self.input.text().strip(),
        })
        settings.save(self.s)

    def _settings(self):
        dlg = SettingsDialog(self.s, self)
        if dlg.exec():
            old_look = (self.s.get("theme"), self.s.get("text_scale"))
            self.s.update(dlg.values())
            settings.save(self.s)
            if (self.s.get("theme"), self.s.get("text_scale")) != old_look:
                self._apply_branding()
            self._update_cull_note()
            previewcache.configure(self.s)
            import threading   # apply a smaller limit straight away
            threading.Thread(target=previewcache.prune, daemon=True).start()
            self.loader.set_workers(cpu_workers(self.s))
            self._refresh_folders()
            self._show_info(self._current())
            self._fetch_tamil()

    def _update_cull_note(self):
        s = self.s
        if not s.get("culling"):
            self.cull_note.setText("Focus check: off  (turn on in More settings)")
        elif s.get("cull_mode") == "flag":
            self.cull_note.setText("Focus check: on – Sharp / Culled tagged in .xmp only")
        else:
            self.cull_note.setText(f"Focus check: on – each bird/mammal folder gets "
                                   f"'{s.get('cull_sharp_folder', 'Sharp')}' and '{s.get('cull_reject_folder', 'Culled')}'")

    def _engine_changed(self):
        pass

    def _grey_cloud_engines(self):
        for i in range(self.engine.count()):
            if self.engine.itemData(i) in ("gemini", "claude", "hybrid"):
                item = self.engine.model().item(i)
                base = item.text().split("  (")[0]
                if self.cloud_ok:
                    if self.engine.itemData(i) != "hybrid" or self.offline_ok:
                        item.setEnabled(True); item.setText(base)
                else:
                    item.setEnabled(False); item.setText(base + "  (offline-only installation)")

    def _enable_cloud(self):
        from .capabilities import set_install_mode
        if QMessageBox.question(self, "Cloud AI",
                                "Allow cloud AI (Gemini / Claude) as an option?\n\nNothing changes until you add a key "
                                "and choose a cloud or Smart Hybrid engine. Only small JPEG previews are sent, "
                                "never your RAW files.") != QMessageBox.Yes:
            return
        set_install_mode("hybrid")
        self.cloud_ok = True
        self._grey_cloud_engines()
        self.btn_cloud.setVisible(False)
        self._engine_changed()
        self._keys()

    def _install_offline(self):
        from .gui_widgets import InstallOfflineDialog
        InstallOfflineDialog(self).exec()

    def _open_viewer(self):
        """Open the fast viewer on this folder's photos, starting at the selected one."""
        from .gui_viewer import ViewerWindow
        items = list(self.model.all)
        cur = self._current()
        if items:
            files = [it.raw.path for it in items]
            start = files.index(cur.raw.path) if cur is not None and cur.raw.path in files else 0
            decisions = {str(it.raw.path): it for it in items if it.decision.status != "pending"}
            self._viewer = ViewerWindow(files, start, decisions)
        else:
            self._viewer = ViewerWindow()
            folder = self.input.text().strip()
            if folder and Path(folder).is_dir():
                self._viewer.open_path(Path(folder))
        self._viewer.show()

    def _life_list(self):
        from .gui_lifelist import LifeListDialog
        LifeListDialog(self.s, self).exec()

    # ================================================================ Tamil names (app only)
    def _tamil(self, scientific: str) -> str:
        if not scientific or not self.s.get("show_tamil_names", True):
            return ""
        from .tamil import shared
        return shared().get(scientific)

    def _tamil_line(self, scientific: str) -> str:
        """The Tamil name for the panels (or that it is still being looked up)."""
        if not scientific or not self.s.get("show_tamil_names", True):
            return ""
        name = self._tamil(scientific)
        if name:
            return name
        if scientific in getattr(self, "_tamil_pending", set()):
            return "\u0ba4\u0bae\u0bbf\u0bb4\u0bcd \u0baa\u0bc6\u0baf\u0bb0\u0bcd\u2026"   # "Tamil name..." (looking up)
        return ""

    def _fetch_tamil(self):
        """Look up Tamil names for the shoot's birds and mammals in the background, then show them."""
        if not self.s.get("show_tamil_names", True) or getattr(self, "_tamil_busy", False):
            return
        from .tamil import shared
        names = {it.decision.scientific for it in self.model.all if it.decision.scientific}
        names |= {g[1] for it in self.model.all for g in (it.decision.guesses or []) if g[1]}
        todo = shared().missing(names)
        if not todo:
            return
        self._tamil_busy = True
        key = self.s.get("ebird_api_key", "")

        self._tamil_pending = set(todo)

        def done(n):
            self._tamil_busy = False
            self._tamil_pending = set()
            self._refresh_folders()            # also redraws the folder cards
            self._show_info(self._current())
            self._update_folder_actions()
            if self._reviewing:
                self._review_show()
            if n:
                self.status.setText(f"Tamil names: {n} found.")

        def fail(msg):
            self._tamil_busy = False
            self._tamil_pending = set()
            self._log(f"Tamil names not available right now: {msg}")
        run_bg(self, lambda: shared().fetch(todo, key, log=lambda m: None), done, fail)

    def _about(self):
        from . import APP_DIR
        box = QMessageBox(self)
        box.setWindowTitle("About Vaanam")
        box.setTextFormat(Qt.RichText)
        box.setText(f"<h3>Vaanam {__version__}</h3>"
                    "<p>\u0bb5\u0bbe\u0ba9\u0bae\u0bcd (Vaanam) means <i>sky</i> in Tamil.</p>"
                    "<p>Sorts wildlife RAW photos into species folders (English, scientific and Tamil names), "
                    "groups bursts, checks focus, writes Lightroom keywords and keeps a life list.</p>"
                    f"<p>Created by <b>Varun Marimuthu</b>. {COPYRIGHT}.<br>"
                    "Built with AI assistance from Claude (Anthropic).</p>"
                    "<p>Free software under the <b>GNU General Public License v3</b> (or later): you may use, "
                    "study, share and change it; versions you distribute must stay under the GPL. No warranty - "
                    "the AI's identifications can be wrong.<br>"
                    "<a href='https://github.com/varunmarimuthu-alt/vaanam'>github.com/varunmarimuthu-alt/vaanam</a></p>"
                    "<p><b>Disclaimer:</b> provided as is, without any warranty. Identifications are made by AI "
                    "and can be wrong - check before you rely on them (e.g. for records or eBird). Keep backups "
                    "of your photos; Vaanam copies by default but you use it at your own risk.</p>"
                    "<p>Vaanam is built on open-source software, AI models and public data - see "
                    "THIRD-PARTY-NOTICES.md for every one and its licence.</p>"
                    f"<p style='color:gray'>{APP_DIR}</p>")
        b_lic = box.addButton("Licence", QMessageBox.ActionRole)
        b_third = box.addButton("Third-party notices", QMessageBox.ActionRole)
        box.addButton("Close", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is b_lic:
            self._open_doc("LICENSE")
        elif box.clickedButton() is b_third:
            self._open_doc("THIRD-PARTY-NOTICES.md")

    # ================================================================ logo
    def _apply_branding(self):
        icon = gui_theme.app_icon(self.s)
        self.setWindowIcon(icon)
        app = QApplication.instance()
        if app is not None:
            app.setWindowIcon(icon)
            _apply_theme(app, self.s)
        try:
            self.logo.setPixmap(branding.qpixmap(self.s, 40))
        except Exception:
            pass
        self.brand.setText(self.s.get("brand_title") or "Vaanam")
        self.setWindowTitle(f"{self.s.get('brand_title') or 'Vaanam'} {__version__}")
        try:
            self.grid.viewport().update()
        except Exception:
            pass

    def _logo_dialog(self):
        from .gui_branding import LogoDialog
        dlg = LogoDialog(self.s, self)
        if not dlg.exec():
            return
        try:
            self.s.update(dlg.save())
        except Exception as e:
            QMessageBox.warning(self, "Logo", f"The logo could not be saved: {e}")
            return
        settings.save(self.s)
        self._apply_branding()
        import threading   # Desktop / Start-menu shortcut icons (Windows); takes a moment, so in the background
        threading.Thread(target=branding.update_windows_shortcuts, args=(self._log,), daemon=True).start()
        self.status.setText("Logo saved. Shortcut icons on the Desktop and Start menu update in a few seconds.")

    def _keys(self, first_run: bool = False):
        dlg = WelcomeDialog(self.s, self, first_run=first_run)
        dlg.exec()
        settings.save(self.s)
        self._grey_cloud_engines()
        self._update_key_state()
        self.engine.setCurrentIndex(max(self.engine.findData(self.s.get("engine", "offline")), 0))

    def _keys_if_needed(self) -> bool:
        """A cloud-only AI without its key: ask for the key now (the only time keys are asked after setup)."""
        need = {"gemini": "gemini_api_key", "claude": "claude_api_key"}.get(self.s.get("engine", ""))
        if not need or (self.s.get(need) or "").strip():
            return True
        self._keys()
        if (self.s.get(need) or "").strip():
            return True
        QMessageBox.information(self, "Vaanam", "That AI needs its key. Add it under Options > Keys, or choose "
                                               "'This PC (offline AI)' under Options > Identify with.")
        return False

    def _sync_region(self):
        self.place_box.line.setText(self.s.get("place", ""))
        self.place_box._show_info()

    def _ask_location(self, folder) -> bool:
        """No place chosen yet: ask once (or carry on with no species list at all)."""
        s = self.s
        if (s.get("place") or "").strip() or not s.get("ask_location", True):
            return True
        text, ok = QInputDialog.getText(self, "Where were these taken?",
                                        "Type the place (e.g. Thattekad) - or leave it empty to allow any "
                                        "species in the world:")
        if ok and isinstance(text, str) and text.strip():
            self.place_box.line.setText(text.strip())
            self.place_box._typed()
        return True

    # ================================================================ running
    def _busy(self, busy: bool):
        for b in (self.btn_preview, self.btn_sort, self.btn_undo):
            b.setEnabled(not busy)
        plan = self.plan or self._last_plan
        self.btn_apply.setEnabled(not busy and plan is not None and not getattr(plan, "finalised", False))
        self.btn_cancel.setEnabled(busy)
        self.bar.setVisible(busy); self.bar_lab.setVisible(busy)
        if not hasattr(self, "_ticker"):        # elapsed time keeps counting even during a long step
            self._ticker = QTimer(self); self._ticker.setInterval(1000)
            self._ticker.timeout.connect(self._tick)
        if busy:
            self._ticker.start()
        else:
            self._ticker.stop()
        if hasattr(self, "fx_start"):
            self._update_folder_actions()
        self._update_steps()

    def _log(self, msg):
        self.logbox.appendPlainText(msg)
        try:
            from . import errorlog
            errorlog.activity(msg)        # always kept in the error log too
        except Exception:
            pass
        low = str(msg).lower()
        if any(w in low for w in ("error", "failed", "traceback", "could not", "exception")) \
                and hasattr(self, "btn_log") and not self.btn_log.isChecked():
            self.btn_log.setText("Activity \u26a0")      # something went wrong: details in the Activity log

    def _sort_now(self):
        if QMessageBox.question(self, "Sort now",
                                "Identify the photos and apply the results now?\n"
                                f"Files: {self.transfer.currentText()}.\nYou can undo this afterwards.") \
                == QMessageBox.Yes:
            self._start("sort")

    def _start(self, mode, use_plan=False, targets=None, scope="same", engine=""):
        folder = self.input.text().strip()
        if not folder or not Path(folder).is_dir():
            QMessageBox.warning(self, "Vaanam", "Choose the folder that holds your RAW files.")
            return
        if self._thread is not None and self._thread.isRunning():
            return
        self._collect()
        if not self._keys_if_needed():
            return
        if mode == "sort" and self.s["transfer"] == "none" and not self.s["write_xmp"]:
            QMessageBox.warning(self, "Vaanam", "Choose Copy or Move under Output > Files, and/or tick "
                                                  "'Write keywords to .xmp'.")
            return
        if not use_plan and not self._ask_location(folder):
            return
        if mode == "preview":   # start from a clean library: every photo waiting, folders fill in as it goes
            if self._reviewing:
                self._review_end()
            self.plan = None; self._last_plan = None
            if not self.model.all:
                self._load_folder(force=True)
            for it in self.model.all:
                it.decision = Decision("", "pending", reason="waiting")
            self.model.refresh_items(self.model.all)
            self._refresh_folders()
            self.nav = NavHistory()
            self._current_folder = ""
            self._auto_nav = False
            self._sorted_view = True            # the explorer now shows the species folders as they fill
        self._by_path = {os.path.normcase(str(Path(it.raw.path).resolve())): it for it in self.model.all}
        self._thread = QThread(self)
        self._last_start = (mode, use_plan, targets, scope, engine)
        job_s = dict(self.s)
        if getattr(self, "_force_cpu", False):
            job_s["device"] = "cpu"            # after a crash: the graphics card is left out this time
            self._force_cpu = False
        kind = ProcWorker if self.s.get("worker_process", True) else Worker
        try:
            self.worker = kind(job_s, folder, self.output.text().strip() or None, mode,
                               (self.plan or self._last_plan) if use_plan else None, targets, scope, engine)
        except Exception:
            self._log(traceback.format_exc())       # could not pack the job: run it in the window instead
            self.worker = Worker(job_s, folder, self.output.text().strip() or None, mode,
                                 (self.plan or self._last_plan) if use_plan else None, targets, scope, engine)
        self.worker.moveToThread(self._thread)
        self._thread.started.connect(self.worker.run)
        self.worker.log.connect(self._log)
        self.worker.progress.connect(self._progress)
        self.worker.items.connect(self._live_items)
        self.worker.suggested.connect(self._fx_suggested)
        self.worker.finished.connect(self._done)
        self.worker.failed.connect(self._failed)
        self.worker.finished.connect(self._thread.quit)
        self.worker.failed.connect(self._thread.quit)
        self._thread.finished.connect(self.worker.deleteLater)
        self.clock.reset()
        self._busy(True)
        self.status.setText("Starting…")
        self._thread.start()

    def _cancel(self):
        if self.worker:
            self.worker.cancel()
            self.status.setText("Stopping…")

    def _tick(self):
        done, total = getattr(self, "_last_prog", (0, 0))
        if self.clock.started is not None:
            self.clock.touch()
            self.bar_lab.setText(self.clock.text(done, total))

    def _progress(self, done, total, msg):
        self.bar.setMaximum(max(total, 1)); self.bar.setValue(min(done, max(total, 1)))
        self.clock.update(done, total, stage_of(msg))
        self._last_prog = (done, total)
        self.bar_lab.setText(self.clock.text(done, total))
        self.status.setText(msg)

    def _live_items(self, items):
        """Results arriving during a run: update those photos and (a moment later) the folder list."""
        changed = []
        if len(getattr(self, "_by_path", {})) != len(self.model.all):   # the folder finished loading meanwhile
            self._by_path = {os.path.normcase(str(Path(m.raw.path).resolve())): m for m in self.model.all}
        for src in items:
            key = os.path.normcase(str(Path(src.raw.path).resolve()))
            it = self._by_path.get(key)
            if it is None:
                continue
            if it is not src:
                it.decision, it.burst, it.burst_size, it.keyframe = src.decision, src.burst, src.burst_size, src.keyframe
            changed.append(it)
        if changed:
            self.model.refresh_items(changed)
            if not getattr(self, "_folders_pending", False):
                self._folders_pending = True
                QTimer.singleShot(400, self._flush_folders)

    def _flush_folders(self):
        self._folders_pending = False
        self._refresh_folders()
        self._update_counts()
        if self.plan is None and not getattr(self, "_auto_nav", True) and self.stack.currentIndex() in (0, 1) \
                and any(i.decision.status not in ("pending", "") for i in self.model.all):
            self._auto_nav = True
            self._navigate("")            # the folders fill in (as cards) while the photos are identified

    def _done(self, plan, mode):
        if mode == "suggest":
            self._busy(False)
            self.status.setText("The AI looked again - pick one of the suggestions on the right.")
            return
        if mode == "reidentify":
            self._busy(False)
            self._mark_lifers(self.model.all)
            self.model.refresh_items(self.model.all)
            self._refresh_folders(); self._update_counts(); self._selection_changed()
            self._fetch_tamil()
            self.status.setText("Re-identified. Check the folders; fix anything with 'Wrong species?' on the right.")
            return
        self.plan = plan        # stays editable after Finalise: corrections then move the sorted files
        self._last_plan = plan
        if mode == "preview":
            self.history.clear()
        if mode != "sort" or not self.model.lifers:   # after Finalise they are on the life list: keep the badges
            self._mark_lifers(plan.items)
        self.model.set_items(plan.items)
        self._after_items_changed()
        self._fetch_tamil()
        if mode == "sort":
            self._learn(plan)
            plan.finalised = True
            self._after_finalise()
        self._busy(False)
        if mode == "sort":
            how = {"copy": "copied into", "move": "moved into", "none": "tagged; sorted folders in"}[transfer_mode(self.s)]
            self.status.setText(f"Finalised: {len(plan.items)} photos {how} {plan.output_dir}." + self._learn_note(plan))
        else:
            self.status.setText("Identified. Check the species folders (open now), review the unsure photos, "
                                "then Finalise.")
        self._navigate(self._current_folder if mode == "sort" and self._current_folder in self._tree() else "",
                       record=mode == "preview")
        QTimer.singleShot(150, lambda: self._summary_card(plan, mode))
        speed = getattr(plan, "speed", None) or {}
        if speed.get("text"):
            self._log(speed["text"])
            if speed.get("tip"):
                self.status.setText(self.status.text() + f"  ({speed['per_photo']:.2f} s/photo - slowest step: {speed['bottleneck']}; see Log)")

    def _failed(self, msg):
        self._busy(False)
        self.status.setText(msg)
        kind = getattr(self.worker, "fail_kind", "") if self.worker is not None else ""
        if kind == "cancelled":
            return
        self.btn_log.setChecked(True)
        from .engine_host import CRASHED
        if kind == CRASHED:
            from . import errorlog
            details = errorlog.last_crash_text(name="worker", latest=True)
            errorlog.log.error("Worker crashed: %s%s", msg, ("\n" + details) if details else "")
            box = QMessageBox(self)
            box.setWindowTitle("Vaanam")
            box.setIcon(QMessageBox.Warning)
            box.setText("The photo worker stopped unexpectedly - Vaanam itself is fine and nothing was lost.\n\n"
                        "This usually comes from the graphics card driver. Run it again on the CPU (slower, but "
                        "it avoids the graphics card)?")
            if details:
                box.setDetailedText(details)
            b_cpu = box.addButton("Run again on the CPU", QMessageBox.AcceptRole)
            b_again = box.addButton("Run again", QMessageBox.ActionRole)
            b_logs = box.addButton("Open error logs", QMessageBox.ActionRole)
            box.addButton("Close", QMessageBox.RejectRole)
            box.exec()
            c = box.clickedButton()
            last = getattr(self, "_last_start", None)
            if c is b_logs:
                self._open_error_logs()
            elif last and c in (b_cpu, b_again):
                self._force_cpu = c is b_cpu
                mode, use_plan, targets, scope, engine = last
                QTimer.singleShot(200, lambda: self._start(mode, use_plan, targets, scope, engine))
            return
        QMessageBox.warning(self, "Vaanam", msg)

    def _undo(self):
        folder = self.input.text().strip()
        if not folder:
            return
        out = find_undo_folder(folder, {**self.s, "output_folder": self.output.text().strip()})
        if not latest_manifest(out):
            QMessageBox.information(self, "Undo", "No sort to undo for this folder.")
            return
        if QMessageBox.question(self, "Undo", "Put every file from the last sort back where it was?") \
                == QMessageBox.Yes:
            msgs = []
            undo(out, log=msgs.append)
            self._log("\n".join(msgs))
            self.status.setText(" ".join(msgs))
            self.plan = None; self._last_plan = None
            self._busy(False)
            self._load_folder(force=True)

    def _open_output(self):
        folder = self.input.text().strip()
        if not folder:
            return
        out = default_output(folder, {**self.s, "output_folder": self.output.text().strip()})
        target = str(out if Path(out).is_dir() else folder)
        if sys.platform.startswith("win"):
            os.startfile(target)  # noqa
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])

    def closeEvent(self, e):
        if self._thread and self._thread.isRunning():
            if QMessageBox.question(self, "Vaanam", "A sort is running. Stop it and quit?") != QMessageBox.Yes:
                e.ignore(); return
            self._cancel(); self._thread.quit(); self._thread.wait(10000)
        self._save_splits()
        self.loader.clear_queue()
        e.accept()


COPYRIGHT = "\u00a9 2026 Varun Marimuthu"


class _ListSignals(QObject):
    """From the background list download to the window (thread-safe)."""
    msg = Signal(str)
    log = Signal(str)
    done = Signal(object)


class _WheelGuard(QObject):
    """The mouse wheel scrolls the panel; it never changes a drop-down, number box or slider by accident.
    (Click the box first if you do want to turn the wheel on it.)"""

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel and isinstance(obj, (QComboBox, QAbstractSpinBox)) and not obj.hasFocus():
            area = obj.parentWidget()
            while area is not None and not isinstance(area, QScrollArea):
                area = area.parentWidget()
            if area is not None:
                QApplication.sendEvent(area.verticalScrollBar(), event)
            return True
        return False


_WHEEL_GUARD = _WheelGuard()


class _ClickLabel(QLabel):
    clicked = Signal()

    def mousePressEvent(self, e):
        self.clicked.emit()


def _apply_theme(app, s: dict) -> None:
    """Dark or light theme, the logo's accent colour and the chosen text size."""
    try:
        scale = min(max(float(s.get("text_scale", 1.0) or 1.0), 0.8), 1.5)
    except (TypeError, ValueError):
        scale = 1.0
    theme = "light" if s.get("theme") == "light" else "dark"
    try:
        gui_theme.apply(app, branding.accent(s), theme=theme, text_scale=scale)
    except Exception:
        traceback.print_exc()
        gui_theme.apply(app, branding.accent(s))


def run() -> int:
    from ._console import ensure_streams
    ensure_streams()
    branding.set_windows_app_id()       # own taskbar button and icon (not Python's)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    from . import APP_DIR, errorlog
    errorlog.setup(__version__)              # the error log runs all the time (user_data/Error logs)
    prev = errorlog.mark_running(__version__)
    # (0.19 loaded Qt WebEngine / Chromium here for a built-in browser; it crashed on some PCs and then
    #  stopped Vaanam from starting. Vaanam no longer uses it.)
    app = QApplication(sys.argv)
    app.setApplicationName("Vaanam")
    try:
        from PySide6.QtCore import qInstallMessageHandler
        qInstallMessageHandler(errorlog.qt_message_handler)
    except Exception:
        pass
    s = settings.load()
    _apply_theme(app, s)
    app.setWindowIcon(gui_theme.app_icon(s))
    crashed = ""
    if prev:
        pid = int(prev.get("pid") or 0)
        if errorlog.pid_alive(pid):
            ans = QMessageBox.question(None, "Vaanam", "Vaanam is still running (or stuck) from before.\n\n"
                                       "Close it and start again?")
            if ans == QMessageBox.Yes:
                errorlog.end_process(pid)
            else:
                errorlog.restore_marker(prev)     # the other Vaanam keeps running; it is not a crash
                return 0
        elif prev.get("version") != __version__:
            prev = None          # a crash of an older version (fixed since): not reported again after updating
        else:
            crashed = errorlog.last_crash_text()
            errorlog.log.warning("The previous run did not close normally.%s",
                                 ("\n" + crashed) if crashed else "")
        import threading
        threading.Thread(target=errorlog.end_orphan_browsers, args=(APP_DIR,), daemon=True).start()
    try:
        w = MainWindow()
    except Exception:
        errorlog.log.exception("The window could not be created")
        QMessageBox.critical(None, "Vaanam", "Vaanam could not start. The details are in the error log:\n"
                             f"{errorlog.today_file()}")
        return 1
    w.show()
    if prev and not errorlog.pid_alive(int(prev.get("pid") or 0)) and prev.get("version") == __version__:
        QTimer.singleShot(800, lambda: w._after_crash(crashed))
    rc = app.exec()
    errorlog.mark_closed()
    return rc
