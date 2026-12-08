# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Widgets for the main window: eBird checklist panel, location prompt, review panel."""
from __future__ import annotations

from PySide6.QtCore import QObject, QRunnable, QThread, QThreadPool, QUrl, Qt, Signal
from PySide6.QtGui import QDesktopServices, QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QGroupBox, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QPushButton, QVBoxLayout, QWidget,
)

from . import settings
from .ebird import (COUNTRY_NAMES, PRESETS, EBird, apply_selection, checklist_summary,
                    download_checklists, preset_place_names)

ANY = "(whole area)"


# ---------------------------------------------------------------- background helper

class Task(QObject):
    """Runs a plain function in a background thread."""
    done = Signal(object)
    failed = Signal(object)     # (object, like Relay.fire: Qt cannot connect a str signal to an object signal)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn())
        except Exception as e:
            self.failed.emit(str(e))


_running: set = set()


class Relay(QObject):
    """Runs a callback in the window's thread, whichever thread sends to it.

    0.20.0 crashed ("Windows fatal exception: access violation") because a plain Python function connected
    to a signal that is emitted in a background thread runs IN that background thread - so the window was
    redrawn from the wrong thread. A Relay lives in the window's thread and is connected with a queued
    connection, so the callback always runs there."""
    fire = Signal(object)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.fire.connect(self._call, Qt.QueuedConnection)

    def _call(self, value):
        self.fn(value)


def run_bg(parent, fn, on_done, on_fail=None):
    """Run fn() in a background thread; on_done(result) / on_fail(message) run in the window's thread."""
    th = QThread(parent)
    task = Task(fn)
    task.moveToThread(th)
    ok, bad = Relay(on_done), Relay(on_fail or (lambda _m: None))   # created here: in the window's thread
    th.started.connect(task.run)
    task.done.connect(ok.fire)
    task.failed.connect(bad.fire)
    task.done.connect(th.quit)
    task.failed.connect(th.quit)
    pair = (th, task, ok, bad)
    _running.add(pair)
    th.finished.connect(lambda: _running.discard(pair))
    th.start()


# ---------------------------------------------------------------- region picker

