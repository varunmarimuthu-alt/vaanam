# Vaanam (c) 2026 Varun Marimuthu - free for personal, non-commercial use (PolyForm Noncommercial 1.0.0, see LICENSE).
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

    def fill(self, rows) -> None:
        self.clear()
        self._by_key = {}
        pool = QThreadPool.globalInstance()
        for folder, common, sci, tamil, n, cover in rows:
            text = "\n".join(x for x in (common or sci, tamil, sci if common else "", f"{n} photo(s)") if x)
            item = QListWidgetItem(text)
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
                       "stay where they are) only when you Finalise.\n\nFree for personal, non-commercial use "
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


# ---------------------------------------------------------------- review: three photos of each guess

class GuessPhotos(QWidget):
    """Beside the photo being reviewed: for each of the AI's three guesses, three representative photos
    of that species (iNaturalist), its names and a button to choose it. Native - no web browser inside
    Vaanam (the built-in Chromium of 0.19 crashed on some PCs)."""
    accept = Signal(int)
    look_up = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QScrollArea
        self.setObjectName("guessPhotos")
        self.rows = []
        inner = QWidget(); inner.setObjectName("leftPanel")
        v = QVBoxLayout(inner); v.setContentsMargins(12, 10, 12, 12); v.setSpacing(10)
        head = QLabel("Compare with photos of each guess"); head.setObjectName("species")
        self.note = QLabel(""); self.note.setObjectName("dim"); self.note.setWordWrap(True)
        v.addWidget(head); v.addWidget(self.note)
        for i in range(3):
            box = QWidget(); box.setObjectName("guessRow")
            bv = QVBoxLayout(box); bv.setContentsMargins(0, 6, 0, 6); bv.setSpacing(6)
            title = QLabel(""); title.setWordWrap(True); title.setTextFormat(Qt.RichText)
            pics = []
            ph = QHBoxLayout(); ph.setSpacing(6)
            for _ in range(3):
                lab = QLabel(""); lab.setAlignment(Qt.AlignCenter); lab.setObjectName("refPhoto")
                lab.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                lab.setFixedHeight(150)
                pics.append(lab); ph.addWidget(lab, 1)
            pick = QPushButton(f"This one  ({i + 1})"); pick.setObjectName("primary")
            pick.clicked.connect(lambda _c=False, i=i: self.accept.emit(i))
            web = QPushButton("More on the web")
            web.setToolTip("Open photos of this species in your web browser")
            web.clicked.connect(lambda _c=False, i=i: self.look_up.emit(i))
            br = QHBoxLayout(); br.addWidget(pick); br.addWidget(web); br.addStretch(1)
            bv.addWidget(title); bv.addLayout(ph); bv.addLayout(br)
            v.addWidget(box)
            self.rows.append({"box": box, "title": title, "pics": pics, "pix": [None] * 3})
        v.addStretch(1)
        scroll = QScrollArea(); scroll.setWidgetResizable(True); scroll.setWidget(inner)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.addWidget(scroll)
        self.guesses = []

    def show_guesses(self, guesses, tamil=lambda s: ""):
        import html
        from . import refphotos
        self.guesses = list(guesses)[:3]
        missing = 0
        for i, row in enumerate(self.rows):
            if i >= len(self.guesses):
                row["box"].setVisible(False)
                continue
            common, sci, score, _cat = self.guesses[i][:4]
            ta = tamil(sci) if sci else ""
            row["title"].setText(f"<b>{i + 1}.  {html.escape(common or sci)}</b>&nbsp;&nbsp;{score:.0%}"
                                 + (f"<br><span style='font-size:115%'>{html.escape(ta)}</span>" if ta else "")
                                 + (f"<br><i>{html.escape(sci)}</i>" if sci and common else ""))
            photos = refphotos.cached_set(sci) if sci else []
            for j, lab in enumerate(row["pics"]):
                if j < len(photos):
                    pm = QPixmap(str(photos[j][0]))
                    row["pix"][j] = pm if not pm.isNull() else None
                    lab.setToolTip(("Photo: " + photos[j][1]) if photos[j][1] else "iNaturalist")
                    lab.setText("" if row["pix"][j] else "–")
                else:
                    row["pix"][j] = None
                    lab.setPixmap(QPixmap())
                    lab.setText("loading…" if j == 0 else "")
            if not photos:
                missing += 1
            row["box"].setVisible(True)
        self.note.setText("Photos are downloaded once per species (iNaturalist; photographers credited on hover)."
                          if missing else "Hover a photo for its photographer.")
        self._fit()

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


class _SetSignals(QObject):
    done = Signal(object)        # object: it is relayed to Relay.fire(object)


def fetch_sets_bg(names, on_done):
    """Download the review photos of these species in a background thread (never blocks the window)."""
    import threading
    from .gui_widgets import Relay
    sig = _SetSignals()
    relay = Relay(on_done)              # on_done must run in the window's thread, not in the download thread
    sig.done.connect(relay.fire)
    sig._relay = relay

    def work():
        try:
            from . import refphotos
            n = refphotos.fetch_sets(names)
        except Exception:
            n = 0
        try:
            sig.done.emit(n)
        except RuntimeError:
            pass                       # the window closed meanwhile
    threading.Thread(target=work, daemon=True, name="vaanam-refphotos").start()
    return sig
