# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""0.18 window additions: species gallery, compare view, drag-and-drop folders, the first-run page and the
look-alike reference photos. (c) 2026 Varun Marimuthu."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QByteArray, QMimeData, QObject, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QPushButton, QSizePolicy,
    QVBoxLayout, QWidget,
)

PHOTO_MIME = "application/x-vaanam-photos"


def photo_mime() -> QMimeData:
    m = QMimeData()
    m.setData(PHOTO_MIME, QByteArray(b"selection"))
    return m


# ---------------------------------------------------------------- drag & drop onto the Folders list

class FolderDropList(QListWidget):
    """The Folders list on the right: drop photos from the grid on a species to file them there."""
    dropped = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DropOnly)

    @staticmethod
    def _ours(e) -> bool:
        md = e.mimeData()
        return md is not None and md.hasFormat(PHOTO_MIME)

    @staticmethod
    def _pos(e):
        return e.position().toPoint() if hasattr(e, "position") else e.pos()

    def dragEnterEvent(self, e):
        if self._ours(e):
            e.acceptProposedAction()
        else:
            e.ignore()

    def dragMoveEvent(self, e):
        if not self._ours(e):
            e.ignore()
            return
        item = self.itemAt(self._pos(e))
        if item is not None and item.data(Qt.UserRole):
            self.setCurrentItem(item)
            e.acceptProposedAction()
        else:
            e.ignore()

    def dropEvent(self, e):
        if not self._ours(e):
            e.ignore()
            return
        item = self.itemAt(self._pos(e))
        folder = item.data(Qt.UserRole) if item is not None else ""
        if folder:
            e.acceptProposedAction()
            self.dropped.emit(str(folder))
        else:
            e.ignore()


# ---------------------------------------------------------------- pictures in the background

class _Signals(QObject):
    ready = Signal(str, QImage)


class _CoverJob(QRunnable):
    """Cover picture for the gallery: the animal cropped out of the photo."""

    def __init__(self, key, path, box, size, signals):
        super().__init__()
        self.key, self.path, self.box, self.size, self.signals = key, path, box, size, signals

    def run(self):
        try:
            from . import rawfiles
            from .gui_widgets import subject_crop
            img = rawfiles.load_preview(self.path, max(self.size * 3, 900))
            if self.box:
                img = subject_crop(img, self.box, margin=1.2, min_side=200)
            img = img.convert("RGB")
            img.thumbnail((self.size * 2, self.size * 2))
            data = img.tobytes("raw", "RGB")
            q = QImage(data, img.width, img.height, 3 * img.width, QImage.Format_RGB888).copy()
            self.signals.ready.emit(self.key, q)
        except Exception:
            self.signals.ready.emit(self.key, QImage())


# ---------------------------------------------------------------- species gallery

def gallery_rows(items, base_folder, tamil=lambda s: ""):
    """One row per species folder: (folder, common, scientific, tamil, photos, cover item). Birds first."""
    from .tripreport import _cover
    by: dict[str, list] = {}
    for it in items:
        d = it.decision
        if d.status != "sorted" or not d.folder or not (d.common or d.scientific):
            continue
        by.setdefault(base_folder(d.folder), []).append(it)
    order = {"bird": 0, "mammal": 1}
    rows = []
    for folder, members in by.items():
        d = members[0].decision
        rows.append((order.get(d.category, 2), (d.common or d.scientific).lower(), folder, d.common, d.scientific,
                     tamil(d.scientific) if d.scientific else "", len(members), _cover(members)))
    rows.sort(key=lambda r: (r[0], r[1]))
    return [r[2:] for r in rows]