class RegionPicker(QWidget):
    """Rough area presets, or country > state > district > park/hotspot from eBird."""
    changed = Signal()

    def __init__(self, s: dict, parent=None, vertical: bool = False):
        super().__init__(parent)
        self.s = s
        self.preset = QComboBox()
        self.preset.addItem("Quick pick: rough area...", "")
        for label in PRESETS:
            self.preset.addItem(label, label)
        self.country, self.state, self.district, self.park = (QComboBox() for _ in range(4))
        for cb, w in ((self.country, 170), (self.state, 170), (self.district, 150), (self.park, 260)):
            cb.setMinimumWidth(w)
            cb.setEnabled(False)
        self.country.setEditable(True)
        self.park.setToolTip("National parks, sanctuaries and other eBird hotspots, most species first")
        if vertical:
            row = QVBoxLayout(self); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(5)
            row.addWidget(self.preset)
            hint = QLabel("or precisely:"); hint.setObjectName("dim")
            row.addWidget(hint)
            for w in (self.country, self.state, self.district, self.park):
                w.setMinimumWidth(0)
                row.addWidget(w)
        else:
            row = QHBoxLayout(self); row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(self.preset, 2)
            row.addWidget(QLabel("or"))
            for w in (self.country, self.state, self.district, self.park):
                row.addWidget(w, 1)
        self.preset.currentIndexChanged.connect(self._preset_picked)
        self.country.activated.connect(lambda _i: self._load_states())
        self.state.activated.connect(lambda _i: self._load_children())
        self.district.activated.connect(lambda _i: self._load_parks(self._code(self.district) or self._code(self.state)))
        self._busy = False

    def _eb(self):
        return EBird(self.s.get("ebird_api_key", ""), log=lambda m: None)

    @staticmethod
    def _code(cb):
        return cb.currentData() or ""

    @staticmethod
    def _fill(cb, rows, any_label=ANY):
        cb.blockSignals(True)
        cb.clear()
        cb.addItem(any_label, "")
        for row in rows:
            cb.addItem(row[1] if len(row) < 3 else f"{row[1]}  ({row[2]} sp.)", row[0])
        cb.setEnabled(bool(rows))
        cb.blockSignals(False)

    def load_countries(self):
        if not self.s.get("ebird_api_key"):
            return
        def done(rows):
            self._fill(self.country, rows, "Country...")
            self.country.setEnabled(True)
        run_bg(self, lambda: self._eb().countries(), done, lambda m: self.changed.emit())

    def _preset_picked(self, _i):
        if self.preset.currentData():
            self.country.setCurrentIndex(0)
            for cb in (self.state, self.district, self.park):
                self._fill(cb, [])
        self.changed.emit()

    def _load_states(self):
        code = self._code(self.country)
        self.preset.setCurrentIndex(0)
        for cb in (self.state, self.district, self.park):
            self._fill(cb, [])
        if code:
            run_bg(self, lambda: self._eb().subregions(code), lambda r: (self._fill(self.state, r), self.changed.emit()))
            self._load_parks(code)
        self.changed.emit()

    def _load_children(self):
        code = self._code(self.state)
        self._fill(self.district, [])
        if code:
            run_bg(self, lambda: self._eb().subregions(code, "subnational2"), lambda r: self._fill(self.district, r))
        self._load_parks(code or self._code(self.country))
        self.changed.emit()

    def _load_parks(self, region):
        self._fill(self.park, [])
        if region:
            def done(rows):
                self._park_coords = {r[0]: (r[3], r[4]) for r in rows if len(r) > 4 and r[3] is not None}
                self._fill(self.park, rows, "Park / hotspot (optional)")
            run_bg(self, lambda: self._eb().hotspots(region)[:400], done)
        self.changed.emit()

    def selection(self) -> dict | None:
        """The picked area: eBird codes for birds plus where to look up mammals on iNaturalist.

        {'preset': label, 'inat_places': [...]}  or
        {'codes': [...], 'label': text, 'inat_places': [...], 'inat_point': [lat, lng, km]}  or None."""
        for cb in (self.park, self.district, self.state, self.country):
            if self._code(cb):
                names = [c.currentText().split("  (")[0] for c in (self.country, self.state, self.district, self.park)
                         if self._code(c)]
                sel = {"codes": [self._code(cb)], "label": " / ".join(names), "inat_places": [], "inat_point": []}
                coords = getattr(self, "_park_coords", {}).get(self._code(self.park))
                if self._code(self.park) and coords:
                    sel["inat_point"] = [coords[0], coords[1], 30]      # mammals within 30 km of the park
                elif self._code(self.state):
                    sel["inat_places"] = [self.state.currentText()]     # state lists are far more complete
                else:
                    code = self._code(self.country)
                    sel["inat_places"] = [COUNTRY_NAMES.get(code, self.country.currentText())]
                return sel
        if self.preset.currentData():
            return {"preset": self.preset.currentData(), "inat_places": preset_place_names(self.preset.currentData()),
                    "inat_point": []}
        return None


# ---------------------------------------------------------------- species checklist panel

