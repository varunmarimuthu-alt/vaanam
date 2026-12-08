# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Fast RAW viewer.

Opens any RAW file instantly by showing the camera's embedded preview (decoded at screen size), pre-loads the
next and previous photos in the background, and loads the full-resolution preview only when you zoom to 100%.

Keys:  Left / Right (or PgUp / PgDn, Space)  previous / next      Home / End  first / last
       Z or double-click  fit  <->  100%      drag  pan at 100%     mouse wheel  previous / next (fit) or zoom
       I  info panel      F or F11  full screen      Esc  leave full screen / close
"""
from __future__ import annotations

import sys
from collections import OrderedDict
from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QPointF, QRectF, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QListView, QMainWindow,
    QPushButton, QSplitter, QVBoxLayout, QWidget,
)

from . import rawfiles

SCREEN = 2560          # longest side of the fast preview (sharp on 1440p / most 4K screens when fitted)
CACHE = 7              # screen previews kept in memory (current +- 3)


def _qimage(pil) -> QImage:
    pil = pil.convert("RGB")
    data = pil.tobytes("raw", "RGB")
    return QImage(data, pil.width, pil.height, 3 * pil.width, QImage.Format_RGB888).copy()


class _Signals(QObject):
    image = Signal(str, str, QImage, int, int)     # path, kind (screen|full), image, full w, full h
    info = Signal(str, dict, list)                  # path, exif summary, luminance histogram (256 bins)
    failed = Signal(str, str, str)                  # path, kind, message


class _Job(QRunnable):
    def __init__(self, path: Path, kind: str, signals: _Signals):
        super().__init__()
        self.path, self.kind, self.signals = path, kind, signals

    def run(self):
        key = str(self.path)
        try:
            if self.kind == "info":
                info = rawfiles.read_exif_summary(self.path)
                small = rawfiles.quick_thumb(self.path, 512).convert("L")
                hist = np.bincount(np.asarray(small).ravel(), minlength=256).tolist()
                self.signals.info.emit(key, info, hist)
                return
            longest = SCREEN if self.kind == "screen" else 100000
            img, (fw, fh) = rawfiles.preview_for_view(self.path, longest)
            self.signals.image.emit(key, self.kind, _qimage(img), fw, fh)
        except Exception as e:
            self.signals.failed.emit(key, self.kind, f"{e.__class__.__name__}: {e}")


# ---------------------------------------------------------------- canvas

class Canvas(QWidget):
    """Draws the photo: fitted to the window, or at 100% with panning."""
    toggled = Signal(bool)          # True = 100%

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumSize(320, 240)
        self.screen_pm: QPixmap | None = None
        self.full_pm: QPixmap | None = None
        self.full_size = (0, 0)
        self.actual = False
        self.center = QPointF(0.5, 0.5)       # normalised point of the photo shown in the middle
        self._drag = None
        self._scaled = (None, None)           # (size, pixmap) cache for fit mode
        self.message = "Open a folder of RAW files (Ctrl+O)"

    def set_photo(self, pm: QPixmap | None, full_size=(0, 0), message: str = ""):
        self.screen_pm, self.full_pm, self.full_size = pm, None, full_size
        self._scaled = (None, None)
        self.message = message
        self.update()

    def set_full(self, pm: QPixmap):
        self.full_pm = pm
        self.update()

    def set_actual(self, on: bool, at: QPointF | None = None):
        self.actual = on and self.screen_pm is not None
        if self.actual and at is not None:
            r = self._fit_rect()
            if r.width() > 0:
                self.center = QPointF(min(max((at.x() - r.left()) / r.width(), 0), 1),
                                      min(max((at.y() - r.top()) / r.height(), 0), 1))
        elif not self.actual:
            self.center = QPointF(0.5, 0.5)
        self.setCursor(Qt.OpenHandCursor if self.actual else Qt.ArrowCursor)
        self.toggled.emit(self.actual)
        self.update()

    # ---- geometry
    def _natural(self):
        if self.full_size[0] and self.full_size[1]:
            return self.full_size
        pm = self.screen_pm
        return (pm.width(), pm.height()) if pm else (1, 1)

    def _fit_rect(self) -> QRectF:
        w, h = self._natural()
        if not w or not h:
            return QRectF()
        scale = min(self.width() / w, self.height() / h, 1.0 if self.full_size[0] else 10.0)
        dw, dh = w * scale, h * scale
        return QRectF((self.width() - dw) / 2, (self.height() - dh) / 2, dw, dh)

    def _actual_rect(self) -> QRectF:
        w, h = self._natural()
        x = self.width() / 2 - self.center.x() * w
        y = self.height() / 2 - self.center.y() * h
        # keep the photo on screen when it is smaller than the window
        if w <= self.width():
            x = (self.width() - w) / 2
        if h <= self.height():
            y = (self.height() - h) / 2
        return QRectF(x, y, w, h)

    # ---- painting
    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#111111"))
        if self.screen_pm is None:
            p.setPen(QColor("#777777"))
            p.drawText(self.rect(), Qt.AlignCenter, self.message)
            return
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if not self.actual:
            r = self._fit_rect()
            size = QSize(int(r.width()), int(r.height()))
            if self._scaled[0] != size:
                self._scaled = (size, self.screen_pm.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            p.drawPixmap(int(r.left()), int(r.top()), self._scaled[1])
        else:
            r = self._actual_rect()
            src = self.full_pm or self.screen_pm          # the screen preview stands in until full-res is ready
            p.drawPixmap(r, src, QRectF(0, 0, src.width(), src.height()))
            if self.full_pm is None:
                p.setPen(QColor("#bbbbbb"))
                p.drawText(self.rect().adjusted(12, 12, -12, -12), Qt.AlignTop | Qt.AlignRight, "loading 100%…")
            # little navigator in the corner
            nav_w = 160
            nw, nh = self._natural()
            nav = QRectF(self.width() - nav_w - 14, self.height() - nav_w * nh / nw - 14, nav_w, nav_w * nh / nw)
            p.setOpacity(0.85)
            p.drawPixmap(nav, self.screen_pm, QRectF(0, 0, self.screen_pm.width(), self.screen_pm.height()))
            p.setOpacity(1.0)
            vx, vy = (-r.left()) / r.width(), (-r.top()) / r.height()
            vw, vh = self.width() / r.width(), self.height() / r.height()
            p.setPen(QPen(QColor("#4aa8e8"), 2))
            p.drawRect(QRectF(nav.left() + max(vx, 0) * nav.width(), nav.top() + max(vy, 0) * nav.height(),
                              min(vw, 1) * nav.width(), min(vh, 1) * nav.height()))

    # ---- mouse
    def mouseDoubleClickEvent(self, e):
        self.set_actual(not self.actual, e.position())

    def mousePressEvent(self, e):
        if self.actual and e.button() == Qt.LeftButton:
            self._drag = (e.position(), QPointF(self.center))
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            start, c0 = self._drag
            w, h = self._natural()
            d = e.position() - start
            self.center = QPointF(min(max(c0.x() - d.x() / w, 0), 1), min(max(c0.y() - d.y() / h, 0), 1))
            self.update()

    def mouseReleaseEvent(self, _e):
        self._drag = None
        if self.actual:
            self.setCursor(Qt.OpenHandCursor)


class Histogram(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(90)
        self.hist = []

    def set_hist(self, hist):
        self.hist = hist or []
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#111a26"))
        if not self.hist:
            return
        peak = max(max(self.hist[1:-1] or [1]), 1)
        w, h = self.width(), self.height() - 4
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#94a6bb"))
        bw = w / 256
        for i, v in enumerate(self.hist):
            bh = min(v / peak, 1.0) * h
            p.drawRect(QRectF(i * bw, h - bh + 2, max(bw, 1), bh))
        # clipping warnings
        total = sum(self.hist) or 1
        if self.hist[0] / total > 0.01:
            p.setBrush(QColor("#4aa8e8")); p.drawRect(QRectF(0, 0, 8, 8))
        if self.hist[255] / total > 0.01:
            p.setBrush(QColor("#d9605a")); p.drawRect(QRectF(w - 8, 0, 8, 8))


# ---------------------------------------------------------------- window

class ViewerWindow(QMainWindow):
    def __init__(self, files: list[Path] | None = None, start: int = 0, decisions: dict | None = None, parent=None):
        super().__init__(parent)
        from . import __version__, gui_theme
        from .gui_grid import PhotoModel, ThumbDelegate, ThumbLoader
        self.setWindowTitle(f"Vaanam Viewer {__version__}")
        self.setWindowIcon(gui_theme.app_icon())
        self.resize(1500, 950)
        self.files: list[Path] = []
        self.index = -1
        self.decisions = decisions or {}          # path -> PlanItem (from the sorter, to show the species)
        self.cache: OrderedDict[str, tuple] = OrderedDict()   # path -> (QPixmap, (full w, h))
        self.pending: set[tuple] = set()
        self.info_cache: dict[str, tuple] = {}
        self.pool = QThreadPool(); self.pool.setMaxThreadCount(3)
        self.signals = _Signals()
        self.signals.image.connect(self._image_ready)
        self.signals.info.connect(self._info_ready)
        self.signals.failed.connect(self._failed)

        # top bar
        bar = QWidget(); bar.setObjectName("topBar"); bar.setFixedHeight(46)
        h = QHBoxLayout(bar); h.setContentsMargins(14, 4, 14, 4)
        b_open = QPushButton("Open folder…"); b_open.clicked.connect(self.open_dialog)
        self.title = QLabel(""); self.title.setObjectName("fileTitle")
        self.counter = QLabel(""); self.counter.setObjectName("dim")
        self.b_zoom = QPushButton("100%  (Z)"); self.b_zoom.setCheckable(True)
        self.b_zoom.toggled.connect(lambda on: self.canvas.set_actual(on))
        self.b_info = QPushButton("Info  (I)"); self.b_info.setCheckable(True); self.b_info.setChecked(True)
        self.b_info.toggled.connect(lambda on: self.side.setVisible(on))
        b_full = QPushButton("Full screen  (F)"); b_full.clicked.connect(self._toggle_full)
        for wdg in (b_open, self.title, self.counter):
            h.addWidget(wdg)
        h.addStretch(1)
        for wdg in (self.b_zoom, self.b_info, b_full):
            h.addWidget(wdg)

        self.canvas = Canvas()
        self.canvas.toggled.connect(self._zoom_toggled)

        # info panel
        self.side = QWidget(); self.side.setObjectName("rightPanel"); self.side.setMinimumWidth(260)
        sv = QVBoxLayout(self.side); sv.setContentsMargins(14, 12, 14, 12); sv.setSpacing(8)
        self.hist = Histogram()
        self.species = QLabel(""); self.species.setObjectName("species"); self.species.setWordWrap(True)
        self.sci = QLabel(""); self.sci.setObjectName("sci")
        self.form_w = QWidget(); self.form = QFormLayout(self.form_w); self.form.setContentsMargins(0, 0, 0, 0)
        sv.addWidget(self.hist); sv.addWidget(self.species); sv.addWidget(self.sci); sv.addWidget(self.form_w)
        sv.addStretch(1)

        split = QSplitter(Qt.Horizontal); split.setHandleWidth(1)
        split.addWidget(self.canvas); split.addWidget(self.side)
        split.setStretchFactor(0, 1); split.setSizes([1200, 300])

        # filmstrip
        self.loader = ThumbLoader(size=240)
        self.strip_model = PhotoModel(self.loader)
        self.strip_delegate = ThumbDelegate(self.loader); self.strip_delegate.cell = 118
        self.strip = QListView(); self.strip.setObjectName("grid")
        self.strip.setViewMode(QListView.IconMode); self.strip.setFlow(QListView.LeftToRight)
        self.strip.setWrapping(False); self.strip.setUniformItemSizes(True); self.strip.setFixedHeight(160)
        self.strip.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.strip.setSelectionMode(QAbstractItemView.SingleSelection)
        self.strip.setModel(self.strip_model); self.strip.setItemDelegate(self.strip_delegate)
        self.strip.clicked.connect(lambda idx: self.go(idx.row()))

        central = QWidget(); v = QVBoxLayout(central); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)
        v.addWidget(bar); v.addWidget(split, 1); v.addWidget(self.strip)
        self.setCentralWidget(central)
        self._bar, self._strip = bar, self.strip

        for key, fn in (("Right", lambda: self.step(1)), ("Left", lambda: self.step(-1)),
                        ("PgDown", lambda: self.step(1)), ("PgUp", lambda: self.step(-1)),
                        ("Space", lambda: self.step(1)), ("Home", lambda: self.go(0)),
                        ("End", lambda: self.go(len(self.files) - 1)), ("Z", lambda: self.b_zoom.toggle()),
                        ("I", lambda: self.b_info.toggle()), ("F", self._toggle_full), ("F11", self._toggle_full),
                        ("Escape", self._escape), ("Ctrl+O", self.open_dialog)):
            QShortcut(QKeySequence(key), self, activated=fn)
        if files:
            self.set_files(files, start)

    # ---------------------------------------------------------------- files
    def open_dialog(self):
        d = QFileDialog.getExistingDirectory(self, "Folder with RAW files", str(Path.home()))
        if d:
            self.open_path(Path(d))

    def open_path(self, path: Path):
        path = Path(path)
        if path.is_file():
            files = [f.path for f in rawfiles.scan(path.parent)]
            start = next((i for i, f in enumerate(files) if f.resolve() == path.resolve()), 0)
            if not files:
                files, start = [path], 0
        else:
            files, start = [f.path for f in rawfiles.scan(path)], 0
        self.set_files(files, start)

    def set_files(self, files: list[Path], start: int = 0):
        from .categories import Decision
        from .sorter import PlanItem
        self.files = [Path(f) for f in files]
        self.index = -1
        self.cache.clear(); self.pending.clear(); self.info_cache.clear()
        items = [self.decisions.get(str(f)) or PlanItem(rawfiles.RawFile(f), Decision("", "pending")) for f in self.files]
        self.strip_model.set_items(items)
        if not self.files:
            self.index = -1
            self.canvas.set_photo(None, message="No RAW files in this folder")
            self.title.setText(""); self.counter.setText("")
            return
        self.go(min(max(start, 0), len(self.files) - 1))

    # ---------------------------------------------------------------- navigation
    def step(self, d: int):
        if self.files:
            self.go(min(max(self.index + d, 0), len(self.files) - 1))

    def go(self, i: int):
        if not self.files or i == self.index and self.canvas.screen_pm is not None:
            return
        self.index = i
        f = self.files[i]
        key = str(f)
        self.title.setText(f.name)
        self.counter.setText(f"   {i + 1} / {len(self.files)}")
        self.b_zoom.setChecked(False)
        if key in self.cache:
            pm, size = self.cache[key]
            self.cache.move_to_end(key)
            self.canvas.set_photo(pm, size)
        else:
            self.canvas.set_photo(None, message="Loading…")
            self._request(f, "screen")
        self._show_info(f)
        idx = self.strip_model.index(i)
        self.strip.setCurrentIndex(idx); self.strip.scrollTo(idx)
        # pre-load neighbours so the next / previous photo appears instantly
        for d in (1, -1, 2, -2, 3):
            j = i + d
            if 0 <= j < len(self.files) and str(self.files[j]) not in self.cache:
                self._request(self.files[j], "screen")

    def _request(self, f: Path, kind: str):
        k = (str(f), kind)
        if k in self.pending:
            return
        self.pending.add(k)
        self.pool.start(_Job(f, kind, self.signals))

    def _image_ready(self, key, kind, qimg, fw, fh):
        self.pending.discard((key, kind))
        if kind == "screen":
            self.cache[key] = (QPixmap.fromImage(qimg), (fw, fh))
            while len(self.cache) > CACHE:
                self.cache.popitem(last=False)
            if self._current_key() == key and self.canvas.screen_pm is None:
                self.canvas.set_photo(*self.cache[key])
        elif kind == "full" and self._current_key() == key and self.canvas.actual:
            self.canvas.set_full(QPixmap.fromImage(qimg))

    def _failed(self, key, kind, msg):
        self.pending.discard((key, kind))
        if self._current_key() == key and kind == "screen":
            self.canvas.set_photo(None, message=f"Cannot show this file\n{msg}")

    def _current_key(self):
        return str(self.files[self.index]) if 0 <= self.index < len(self.files) else ""

    def _zoom_toggled(self, actual: bool):
        self.b_zoom.blockSignals(True); self.b_zoom.setChecked(actual); self.b_zoom.blockSignals(False)
        if actual and self.canvas.full_pm is None and self._current_key():
            self._request(Path(self._current_key()), "full")

    # ---------------------------------------------------------------- info
    def _show_info(self, f: Path):
        key = str(f)
        it = self.decisions.get(key)
        d = it.decision if it is not None else None
        self.species.setText((d.common or d.folder.split("/")[-1]) if d is not None and d.folder else "")
        self.sci.setText(d.scientific if d is not None else "")
        if key in self.info_cache:
            self._fill_info(*self.info_cache[key])
        else:
            self._fill_info({"": "reading…"}, [])
            self._request(f, "info")

    def _info_ready(self, key, info, hist):
        self.pending.discard((key, "info"))
        self.info_cache[key] = (info, hist)
        if key == self._current_key():
            self._fill_info(info, hist)

    def _fill_info(self, info: dict, hist: list):
        while self.form.rowCount():
            self.form.removeRow(0)
        for k, v in info.items():
            lab = QLabel(k); lab.setObjectName("dim")
            val = QLabel(str(v)); val.setWordWrap(True); val.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.form.addRow(lab, val)
        self.hist.set_hist(hist)

    # ---------------------------------------------------------------- window
    def _toggle_full(self):
        if self.isFullScreen():
            self.showNormal(); self._bar.show(); self._strip.show()
        else:
            self._bar.hide(); self._strip.hide(); self.showFullScreen()

    def _escape(self):
        if self.isFullScreen():
            self._toggle_full()
        elif self.canvas.actual:
            self.canvas.set_actual(False)
        else:
            self.close()

    def wheelEvent(self, e):
        if not self.canvas.actual:
            self.step(-1 if e.angleDelta().y() > 0 else 1)

    def closeEvent(self, e):
        self.pool.clear()
        self.loader.clear_queue()
        e.accept()


def run(path: str | None = None) -> int:
    """Stand-alone viewer:  python -m wildsort view [folder or file]"""
    from . import gui_theme
    from ._console import ensure_streams
    ensure_streams()
    from . import branding, settings
    branding.set_windows_app_id()
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Vaanam Viewer")
    s = settings.load()
    gui_theme.apply(app, branding.accent(s), theme="light" if s.get("theme") == "light" else "dark",
                    text_scale=float(s.get("text_scale", 1.0) or 1.0))
    app.setWindowIcon(gui_theme.app_icon(s))
    w = ViewerWindow()
    if path:
        w.open_path(Path(path))
    w.show()
    return app.exec()