class SpeciesGallery(QListWidget):
    """Every species of the shoot as a card: the best photo (cropped to the animal), English, Tamil and
    scientific names and the number of photos. Click a card to see its photos."""
    open_folder = Signal(str)
    COVER = 200

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("gallery")
        self.setViewMode(QListView.IconMode)
        self.setResizeMode(QListView.Adjust)
        self.setMovement(QListView.Static)
        self.setWordWrap(True)
        self.setSpacing(8)
        self.setUniformItemSizes(True)
        self.setIconSize(QSize(self.COVER, int(self.COVER * 0.72)))
        self.setGridSize(QSize(self.COVER + 24, int(self.COVER * 0.72) + 96))
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setTextElideMode(Qt.ElideNone)
        self._signals = _Signals()
        self._signals.ready.connect(self._ready)
        self._by_key: dict[str, QListWidgetItem] = {}
        self._icons: dict[str, QIcon] = {}
        self.itemClicked.connect(lambda it: self.open_folder.emit(it.data(Qt.UserRole) or ""))

    def card_size(self) -> QSize:
        return QSize(self.COVER + 16, int(self.COVER * 0.72) + 88)

    def fill(self, rows) -> None:
        self.clear()
        self._by_key = {}
        pool = QThreadPool.globalInstance()
        for folder, common, sci, tamil, n, cover in rows:
            text = "\n".join(x for x in (common or sci, tamil, sci if common else "", f"{n} photo(s)") if x)
            item = QListWidgetItem(text)
            item.setSizeHint(self.card_size())
            item.setData(Qt.UserRole, folder)
            item.setToolTip(folder)
            try:
                item.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
            except TypeError:                     # older PySide6 wants an int
                item.setTextAlignment(int(Qt.AlignHCenter | Qt.AlignTop))
            key = f"{folder}|{cover.raw.path}"
            if key in self._icons:
                item.setIcon(self._icons[key])
            else:
                pool.start(_CoverJob(key, cover.raw.path, cover.box, self.COVER, self._signals))
            self._by_key[key] = item
            self.addItem(item)

    def fill_cards(self, cards) -> None:
        """Folder cards: (path, text, cover item, tooltip). Click one to open it."""
        self.clear()
        self._by_key = {}
        pool = QThreadPool.globalInstance()
        for path, text, cover, tip in cards:
            item = QListWidgetItem(text)
            item.setSizeHint(self.card_size())      # picture + four lines of text, always (never only the picture)
            item.setData(Qt.UserRole, path)
            item.setToolTip(tip)
            try:
                item.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
            except TypeError:
                item.setTextAlignment(int(Qt.AlignHCenter | Qt.AlignTop))
            if cover is not None:
                key = f"{path}|{cover.raw.path}"
                if key in self._icons:
                    item.setIcon(self._icons[key])
                else:
                    pool.start(_CoverJob(key, cover.raw.path, cover.box, self.COVER, self._signals))
                self._by_key[key] = item
            self.addItem(item)

    def _ready(self, key, qimg):
        item = self._by_key.get(key)
        if item is None or qimg.isNull():
            return
        icon = QIcon(QPixmap.fromImage(qimg))
        self._icons[key] = icon
        item.setIcon(icon)


# ---------------------------------------------------------------- compare view

class _Pane(QWidget):
    def __init__(self, it, on_flag, parent=None):
        super().__init__(parent)
        self.it = it
        self.pic = QLabel("Loading…")
        self.pic.setAlignment(Qt.AlignCenter)
        self.pic.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.pic.setMinimumSize(200, 150)
        self.cap = QLabel("")
        self.cap.setObjectName("dim")
        self.cap.setWordWrap(True)
        keep = QPushButton("✓ Keeper"); keep.setObjectName("flagKeep")
        rej = QPushButton("✕ Reject"); rej.setObjectName("flagReject")
        keep.clicked.connect(lambda: on_flag(self.it, "keeper"))
        rej.clicked.connect(lambda: on_flag(self.it, "reject"))
        row = QHBoxLayout(); row.addWidget(self.cap, 1); row.addWidget(keep); row.addWidget(rej)
        v = QVBoxLayout(self); v.setContentsMargins(4, 4, 4, 4)
        v.addWidget(self.pic, 1); v.addLayout(row)
        self.pm = None
        self.caption()

    def caption(self):
        it, d = self.it, self.it.decision
        bits = [it.raw.path.name, d.common or (d.folder.split("/")[-1] if d.folder else "")]
        if it.sharpness is not None:
            bits.append(f"sharpness {it.sharpness:.0f}")
        if it.focus:
            bits.append(it.focus)
        if it.best:
            bits.append("★ best of burst")
        self.cap.setText("   ".join(b for b in bits if b))

    def show_pm(self, pm, zoom):
        self.pm = pm
        self.fit(zoom)

    def fit(self, zoom):
        if self.pm is None:
            return
        size = self.pic.size()
        if zoom and self.pm.width() <= size.width() and self.pm.height() <= size.height():
            self.pic.setPixmap(self.pm)
        else:
            self.pic.setPixmap(self.pm.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation))