class EBirdPanel(QGroupBox):
    """Species checklists for the area you shoot in: birds from eBird, mammals (plus reptiles and
    amphibians) from iNaturalist. The offline BioCLIP 2 engine then only picks species found there."""
    applied = Signal()

    def __init__(self, s: dict, parent=None, compact: bool = False):
        super().__init__("" if compact else
                         "Species checklists  (birds from eBird, mammals from iNaturalist - the offline engine "
                         "only picks species found there)", parent)
        self.s = s
        self.key_state = QLabel(""); self.key_state.setObjectName("dim")
        self.bkey = QPushButton("API keys\u2026")
        self.bkey.setToolTip("Add or change the eBird key (free) and cloud AI keys")
        self.bkey.clicked.connect(self._open_keys)
        self.use = QCheckBox("Use eBird for birds"); self.use.setChecked(s.get("use_ebird", True))
        self.use.toggled.connect(self._use_toggled)
        note = QLabel("Mammals, reptiles and amphibians come from iNaturalist - no key needed.")
        note.setObjectName("dim"); note.setWordWrap(True)
        self.picker = RegionPicker(s, vertical=compact)
        self.btn = QPushButton("Download checklists")
        self.btn.clicked.connect(self._download)
        self.info = QLabel(self._active_text()); self.info.setWordWrap(True)
        v = QVBoxLayout(self)
        if compact:
            self.info.setObjectName("dim")
            v.setContentsMargins(10, 8, 10, 10); v.setSpacing(6)
            v.addWidget(self.use)
            k = QHBoxLayout(); k.addWidget(self.key_state, 1); k.addWidget(self.bkey); v.addLayout(k)
            v.addWidget(note)
            v.addWidget(self.picker)
            v.addWidget(self.btn)
            v.addWidget(self.info)
        else:
            top = QHBoxLayout(); top.addWidget(self.use); top.addWidget(self.key_state); top.addWidget(self.bkey)
            top.addWidget(note); top.addWidget(self.info, 1)
            bottom = QHBoxLayout(); bottom.addWidget(self.picker, 1); bottom.addWidget(self.btn)
            v.addLayout(top); v.addLayout(bottom)
        self._show_key_state()
        if s.get("ebird_api_key"):
            self.picker.load_countries()

    def _show_key_state(self):
        self.key_state.setText("eBird key: set \u2713" if self.s.get("ebird_api_key") else "eBird key: not set")

    def _open_keys(self):
        WelcomeDialog(self.s, self.window()).exec()
        settings.save(self.s)
        self.refresh_key()

    def refresh_key(self):
        """Called after the API keys dialog: pick up a new or changed eBird key."""
        self._show_key_state()
        self.info.setText(self._active_text())
        if self.s.get("ebird_api_key"):
            self.picker.load_countries()

    def _active_text(self) -> str:
        label = self.s.get("ebird_region_label")
        gps = "Photos with GPS use their own location first. " if self.s.get("use_gps", False) else ""
        nokey = "" if self.s.get("ebird_api_key") else \
            " Without an eBird key: pick a rough area; birds then also come from iNaturalist."
        if label:
            return f"{gps}Active area: {label}.{nokey}"
        return f"{gps}No area chosen yet - pick one, or Vaanam asks when you sort.{nokey}"

    def _use_toggled(self, on):
        self.s["use_ebird"] = on
        settings.save(self.s)

    def refresh(self):
        self.info.setText(self._active_text())

    def _download(self):
        sel = self.picker.selection()
        if not sel:
            self.info.setText("Pick a rough area, or a country / state / park, first.")
            return
        self.btn.setEnabled(False)
        self.info.setText("Downloading bird and mammal checklists… (one minute or so the first time)")
        snapshot = dict(self.s)

        def done(result):
            birds, others, sel_ = result
            apply_selection(self.s, sel_)
            settings.save(self.s)
            self.btn.setEnabled(True)
            self.info.setText(checklist_summary(self.s.get("ebird_region_label", ""), birds, others))
            self.applied.emit()

        def fail(msg):
            self.btn.setEnabled(True)
            self.info.setText(f"Checklist download failed: {msg}")
        run_bg(self, lambda: download_checklists(snapshot, sel), done, fail)


# ---------------------------------------------------------------- install offline AI later

class InstallOfflineDialog(QDialog):
    """Adds the offline AI (PyTorch, BioCLIP 2, MegaDetector) to an online-only installation."""
    line = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QPlainTextEdit, QProgressBar
        self.setWindowTitle("Install offline AI")
        self.resize(720, 520)
        v = QVBoxLayout(self); v.setContentsMargins(18, 14, 18, 14)
        t = QLabel("Install the offline AI"); t.setObjectName("species"); v.addWidget(t)
        info = QLabel("Adds BioCLIP 2 (species recognition) and MegaDetector (finds the animal) to Vaanam, so it "
                      "works without internet and without an AI key. Download about 3-5 GB now (the NVIDIA GPU "
                      "version if you have an NVIDIA card) and about 5 GB of models the first time you sort. "
                      "Everything goes into the Vaanam folder. Takes 10-30 minutes.")
        info.setWordWrap(True); info.setObjectName("dim"); v.addWidget(info)
        self.out = QPlainTextEdit(); self.out.setObjectName("activity"); self.out.setReadOnly(True)
        self.bar = QProgressBar(); self.bar.setRange(0, 0); self.bar.setVisible(False)
        v.addWidget(self.out, 1); v.addWidget(self.bar)
        bb = QDialogButtonBox()
        self.go = bb.addButton("Install now", QDialogButtonBox.AcceptRole); self.go.setObjectName("primary")
        bb.addButton("Close", QDialogButtonBox.RejectRole)
        self.go.clicked.connect(self._start)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.line.connect(self.out.appendPlainText)

    def _start(self):
        from .installer import install_offline
        self.go.setEnabled(False); self.bar.setVisible(True)
        self.out.appendPlainText("Starting\u2026")
        run_bg(self, lambda: install_offline(log=self.line.emit), self._done, lambda m: self._done(False, m))

    def _done(self, ok, msg=""):
        self.bar.setVisible(False)
        if msg:
            self.out.appendPlainText(msg)
        if ok:
            from PySide6.QtWidgets import QApplication, QMessageBox
            if QMessageBox.question(self, "Offline AI installed",
                                    "Restart Vaanam now to use the offline AI?") == QMessageBox.Yes:
                import subprocess
                import sys
                from . import APP_DIR
                subprocess.Popen([sys.executable, "-m", "wildsort"], cwd=str(APP_DIR))
                QApplication.quit()
        else:
            self.go.setEnabled(True)
            self.go.setText("Try again")


# ---------------------------------------------------------------- welcome / API keys