class CompareDialog(QDialog):
    """2-up or 4-up: the selected photos side by side, all zoomed to the animal (Z) so focus and eyes are
    easy to compare. Mark the keepers and rejects right here."""

    def __init__(self, items, on_flag, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Compare {len(items)} photos")
        self.items = list(items)[:4]
        self.on_flag = on_flag
        self.zoom = True
        scr = self.screen().availableGeometry() if self.screen() is not None else None
        if scr is not None and scr.width() > 0:
            self.resize(int(scr.width() * 0.9), int(scr.height() * 0.88))
        else:
            self.resize(1400, 900)
        from .gui_widgets import _ImageSignals
        self._signals = _ImageSignals()
        self._signals.ready.connect(self._ready)
        grid = QGridLayout(); grid.setSpacing(6)
        self.panes = []
        cols = 2
        for i, it in enumerate(self.items):
            p = _Pane(it, self._flag)
            self.panes.append(p)
            grid.addWidget(p, i // cols, i % cols)
        self.btn_zoom = QPushButton("Zoom to subject  (Z)")
        self.btn_zoom.setCheckable(True); self.btn_zoom.setChecked(True)
        self.btn_zoom.toggled.connect(self._set_zoom)
        hint = QLabel("Z switches between the animal at 100 % and the whole frame.")
        hint.setObjectName("dim")
        close = QPushButton("Close"); close.clicked.connect(self.accept)
        bar = QHBoxLayout(); bar.addWidget(self.btn_zoom); bar.addWidget(hint, 1); bar.addWidget(close)
        v = QVBoxLayout(self); v.addLayout(grid, 1); v.addLayout(bar)
        self._load()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Z:
            self.btn_zoom.toggle()
            return
        super().keyPressEvent(e)

    def _set_zoom(self, on):
        self.zoom = bool(on)
        self._load()

    def _load(self):
        from .gui_widgets import _ImageJob
        pool = QThreadPool.globalInstance()
        for p in self.panes:
            p.pic.setText("Loading…")
            pool.start(_ImageJob(p.it.raw.path, p.it.box, self._signals, zoom=self.zoom and bool(p.it.box)))

    def _ready(self, path, qimg):
        for p in self.panes:
            if str(p.it.raw.path) == path:
                if qimg.isNull():
                    p.pic.setText("Could not show this RAW file")
                else:
                    p.show_pm(QPixmap.fromImage(qimg), self.zoom)

    def _flag(self, it, focus):
        self.on_flag([it], focus)
        for p in self.panes:
            p.caption()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        for p in self.panes:
            p.fit(self.zoom)


# ---------------------------------------------------------------- first start: one simple page

class FirstRunDialog(QDialog):
    """The start page: photo folder, where you shot, which AI and the cloud AI key - everything on one page."""

    def __init__(self, s: dict, engines, parent=None, cloud: bool = True):
        super().__init__(parent)
        self.s = s
        self.cloud = cloud
        self.setWindowTitle("Welcome to Vaanam")
        self.setMinimumWidth(560)
        title = QLabel("Welcome to Vaanam  \u00b7  \u0bb5\u0bbe\u0ba9\u0bae\u0bcd")
        title.setObjectName("species")
        intro = QLabel("Four things and you are ready. Photos are copied into species folders (the originals "
                       "stay where they are) only when you Finalise.\n\nFree software under the GNU GPL v3 "
                       "(see LICENSE). Identifications are made by AI and can be wrong - please check them.")
        intro.setWordWrap(True); intro.setObjectName("dim")
        self.folder = QLineEdit(s.get("last_input", ""))
        self.folder.setPlaceholderText("Folder with your RAW photos")
        browse = QPushButton("Browse…"); browse.clicked.connect(self._browse)
        frow = QHBoxLayout(); frow.addWidget(self.folder, 1); frow.addWidget(browse)
        self.place = PlaceBox(dict(s))
        self.engine = QComboBox()
        for key, label in engines:
            self.engine.addItem(label, key)
        i = self.engine.findData(s.get("engine", "offline"))
        self.engine.setCurrentIndex(max(i, 0))
        self.gemini = QLineEdit(s.get("gemini_api_key", "")); self.gemini.setEchoMode(QLineEdit.Password)
        self.gemini.setPlaceholderText("free from aistudio.google.com (API key)")
        self.claude = QLineEdit(s.get("claude_api_key", "")); self.claude.setEchoMode(QLineEdit.Password)
        self.claude.setPlaceholderText("optional - from console.anthropic.com")
        self.ebird = QLineEdit(s.get("ebird_api_key", ""))
        self.ebird.setPlaceholderText("optional - free from ebird.org/api/keygen (bird lists)")
        f = QFormLayout()
        f.setRowWrapPolicy(QFormLayout.WrapLongRows)
        f.addRow("1  Photos", frow)
        f.addRow("2  Where you shot", self.place)
        f.addRow("3  Identify with", self.engine)
        if cloud:
            f.addRow("4  Gemini key", self.gemini)
            f.addRow("    Claude key", self.claude)
        f.addRow("    eBird key", self.ebird)
        note = QLabel("With a cloud key, the photos the offline AI is unsure about get a second opinion from the "
                      "cloud (only those, as small crops). Without one, everything stays on this PC."
                      if cloud else "This is an offline installation: nothing leaves this PC.")
        note.setWordWrap(True); note.setObjectName("dim")
        self.tamil = QCheckBox("Show Tamil bird names in the app (folders stay English)")
        self.tamil.setChecked(bool(s.get("show_tamil_names", True)))
        bb = QDialogButtonBox()
        go = bb.addButton("Start", QDialogButtonBox.AcceptRole); go.setObjectName("primary")
        bb.addButton("Later", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        v = QVBoxLayout(self); v.setContentsMargins(22, 18, 22, 16); v.setSpacing(10)
        v.addWidget(title); v.addWidget(intro); v.addLayout(f); v.addWidget(note); v.addWidget(self.tamil)
        v.addWidget(bb)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Folder with your RAW photos", self.folder.text() or str(Path.home()))
        if d:
            self.folder.setText(d)

    def values(self) -> dict:
        p = self.place.s
        if self.place.text() != (p.get("place") or ""):
            self.place._typed()
        out = {"last_input": self.folder.text().strip(), "place": p.get("place", ""),
               "place_point": p.get("place_point", []), "place_id": p.get("place_id", 0),
               "recent_places": p.get("recent_places", []), "region_hint": p.get("place", ""),
               "engine": self.engine.currentData() or "offline", "show_tamil_names": self.tamil.isChecked(),
               "ebird_api_key": self.ebird.text().strip(), "welcome_done": True, "first_run_done": True}
        if self.cloud:
            out["gemini_api_key"] = self.gemini.text().strip()
            out["claude_api_key"] = self.claude.text().strip()
            if out["engine"] == "offline" and (out["gemini_api_key"] or out["claude_api_key"]):
                out["engine"] = "hybrid" if self.engine.findData("hybrid") >= 0 else out["engine"]
        return out


# ---------------------------------------------------------------- corrections log

class LearningDialog(QDialog):
    """What you corrected, and the mix-ups Vaanam now handles by itself."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QHeaderView, QTableWidget, QTableWidgetItem
        from .learning import DISTRUST_AFTER, SWAP_AFTER, Learner
        self.learner = Learner()
        self.setWindowTitle("Corrections log - what Vaanam learned")
        self.resize(900, 560)
        rules = self.learner.summary()
        entries = list(reversed(self.learner.entries()))
        head = QLabel(f"{len(entries)} correction(s) recorded when you finalised a shoot. A mix-up corrected "
                      f"{SWAP_AFTER}+ times is fixed automatically next time; a species corrected {DISTRUST_AFTER}+ "
                      "times goes to review unless the AI is very sure.")
        head.setWordWrap(True); head.setObjectName("dim")
        t1 = QTableWidget(len(rules), 3)
        t1.setHorizontalHeaderLabels(["The AI said", "You said", "Times"])
        for r, (a, b, n) in enumerate(rules):
            for c, val in enumerate((a, b, str(n))):
                t1.setItem(r, c, QTableWidgetItem(val))
        t2 = QTableWidget(len(entries), 5)
        t2.setHorizontalHeaderLabels(["When", "Photo", "The AI said", "You said", "AI confidence"])
        for r, e in enumerate(entries):
            vals = (e.get("time", "").replace("T", " "), e.get("file", ""),
                    e.get("ai_common") or e.get("ai_scientific") or e.get("ai_folder", ""),
                    e.get("you_common") or e.get("you_scientific") or e.get("you_folder", ""),
                    f"{float(e.get('ai_confidence') or 0):.0%}")
            for c, val in enumerate(vals):
                t2.setItem(r, c, QTableWidgetItem(val))
        for t in (t1, t2):
            t.setEditTriggers(QAbstractItemView.NoEditTriggers)
            t.verticalHeader().setVisible(False)
            t.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        b_open = QPushButton("Open the log folder"); b_open.clicked.connect(self._open)
        b_forget = QPushButton("Forget everything"); b_forget.clicked.connect(self._forget)
        b_close = QPushButton("Close"); b_close.clicked.connect(self.accept)
        row = QHBoxLayout(); row.addWidget(b_open); row.addWidget(b_forget); row.addStretch(1); row.addWidget(b_close)
        v = QVBoxLayout(self); v.setContentsMargins(16, 14, 16, 14); v.setSpacing(8)
        v.addWidget(head)
        v.addWidget(QLabel("Mix-ups learned")); v.addWidget(t1, 1)
        v.addWidget(QLabel("Every correction")); v.addWidget(t2, 2)
        v.addLayout(row)

    def _open(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        self.learner.dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.learner.dir)))

    def _forget(self):
        from PySide6.QtWidgets import QMessageBox
        if QMessageBox.question(self, "Forget", "Delete the corrections log? Vaanam starts learning again from "
                                                "scratch.") == QMessageBox.Yes:
            for f in ("corrections.jsonl", "confirmed.json"):
                try:
                    (self.learner.dir / f).unlink()
                except OSError:
                    pass
            self.accept()


# ---------------------------------------------------------------- look-alike reference photos

class _RefSignals(QObject):
    done = Signal(int)


class _RefJob(QRunnable):
    def __init__(self, names, signals):
        super().__init__()
        self.names, self.signals = names, signals

    def run(self):
        try:
            from . import refphotos
            n = refphotos.fetch(self.names)
        except Exception:
            n = 0
        try:
            self.signals.done.emit(n)
        except RuntimeError:
            pass                       # the window closed meanwhile


def reference_icon(scientific: str):
    """(QIcon, tooltip line) for a cached reference photo, else (None, "")."""
    from . import refphotos
    pic, attribution = refphotos.cached(scientific)
    if pic is None:
        return None, ""
    return QIcon(str(pic)), ("Reference photo from iNaturalist" + (f": {attribution}" if attribution else ""))


# ---------------------------------------------------------------- where: one place box with suggestions

class PlaceBox(QWidget):
    """Type where you shot (a sanctuary, park, town or state) - matching places appear as you type.
    Birds then get the eBird list of the area around it, other wildlife its country's list (a hint only)."""
    changed = Signal()

    def __init__(self, s: dict, parent=None):
        super().__init__(parent)
        from PySide6.QtCore import QStringListModel, QTimer
        from PySide6.QtWidgets import QCompleter
        self.s = s
        self._results: dict[str, dict] = {}
        self.line = QLineEdit(s.get("place", ""))
        self.line.setPlaceholderText("Type a place, e.g. Thattekad")
        self.line.setClearButtonEnabled(True)
        self.model = QStringListModel(list(s.get("recent_places") or []), self)
        self.comp = QCompleter(self.model, self)
        self.comp.setCaseSensitivity(Qt.CaseInsensitive)
        self.comp.setFilterMode(Qt.MatchContains)
        self.comp.setCompletionMode(QCompleter.PopupCompletion)
        self.comp.setMaxVisibleItems(8)
        self.line.setCompleter(self.comp)
        self.comp.activated.connect(self._picked)
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(350)
        self.timer.timeout.connect(self._lookup)
        self.line.textEdited.connect(lambda _t: self.timer.start())
        self.line.editingFinished.connect(self._typed)
        self.info = QLabel(""); self.info.setObjectName("dim"); self.info.setWordWrap(True)
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(4)
        v.addWidget(self.line); v.addWidget(self.info)
        self._show_info()

    def text(self) -> str:
        return self.line.text().strip()

    def _lookup(self):
        text = self.text()
        if len(text) < 3:
            return
        from .gui_widgets import run_bg
        from .location import autocomplete

        def done(results):
            if self.text() != text:
                return                       # you kept typing: a newer lookup is on its way
            for r in results or []:
                self._results[r["name"]] = r
            names = [r["name"] for r in results or []]
            self.model.setStringList(names or list(self.s.get("recent_places") or []))
            if names and self.line.hasFocus():
                self.comp.setCompletionPrefix(text)
                self.comp.complete()
        run_bg(self, lambda: autocomplete(text), done, lambda _m: None)

    def _picked(self, name):
        name = name if isinstance(name, str) else str(name.data())
        r = self._results.get(name)
        self.line.setText(name)
        self._store(name, r)

    def _typed(self):
        name = self.text()
        if name == (self.s.get("place") or ""):
            return
        self._store(name, self._results.get(name))

    def _store(self, name: str, r: dict | None):
        self.s["place"] = name
        self.s["region_hint"] = name
        if r and r.get("lat") is not None:
            self.s["place_point"], self.s["place_id"] = [r["lat"], r["lng"]], r["id"]
        else:
            self.s["place_point"], self.s["place_id"] = [], 0      # looked up when you Identify
        if name:
            recent = [name] + [p for p in (self.s.get("recent_places") or []) if p != name]
            self.s["recent_places"] = recent[:10]
        self._show_info()
        self.changed.emit()

    def _show_info(self):
        place = self.s.get("place") or ""
        if not place:
            self.info.setText("No place: any species in the world can be suggested.")
        else:
            birds = "the eBird list of the area around it" if self.s.get("ebird_api_key") else \
                "birds recorded around it (iNaturalist)"
            self.info.setText(f"Birds: {birds}. Other wildlife: its country's list. Only a hint - nothing "
                              "is ruled out. The GPS in the photos is not used.")


# ---------------------------------------------------------------- review: photos of each guess

class ClickPhoto(QLabel):
    """A reference photo; click it to see it large."""
    clicked = Signal()

    def mousePressEvent(self, e):          # (no super(): the test stand-in Qt has no base method)
        if e.button() == Qt.LeftButton:
            self.clicked.emit()


class PhotoViewer(QDialog):
    """One reference photo, large, with its photographer. Left / Right go through that species' photos."""

    def __init__(self, photos, index=0, title="", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title or "Photo")
        self.photos, self.i = list(photos), index
        self.resize(900, 700)
        v = QVBoxLayout(self); v.setContentsMargins(10, 10, 10, 10); v.setSpacing(8)
        self.pic = QLabel(""); self.pic.setAlignment(Qt.AlignCenter)
        self.pic.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.credit = QLabel(""); self.credit.setObjectName("dim"); self.credit.setWordWrap(True)
        prev = QPushButton("◀"); prev.clicked.connect(lambda: self.step(-1))
        nxt = QPushButton("▶"); nxt.clicked.connect(lambda: self.step(1))
        close = QPushButton("Close"); close.clicked.connect(self.accept)
        bar = QHBoxLayout(); bar.addWidget(prev); bar.addWidget(nxt); bar.addWidget(self.credit, 1); bar.addWidget(close)
        v.addWidget(self.pic, 1); v.addLayout(bar)
        self.step(0)

    def step(self, d):
        if not self.photos:
            return
        self.i = (self.i + d) % len(self.photos)
        path, credit = self.photos[self.i]
        self._pm = QPixmap(str(path))
        self.credit.setText(f"{self.i + 1} of {len(self.photos)}   ·   " + (f"Photo: {credit}" if credit else "iNaturalist"))
        self._fit()

    def _fit(self):
        pm = getattr(self, "_pm", None)
        if pm is not None and not pm.isNull():
            self.pic.setPixmap(pm.scaled(self.pic.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Left, Qt.Key_Right):
            self.step(-1 if e.key() == Qt.Key_Left else 1)
        else:
            super().keyPressEvent(e)


class GuessPhotos(QWidget):
    """Beside the photo being reviewed: for each of the AI's three guesses, three photos of that species
    (iNaturalist, downloaded once), its names and a button to choose it; "More photos" adds three more, a click
    shows a photo large. A fourth row shows the species you typed. Photos only - no web browser of any kind."""
    accept = Signal(int)          # 0..2: a guess; 3: the typed species
    more = Signal(str)            # scientific name: download more photos of it
    TYPED = 3

    def __init__(self, parent=None, pickable=True):
        super().__init__(parent)
        from PySide6.QtWidgets import QScrollArea
        self.setObjectName("guessPhotos")
        self.rows, self.guesses, self.typed = [], [], None
        self.states: dict[str, str] = {}          # scientific -> "ok" / "none" / "offline"
        self.expanded: set[str] = set()           # species showing 6 photos
        self.enabled = True
        inner = QWidget(); inner.setObjectName("leftPanel")
        v = QVBoxLayout(inner); v.setContentsMargins(12, 10, 12, 12); v.setSpacing(10)
        self.head = QLabel("Compare with photos of each guess"); self.head.setObjectName("species")
        self.note = QLabel(""); self.note.setObjectName("dim"); self.note.setWordWrap(True)
        v.addWidget(self.head); v.addWidget(self.note)
        for i in range(4):
            box = QWidget(); box.setObjectName("guessRow")
            bv = QVBoxLayout(box); bv.setContentsMargins(0, 6, 0, 6); bv.setSpacing(6)
            title = QLabel(""); title.setWordWrap(True); title.setTextFormat(Qt.RichText)
            state = QLabel(""); state.setObjectName("dim"); state.setWordWrap(True)
            bv.addWidget(title); bv.addWidget(state)
            pics, lines = [], []
            for _line in range(2):
                lw = QWidget(); ph = QHBoxLayout(lw); ph.setContentsMargins(0, 0, 0, 0); ph.setSpacing(6)
                for _ in range(3):
                    lab = ClickPhoto(""); lab.setAlignment(Qt.AlignCenter); lab.setObjectName("refPhoto")
                    lab.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                    lab.setFixedHeight(150); lab.setCursor(Qt.PointingHandCursor)
                    k = len(pics)
                    lab.clicked.connect(lambda i=i, k=k: self._enlarge(i, k))
                    pics.append(lab); ph.addWidget(lab, 1)
                lines.append(lw)
                bv.addWidget(lw)
            pick = QPushButton(f"This one  ({i + 1})" if i < 3 else "File as this species")
            pick.setObjectName("primary"); pick.setVisible(pickable)
            pick.clicked.connect(lambda _c=False, i=i: self.accept.emit(i))
            more = QPushButton("More photos")
            more.setToolTip("Show three more photos of this species")
            more.clicked.connect(lambda _c=False, i=i: self._more(i))
            br = QHBoxLayout(); br.addWidget(pick); br.addWidget(more); br.addStretch(1)
            bv.addLayout(br)
            v.addWidget(box); box.setVisible(False)
            self.rows.append({"box": box, "title": title, "state": state, "pics": pics, "lines": lines,
                              "more": more, "pix": [None] * 6, "photos": [], "sci": "", "name": ""})
        v.addStretch(1)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(inner)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.addWidget(scroll)
        self._tamil = lambda s: ""
        self.typed_label = "You typed:  "

    # -- what to show
    def show_guesses(self, guesses, tamil=lambda s: ""):
        self.guesses, self._tamil = list(guesses)[:3], tamil
        self.typed = None                       # a new photo: the typed row goes
        self.states = {k: v for k, v in self.states.items() if v != "offline"}   # offline: try again now
        self.refresh()

    def set_typed(self, common, sci):
        """The species you typed, in the fourth row: its English name (or what you typed) and its scientific
        name ("" = not found, None = still looking it up)."""
        self.typed = (common, sci)
        self.refresh()

    def set_state(self, sci, state):
        self.states[sci] = state
        if any(r["sci"] == sci for r in self.rows):
            self.refresh()

    def wanted(self, sci) -> int:
        return 6 if sci in self.expanded else 3

    def species(self) -> list[str]:
        """Scientific names on screen, in order (what to download first)."""
        out = [g[1] for g in self.guesses if len(g) > 1 and g[1]]
        if self.typed and self.typed[1]:
            out.append(self.typed[1])
        return out

    def refresh(self):
        import html
        from . import refphotos
        entries = [(g[0], g[1], g[2], i) for i, g in enumerate(self.guesses)]
        entries += [None] * (3 - len(entries))
        entries.append((self.typed[0], self.typed[1], None, 3) if self.typed else None)
        for i, row in enumerate(self.rows):
            e = entries[i]
            if e is None:
                row["box"].setVisible(False); row["sci"] = ""
                continue
            common, sci, score, _ = e
            row["sci"], row["name"] = sci, common or sci
            ta = self._tamil(sci) if sci else ""
            label = f"{i + 1}.  " if i < 3 else self.typed_label
            row["title"].setText(f"<b>{label}{html.escape(common or sci or '')}</b>"
                                 + (f"&nbsp;&nbsp;{score:.0%}" if score is not None else "")
                                 + (f"<br><span style='font-size:115%'>{html.escape(ta)}</span>" if ta else "")
                                 + (f"<br><i>{html.escape(sci)}</i>" if sci and common else ""))
            n = self.wanted(sci)
            photos = refphotos.cached_set(sci, n=n) if sci else []
            row["photos"] = photos
            for j, lab in enumerate(row["pics"]):
                if j < len(photos):
                    pm = QPixmap(str(photos[j][0]))
                    row["pix"][j] = pm if not pm.isNull() else None
                    lab.setToolTip((("Photo: " + photos[j][1]) if photos[j][1] else "iNaturalist")
                                   + "  -  click to see it large")
                    lab.setText("" if row["pix"][j] else "–")
                else:
                    row["pix"][j] = None
                    lab.setPixmap(QPixmap()); lab.setText(""); lab.setToolTip("")
            row["lines"][1].setVisible(n > 3)
            st = self.states.get(sci, "")
            if i == 3 and sci is None:
                msg = "Looking the name up…"
            elif i == 3 and not sci:
                msg = "No species of that name found on iNaturalist - check the spelling."
            elif not self.enabled:
                msg = "Reference photos are switched off (Options menu)."
            elif st == "offline" and len(photos) < n:
                msg = "Could not download photos (offline?) - they are tried again with the next photo."
            elif st == "none" and not photos:
                msg = "iNaturalist has no photos of this species."
            elif len(photos) < min(n, 3) and st != "none" and not (st == "ok" and photos):
                msg = "Loading photos…"
            else:
                msg = ""
            row["state"].setText(msg); row["state"].setVisible(bool(msg))
            avail_more = n < 6 and st != "none" and bool(photos)
            row["more"].setVisible(avail_more and self.enabled)
            row["box"].setVisible(True)
        self.note.setText("Photos from iNaturalist, downloaded once per species. Click a photo to see it large; "
                          "hover for the photographer.")
        self._fit()

    def _more(self, i):
        sci = self.rows[i]["sci"]
        if sci:
            self.expanded.add(sci)
            self.states.pop(sci, None)
            self.refresh()
            self.more.emit(sci)

    def _enlarge(self, i, k):
        row = self.rows[i]
        if k < len(row["photos"]):
            PhotoViewer(row["photos"], k, row["name"], self).exec()

    def _fit(self):
        for row in self.rows:
            for j, lab in enumerate(row["pics"]):
                pm = row["pix"][j]
                if pm is not None:
                    w = lab.width() if isinstance(lab.width(), int) and lab.width() > 20 else 200
                    lab.setPixmap(pm.scaled(QSize(w, 150), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()


class SpeciesPhotosDialog(QDialog):
    """Photos of one species (a typed name or the folder's species) - instead of opening a web browser."""

    def __init__(self, query, parent=None, tamil=lambda s: ""):
        super().__init__(parent)
        self.setWindowTitle(f"Photos: {query}")
        self.resize(760, 560)
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 8)
        self.photos = GuessPhotos(self, pickable=False)
        self.photos.head.setText(f"Photos of {query}")
        self.photos._tamil = tamil
        self.photos.typed_label = ""
        self.photos.more.connect(lambda sci: self._fetch([sci]))
        close = QPushButton("Close"); close.clicked.connect(self.accept)
        v.addWidget(self.photos, 1); v.addWidget(close, 0, Qt.AlignRight)
        self.photos.set_typed(query, None)
        from .gui_widgets import run_bg
        from . import refphotos
        run_bg(self, lambda: refphotos.resolve(query), self._found)

    def _found(self, hit):
        if not hit:
            self.photos.set_typed(self.photos.typed[0] if self.photos.typed else "", "")
            return
        sci, common = hit
        self.photos.set_typed(common, sci)
        self._fetch([sci])

    def _fetch(self, names):
        self._sig = fetch_sets_bg(names, lambda _n: self.photos.refresh(),
                                  n=self.photos.wanted(names[0]), on_each=self.photos.set_state)


class _SetSignals(QObject):
    done = Signal(object)        # object: it is relayed to Relay.fire(object)
    each = Signal(object)        # (scientific, state)


def fetch_sets_bg(names, on_done, n=3, on_each=None):
    """Download the review photos of these species in a background thread (never blocks the window).
    on_each(scientific, state) after each species and on_done(count) at the end - both in the window's thread."""
    import threading
    from .gui_widgets import Relay
    sig = _SetSignals()
    relay = Relay(on_done)              # on_done must run in the window's thread, not in the download thread
    sig.done.connect(relay.fire)
    each = Relay(lambda pair: on_each(*pair)) if on_each else None
    if each is not None:
        sig.each.connect(each.fire)
    sig._relay, sig._each = relay, each

    def emit_each(sci, state):
        try:
            sig.each.emit((sci, state))
        except RuntimeError:
            pass

    def work():
        try:
            from . import refphotos
            got = refphotos.fetch_sets(names, n=n, on_each=emit_each if each is not None else None)
        except Exception:
            got = 0
        try:
            sig.done.emit(got)
        except RuntimeError:
            pass                       # the window closed meanwhile
    threading.Thread(target=work, daemon=True, name="vaanam-refphotos").start()
    return sig