class WelcomeDialog(QDialog):
    """Shown once at first start (and from the 'API keys' button): eBird key + cloud AI keys."""

    def __init__(self, s: dict, parent=None, first_run: bool = False):
        super().__init__(parent)
        from . import keys
        self.s = s
        self.setWindowTitle("Welcome to Vaanam" if first_run else "API keys")
        self.resize(620, 0)
        v = QVBoxLayout(self); v.setContentsMargins(22, 18, 22, 16); v.setSpacing(10)
        if first_run:
            t = QLabel("Welcome to Vaanam"); t.setObjectName("species"); v.addWidget(t)
        from .capabilities import cloud_allowed, offline_available
        online_only = not offline_available()
        offline_only = not cloud_allowed()
        if online_only:
            warn = QLabel("<b>Online-only installation:</b> Vaanam identifies photos with a cloud AI, so add a "
                          "Gemini or Claude key below. (The offline AI can be added later: Recognition \u203a "
                          "Install offline AI.)")
            warn.setWordWrap(True); v.addWidget(warn)
        intro = QLabel("All keys are optional - Vaanam works fully offline without any. Add them now or later "
                       "with the <b>API keys</b> button in the top bar. Keys are stored only on this PC "
                       "(user_data\\settings.json).")
        intro.setWordWrap(True); intro.setObjectName("dim"); v.addWidget(intro)

        boxes = []

        def key_row(title, text, url, help_text):
            box = QGroupBox(title)
            g = QVBoxLayout(box); g.setSpacing(5)
            hl = QLabel(help_text); hl.setWordWrap(True); hl.setObjectName("dim"); g.addWidget(hl)
            e = QLineEdit(text); e.setEchoMode(QLineEdit.Password); e.setPlaceholderText("paste key here")
            b = QPushButton("Get a key"); b.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(url)))
            st = QLabel(""); st.setObjectName("dim")
            row = QHBoxLayout(); row.addWidget(e, 1); row.addWidget(b); g.addLayout(row); g.addWidget(st)
            v.addWidget(box)
            boxes.append(box)
            return e, st

        self.ebird, self.ebird_st = key_row(
            "eBird (free) - official bird checklists", s.get("ebird_api_key", ""), keys.EBIRD_URL,
            "Lets the offline engine pick only birds recorded where you shoot (any country, state or national park). "
            "Needs a free eBird account.")
        self.gemini, self.gemini_st = key_row(
            "Google Gemini - cloud AI identification (optional)", s.get("gemini_api_key", ""), keys.GEMINI_URL,
            "Used by the Gemini and Hybrid engines. Only a small JPEG preview is sent, never the RAW file. Paid per use "
            "(a free tier exists).")
        self.claude, self.claude_st = key_row(
            "Anthropic Claude - cloud AI identification (optional)", s.get("claude_api_key", ""), keys.CLAUDE_URL,
            "Used by the Claude and Hybrid engines. Only a small JPEG preview is sent. Paid per use.")
        if offline_only:   # keys for cloud AI are not used in an offline-only installation
            for box in boxes[1:]:
                box.setVisible(False)
            note = QLabel("<b>Offline-only installation:</b> photos are identified on this PC only, so no "
                          "Gemini / Claude key is needed. (Recognition \u203a Turn on cloud AI adds that option.)")
            note.setWordWrap(True); v.addWidget(note)

        self.show_keys = QCheckBox("Show keys")
        self.show_keys.toggled.connect(lambda on: [e.setEchoMode(QLineEdit.Normal if on else QLineEdit.Password)
                                                   for e in (self.ebird, self.gemini, self.claude)])
        self.hybrid = QCheckBox("Use Smart Hybrid when a cloud key is set: local AI on the whole shoot, cloud only "
                                "for the unsure ~5-10% - near-cloud accuracy at minimal cost")
        self.hybrid.setChecked((first_run or s.get("engine", "offline") == "hybrid") and not online_only
                               and not offline_only)
        if online_only or offline_only:
            self.hybrid.setEnabled(False)
        self.hybrid.setVisible(not offline_only)
        v.addWidget(self.show_keys)
        v.addWidget(self.hybrid)

        bb = QDialogButtonBox()
        self.btn_test = bb.addButton("Test keys", QDialogButtonBox.ActionRole)
        save = bb.addButton("Save", QDialogButtonBox.AcceptRole)
        save.setObjectName("primary")
        bb.addButton("Skip for now" if first_run else "Cancel", QDialogButtonBox.RejectRole)
        self.btn_test.clicked.connect(self._test)
        bb.accepted.connect(self._save)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)

    def _values(self) -> dict:
        return {"ebird_api_key": self.ebird.text().strip(), "gemini_api_key": self.gemini.text().strip(),
                "claude_api_key": self.claude.text().strip()}

    def _test(self):
        from .keys import test_keys
        vals = self._values()
        labels = {"ebird": self.ebird_st, "gemini": self.gemini_st, "claude": self.claude_st}
        for name, lab in labels.items():
            lab.setText("checking\u2026" if vals[f"{name}_api_key"] else "")
        self.btn_test.setEnabled(False)

        def done(res):
            self.btn_test.setEnabled(True)
            for name, lab in labels.items():
                if name in res:
                    lab.setText("\u2713 works" if res[name] == "ok" else f"\u2715 {res[name]}")
        run_bg(self, lambda: test_keys(vals), done, lambda m: self.btn_test.setEnabled(True))

    def _save(self):
        self.s.update(self._values())
        has_cloud = bool(self.s["gemini_api_key"] or self.s["claude_api_key"])
        from .capabilities import cloud_provider, offline_available
        if not offline_available():
            self.s["engine"] = cloud_provider(self.s) or "gemini"
        elif self.hybrid.isChecked() and has_cloud:
            self.s["engine"] = "hybrid"
            self.s["hybrid_cloud"] = "gemini" if self.s["gemini_api_key"] else "claude"
        elif self.s.get("engine") in ("gemini", "claude", "hybrid") and not has_cloud:
            self.s["engine"] = "offline"
        self.accept()

    def done(self, r):
        self.s["welcome_done"] = True   # shown automatically only once
        super().done(r)


# ---------------------------------------------------------------- ask at the start

class LocationDialog(QDialog):
    """Shown before sorting when there is no GPS in the photos and no area chosen."""

    def __init__(self, s: dict, parent=None):
        super().__init__(parent)
        self.s = s
        self.setWindowTitle("Where were these photos taken?")
        self.resize(640, 520)
        v = QVBoxLayout(self)
        msg = QLabel("These photos have no GPS position. Telling Vaanam roughly where you shot stops it from "
                     "picking a look-alike bird or mammal from another continent. Pick a rough area, or a precise "
                     "country / state / national park below. Bird and mammal lists for it download when you sort.")
        msg.setWordWrap(True)
        v.addWidget(msg)
        self.list = QListWidget()
        for label in PRESETS:
            self.list.addItem(label)
        v.addWidget(self.list, 1)
        if s.get("ebird_api_key"):
            v.addWidget(QLabel("Or precisely (from eBird):"))
            self.picker = RegionPicker(s)
            self.picker.load_countries()
            self.picker.changed.connect(self.list.clearSelection)
            v.addWidget(self.picker)
        else:
            self.picker = None
            hint = QLabel("Tip: add a free eBird API key in the Species checklists panel to pick any state or "
                          "national park and get official eBird bird lists. Mammal lists need no key.")
            hint.setWordWrap(True); hint.setStyleSheet("color: gray")
            v.addWidget(hint)
        self.dont_ask = QCheckBox("Don't ask again (you can still set the area in the bottom panel)")
        v.addWidget(self.dont_ask)
        bb = QDialogButtonBox()
        self.ok = bb.addButton("Use this area", QDialogButtonBox.AcceptRole)
        bb.addButton("Continue without a filter", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        v.addWidget(bb)
        self.list.itemDoubleClicked.connect(lambda _i: self._accept())

    def _accept(self):
        sel = self.picker.selection() if self.picker else None
        if sel is None and self.list.currentItem() is not None and self.list.currentItem().isSelected():
            sel = {"preset": self.list.currentItem().text()}
        if sel is None:
            self.list.setFocus()
            return
        apply_selection(self.s, sel)
        self.accept()

    def done(self, r):
        if self.dont_ask.isChecked():
            self.s["ask_location"] = False
        super().done(r)


# ---------------------------------------------------------------- review panel

class _ImageSignals(QObject):
    ready = Signal(str, QImage)


class _ImageJob(QRunnable):
    """Load a photo for the loupe: the whole frame with the subject boxed, or (zoom) the subject at 100 %."""

    def __init__(self, path, box, signals, zoom=False, size=1400):
        super().__init__()
        self.path, self.box, self.signals, self.zoom, self.size = path, box, signals, zoom, size

    def run(self):
        try:
            from . import rawfiles
            if self.zoom and self.box:
                img = subject_crop(rawfiles.load_preview(self.path, 4000), self.box)
            else:
                from PIL import ImageDraw
                img = rawfiles.load_preview(self.path, self.size)
                if self.box:
                    x0, y0, x1, y1 = self.box
                    w, h = img.size
                    d = ImageDraw.Draw(img)
                    lw = max(2, w // 300)
                    d.rectangle([x0 * w, y0 * h, x1 * w, y1 * h], outline=(255, 200, 0), width=lw)
            img = img.convert("RGB")
            data = img.tobytes("raw", "RGB")
            q = QImage(data, img.width, img.height, 3 * img.width, QImage.Format_RGB888).copy()
            self.signals.ready.emit(str(self.path), q)
        except Exception:
            self.signals.ready.emit(str(self.path), QImage())


def subject_crop(img, box, margin: float = 0.6, min_side: int = 480):
    """Crop a PIL image around the detected animal (box = x0, y0, x1, y1 as fractions), with some room."""
    w, h = img.size
    x0, y0, x1, y1 = box
    cx, cy = (x0 + x1) / 2 * w, (y0 + y1) / 2 * h
    bw, bh = max((x1 - x0) * w, 1), max((y1 - y0) * h, 1)
    cw = min(w, max(bw * (1 + margin), min_side * 1.5))
    ch = min(h, max(bh * (1 + margin), min_side))
    left = min(max(cx - cw / 2, 0), w - cw)
    top = min(max(cy - ch / 2, 0), h - ch)
    return img.crop((int(left), int(top), int(left + cw), int(top + ch)))


class ReviewPanel(QWidget):
    """Shows the selected photo (with the detected subject boxed) and lets you change its folder."""
    edit = Signal(str, str)      # action, value  (dest/<folder>, focus/keeper|reject)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pic = QLabel("Preview a folder, then click a row to see the photo here.")
        self.pic.setAlignment(Qt.AlignCenter)
        self.pic.setMinimumSize(380, 280)
        self.pic.setStyleSheet("background: #222; color: #aaa")
        self.info = QLabel(""); self.info.setWordWrap(True)
        self.dest = QComboBox(); self.dest.setEditable(True); self.dest.setInsertPolicy(QComboBox.NoInsert)
        self.dest.setToolTip("Pick a folder, or type e.g.  Birds/Malabar Grey Hornbill (Ocyceros griseus)")
        b_move = QPushButton("Send here")
        b_keep = QPushButton("Keeper"); b_rej = QPushButton("Reject"); b_rev = QPushButton("Needs Review")
        b_move.clicked.connect(lambda: self.edit.emit("dest", self.dest.currentText().strip()))
        b_keep.clicked.connect(lambda: self.edit.emit("focus", "keeper"))
        b_rej.clicked.connect(lambda: self.edit.emit("focus", "reject"))
        b_rev.clicked.connect(lambda: self.edit.emit("dest", "_Needs_Review"))
        r1 = QHBoxLayout(); r1.addWidget(self.dest, 1); r1.addWidget(b_move)
        r2 = QHBoxLayout(); r2.addWidget(b_keep); r2.addWidget(b_rej); r2.addWidget(b_rev)
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.pic, 1); v.addWidget(self.info); v.addLayout(r1); v.addLayout(r2)
        self.controls = [self.dest, b_move, b_keep, b_rej, b_rev]
        self._signals = _ImageSignals()
        self._signals.ready.connect(self._image_ready)
        self._current = ""
        self._pixmap = None
        self.set_enabled(False)

    def set_enabled(self, on: bool):
        for w in self.controls:
            w.setEnabled(on)

    def set_folders(self, folders: list[str]):
        cur = self.dest.currentText()
        self.dest.clear()
        self.dest.addItems(folders)
        self.dest.setEditText(cur)

    def show_items(self, items, editable: bool):
        self.set_enabled(editable and bool(items))
        if not items:
            self.pic.setText("Click a row to see the photo here."); self._pixmap = None
            self.info.setText("")
            return
        it = items[0]
        d = it.decision
        extra = f"   (+{len(items) - 1} more selected - buttons change all of them)" if len(items) > 1 else ""
        focus = f"   Focus: {it.focus}{' (best of burst)' if it.best else ''}" if it.focus else ""
        self.info.setText(f"<b>{it.raw.path.name}</b>{extra}<br>{d.folder}  -  {d.confidence:.0%}  -  {d.reason}{focus}")
        from .sorter import base_folder
        self.dest.setEditText(base_folder(d.folder) if d.folder else "")
        self._current = str(it.raw.path)
        self.pic.setText("Loading...")
        QThreadPool.globalInstance().start(_ImageJob(it.raw.path, it.box, self._signals))

    def _image_ready(self, path, qimg):
        if path != self._current:
            return
        if qimg.isNull():
            self.pic.setText("Could not show this RAW file.")
            self._pixmap = None
            return
        self._pixmap = QPixmap.fromImage(qimg)
        self._scale()

    def _scale(self):
        if self._pixmap is not None:
            self.pic.setPixmap(self._pixmap.scaled(self.pic.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._scale()
