# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Library-style thumbnail grid, loupe view and collapsible panel sections."""
from __future__ import annotations

from collections import OrderedDict

from PySide6.QtCore import QAbstractListModel, QModelIndex, QObject, QRect, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QLabel, QSizePolicy, QStyle, QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget,
)

from . import gui_theme as T

ItemRole = Qt.UserRole + 1
StackRole = Qt.UserRole + 2        # (frames in the burst, collapsed?) for the burst's cover photo, else None


# ---------------------------------------------------------------- collapsible section

class Section(QWidget):
    """Lightroom-style panel section: a header bar that folds its content away."""

    def __init__(self, title: str, content: QWidget, expanded: bool = True, parent=None):
        super().__init__(parent)
        self.title = title.upper()
        self.header = QToolButton()
        self.header.setObjectName("sectionHeader")
        self.header.setCheckable(True)
        self.header.setChecked(expanded)
        self.header.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.header.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)   # never widens the panel
        self.header.setMinimumHeight(30)
        self.body = content
        self.body.setObjectName("sectionBody")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.header)
        lay.addWidget(self.body)
        self.header.toggled.connect(self._toggle)
        self._toggle(expanded)

    def _toggle(self, on):
        self.header.setText(("▾  " if on else "▸  ") + self.title)
        self.body.setVisible(on)


# ---------------------------------------------------------------- thumbnails

class _Signals(QObject):
    ready = Signal(str, QImage)


class _ThumbJob(QRunnable):
    def __init__(self, path, size, signals):
        super().__init__()
        self.path, self.size, self.signals = path, size, signals

    def run(self):
        try:
            from . import rawfiles
            img = rawfiles.quick_thumb(self.path, self.size)
            img = img.convert("RGB")
            data = img.tobytes("raw", "RGB")
            q = QImage(data, img.width, img.height, 3 * img.width, QImage.Format_RGB888).copy()
        except Exception:
            q = QImage()
        self.signals.ready.emit(str(self.path), q)


class ThumbLoader(QObject):
    """Loads RAW thumbnails in the background; keeps the most recent ones in memory."""
    loaded = Signal(str)

    def __init__(self, size: int = 360, keep: int = 800, workers: int = 0, parent=None):
        super().__init__(parent)
        self.size, self.keep = size, keep
        self.cache: OrderedDict[str, QImage] = OrderedDict()
        self.failed: set[str] = set()
        self.pending: set[str] = set()
        self.pool = QThreadPool()
        self.set_workers(workers)
        self.signals = _Signals()
        self.signals.ready.connect(self._done)

    def set_workers(self, n: int = 0) -> None:
        """One decoding thread per spare CPU core (thumbnails come from the shared preview cache)."""
        if not n:
            from .accel import cpu_workers
            n = cpu_workers({})
        self.pool.setMaxThreadCount(max(2, int(n)))

    def get(self, path: str):
        if path in self.cache:
            self.cache.move_to_end(path)
            return self.cache[path]
        if path not in self.pending and path not in self.failed:
            self.pending.add(path)
            self.pool.start(_ThumbJob(path, self.size, self.signals))
        return None

    def clear_queue(self):
        self.pool.clear()
        self.pending.clear()

    def _done(self, path, img):
        self.pending.discard(path)
        if img.isNull():
            self.failed.add(path)
        else:
            self.cache[path] = img
            while len(self.cache) > self.keep:
                self.cache.popitem(last=False)
        self.loaded.emit(path)


# ---------------------------------------------------------------- model

FILTERS = [
    ("all", "All"), ("review", "Unsure"), ("bird", "Birds"), ("mammal", "Mammals"), ("best", "Best"),
    ("reject", "Rejected"),
]
FILTER_TIPS = {
    "all": "Every photo", "review": "Photos Vaanam was unsure about (and unreadable files)",
    "bird": "Photos filed as birds", "mammal": "Photos filed as mammals",
    "best": "Sharpest frame of each burst (focus check)", "reject": "Out-of-focus frames (focus check) and frames without a clear animal",
}


def matches(it, key: str, text: str, folder: str, tamil=None) -> bool:
    d = it.decision
    ok = {
        "all": True, "review": d.status in ("review", "unreadable"), "reject": it.focus == "reject" or d.status == "unclear",
        "best": it.best, "bird": d.status == "sorted" and d.category == "bird",
        "mammal": d.status == "sorted" and d.category == "mammal",
        # older names kept for saved filters
        "low": d.status != "pending" and d.confidence < 0.7,
        "burst": d.status != "pending" and not it.keyframe, "mine": d.engine == "you",
    }.get(key, True)
    if ok and folder:
        if folder.startswith("src="):          # the photo folder itself (before Identify): exactly this folder
            ok = getattr(it, "src_dir", "") == folder[4:]
        elif folder.startswith("src:"):        # this folder of the photo folder and its subfolders
            sd, f = getattr(it, "src_dir", ""), folder[4:]
            ok = not f or sd == f or sd.startswith(f + "/")
        else:
            ok = d.folder == folder or d.folder.startswith(folder + "/")
    if ok and text:
        t = text.lower()
        ok = t in it.raw.path.name.lower() or t in d.folder.lower() or t in (d.common or "").lower() \
            or t in (d.scientific or "").lower() or bool(tamil and d.scientific and text in (tamil(d.scientific) or ""))
    return ok


class PhotoModel(QAbstractListModel):
    def __init__(self, loader: ThumbLoader, parent=None):
        super().__init__(parent)
        self.loader = loader
        self.all: list = []
        self.rows: list = []
        self._row_of: dict[str, int] = {}
        self.filter_key, self.filter_text, self.filter_folder = "all", "", ""
        self.stacking = True            # a burst shows as one stacked thumbnail (click its badge to open it)
        self.tamil = None               # scientific name -> Tamil name (search finds Tamil names too)
        self.lifers: set[str] = set()   # species new for the life list (a NEW badge on their photos)
        self.expanded: set[int] = set()
        self._stack: dict[int, tuple] = {}   # id(cover item) -> (frames, collapsed)
        self._members: dict[int, list] = {}  # burst id -> filtered members
        loader.loaded.connect(self._thumb_loaded)

    def set_items(self, items):
        self.beginResetModel()
        self.all = list(items)
        self._refilter()
        self.endResetModel()

    def set_filter(self, key=None, text=None, folder=None):
        if key is not None:
            self.filter_key = key
        if text is not None:
            self.filter_text = text
        if folder is not None:
            self.filter_folder = folder
        self.beginResetModel()
        self._refilter()
        self.endResetModel()

    def _refilter(self):
        shown = [it for it in self.all if matches(it, self.filter_key, self.filter_text, self.filter_folder,
                                                  self.tamil)]
        self._members = {}
        for it in shown:
            if it.burst:
                self._members.setdefault(it.burst, []).append(it)
        self._stack = {}
        rows = []
        for it in shown:
            group = self._members.get(it.burst) if it.burst else None
            if not group or len(group) < 2:
                rows.append(it)
                continue
            cover = self.cover(group)
            if self.stacking and it.burst not in self.expanded:
                if it is cover:
                    rows.append(it)
                    self._stack[id(it)] = (len(group), True)
                continue
            rows.append(it)
            if it is group[0]:
                self._stack[id(it)] = (len(group), False)
        self.rows = rows
        self._row_of = {str(it.raw.path): r for r, it in enumerate(self.rows)}

    @staticmethod
    def cover(group):
        """The frame shown for a collapsed burst: the best-of-burst, else the most confident identified frame."""
        best = [m for m in group if m.best]
        if best:
            return best[0]
        return max(group, key=lambda m: (m.keyframe, m.decision.status == "sorted", m.decision.confidence))

    def set_stacking(self, on: bool):
        self.stacking = bool(on)
        self.set_filter()

    def toggle_stack(self, burst: int):
        if burst in self.expanded:
            self.expanded.discard(burst)
        else:
            self.expanded.add(burst)
        self.set_filter()

    def stacked_members(self, it):
        """A collapsed burst stands for all its frames (edits apply to the whole burst)."""
        info = self._stack.get(id(it))
        if info and info[1]:
            return list(self._members.get(it.burst, [it]))
        return [it]

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self.rows):
            return None
        it = self.rows[index.row()]
        if role == ItemRole:
            return it
        if role == StackRole:
            return self._stack.get(id(it))
        if role == Qt.DisplayRole:
            return it.raw.path.name
        if role == Qt.ToolTipRole:
            d = it.decision
            return f"{it.raw.path.name}\n{d.folder or 'not identified yet'}\n{d.reason}"
        return None

    def item(self, row: int):
        return self.rows[row] if 0 <= row < len(self.rows) else None

    # drag photos from the grid onto a folder on the right
    def flags(self, index):
        f = super().flags(index)
        if index.isValid():
            f |= Qt.ItemIsDragEnabled
        return f

    def mimeTypes(self):
        from .gui_extras import PHOTO_MIME
        return [PHOTO_MIME]

    def mimeData(self, indexes):
        from .gui_extras import photo_mime
        return photo_mime()

    def supportedDragActions(self):
        return Qt.CopyAction           # never Move: the grid must not drop rows after a drag

    def refresh_items(self, items):
        for it in items:
            r = self._row_of.get(str(it.raw.path))
            if r is None and it.burst and it.burst in self._members:   # a frame inside a collapsed stack
                cover = self.cover(self._members[it.burst])
                r = self._row_of.get(str(cover.raw.path))
            if r is not None:
                idx = self.index(r)
                self.dataChanged.emit(idx, idx)

    def _thumb_loaded(self, path):
        r = self._row_of.get(path)
        if r is not None:
            idx = self.index(r)
            self.dataChanged.emit(idx, idx)


# ---------------------------------------------------------------- delegate

STACK_BADGE_W = 52


class ThumbDelegate(QStyledItemDelegate):
    """Draws a grid cell: photo, status dot, species, confidence, focus badges."""

    def __init__(self, loader: ThumbLoader, parent=None):
        super().__init__(parent)
        self.loader = loader
        self.cell = 210
        self._pm: OrderedDict = OrderedDict()   # (path, w, h) -> scaled QPixmap

    def _pixmap(self, path, img, size):
        key = (path, size.width(), size.height(), img.cacheKey())
        pm = self._pm.get(key)
        if pm is None:
            pm = QPixmap.fromImage(img).scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self._pm[key] = pm
            while len(self._pm) > 600:
                self._pm.popitem(last=False)
        else:
            self._pm.move_to_end(key)
        return pm

    def sizeHint(self, option, index):
        return QSize(self.cell, int(self.cell * 0.86) + 44)

    def paint(self, p: QPainter, option, index):
        it = index.data(ItemRole)
        if it is None:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        r = option.rect.adjusted(3, 3, -3, -3)
        selected = bool(option.state & QStyle.State_Selected)
        hover = bool(option.state & QStyle.State_MouseOver)
        p.setPen(Qt.NoPen)
        stack = index.data(StackRole)
        if stack is not None and stack[1]:      # a collapsed burst: two cards peeking out behind it
            for off, shade in ((6, T.STACK_1), (3, T.STACK_2)):
                p.setBrush(QColor(shade))
                p.drawRoundedRect(r.adjusted(off, -off + 6, off, -off + 6), 4, 4)
            r = r.adjusted(0, 0, -6, 0)
        p.setBrush(QColor(T.CELL_SELECTED if selected else T.CELL_HOVER if hover else T.CELL))
        p.drawRoundedRect(r, 4, 4)
        if selected:
            p.setPen(QPen(QColor(T.ACCENT), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 4, 4)

        # photo
        img_area = QRect(r.left() + 8, r.top() + 8, r.width() - 16, r.height() - 52)
        img = self.loader.get(str(it.raw.path))
        if img is not None:
            pm = self._pixmap(str(it.raw.path), img, img_area.size())
            x = img_area.left() + (img_area.width() - pm.width()) // 2
            y = img_area.top() + (img_area.height() - pm.height()) // 2
            if it.focus == "reject":
                p.setOpacity(0.45)
            p.drawPixmap(x, y, pm)
            p.setOpacity(1.0)
        else:
            p.setPen(QColor("#5f7187"))
            p.drawText(img_area, Qt.AlignCenter, "…" if str(it.raw.path) not in self.loader.failed else "no preview")

        d = it.decision
        # badges (top corners)
        f = QFont(option.font); f.setPointSizeF(8); f.setBold(True); p.setFont(f)
        if it.focus == "reject":
            self._badge(p, r.right() - 30, r.top() + 12, "✕", T.RED)
        elif it.best:
            self._badge(p, r.right() - 30, r.top() + 12, "★", T.AMBER)
        lifers = getattr(index.model(), "lifers", None)
        if lifers and d.status == "sorted" and (d.scientific or d.common or "").lower() in lifers:
            self._badge(p, r.right() - 30 - 44, r.top() + 12, "NEW", "#2fa866", width=40)
        stack = index.data(StackRole)
        if stack is not None:
            n, collapsed = stack
            self._badge(p, r.left() + 12, r.top() + 12, (f"\u25b8 \u00d7{n}" if collapsed else f"\u25be {n}"),
                        T.ACCENT if collapsed else T.BADGE, width=STACK_BADGE_W)
        elif it.burst:
            self._badge(p, r.left() + 12, r.top() + 12, f"B{it.burst}", T.BADGE, wide=True)

        # caption
        f = QFont(option.font); f.setPointSizeF(9); p.setFont(f)
        cap = QRect(r.left() + 10, r.bottom() - 40, r.width() - 20, 18)
        col = QColor(T.STATUS_COLOR.get(d.status, "#5f7187"))
        p.setPen(Qt.NoPen); p.setBrush(col)
        p.drawEllipse(cap.left(), cap.top() + 5, 8, 8)
        label = d.common or (d.folder.split("/")[-1] if d.folder else "") or ("Not identified" if d.status == "pending" else d.status)
        if label in ("Rejects", "Sharp", "Culled") and "/" in d.folder:
            label = d.folder.split("/")[-2]
        p.setPen(QColor(T.TEXT_BRIGHT))
        conf = f"{d.confidence:.0%}" if d.status in ("sorted", "review") and d.confidence else ""
        fm = p.fontMetrics()
        name_w = cap.width() - 16 - (fm.horizontalAdvance(conf) + 8 if conf else 0)
        p.drawText(QRect(cap.left() + 14, cap.top(), name_w, cap.height()), Qt.AlignVCenter | Qt.AlignLeft,
                   fm.elidedText(label, Qt.ElideRight, name_w))
        if conf:
            p.setPen(QColor(T.TEXT_DIM))
            p.drawText(cap, Qt.AlignVCenter | Qt.AlignRight, conf)
        f.setPointSizeF(8); p.setFont(f)
        p.setPen(QColor(T.TEXT_DIM))
        sub = QRect(cap.left(), cap.bottom() + 1, cap.width(), 16)
        p.drawText(sub, Qt.AlignVCenter | Qt.AlignLeft, p.fontMetrics().elidedText(it.raw.path.name, Qt.ElideMiddle, sub.width()))
        p.restore()

    def editorEvent(self, event, model, option, index):
        """Clicking a burst's badge opens or closes the stack."""
        from PySide6.QtCore import QEvent
        stack = index.data(StackRole)
        if stack is not None and event.type() == QEvent.MouseButtonRelease:
            r = option.rect.adjusted(3, 3, -3, -3)
            badge = QRect(r.left() + 12, r.top() + 12, STACK_BADGE_W, 18)
            pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
            if badge.adjusted(-4, -4, 4, 4).contains(pos):
                it = index.data(ItemRole)
                src = index.model()
                if hasattr(src, "toggle_stack") and it is not None:
                    src.toggle_stack(it.burst)
                    return True
        return super().editorEvent(event, model, option, index)

    @staticmethod
    def _badge(p, x, y, text, color, wide=False, width=0):
        w = width or (30 if wide else 18)
        if wide:
            x -= 0
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRect(x, y, w, 18), 9, 9)
        p.setPen(QColor("white"))
        p.drawText(QRect(x, y, w, 18), Qt.AlignCenter, text)


# ---------------------------------------------------------------- loupe

class LoupeView(QWidget):
    """One photo, large, with the detected subject boxed (like Lightroom's Loupe view)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pic = QLabel()
        self.pic.setAlignment(Qt.AlignCenter)
        self.pic.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.caption = QLabel(self)
        self.caption.setObjectName("loupeCaption")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.addWidget(self.pic)
        self._pm = None
        self._current = ""
        self._item = None
        self.zoom = False          # Z: zoom to the detected animal
        from .gui_widgets import _ImageSignals
        self._signals = _ImageSignals()
        self._signals.ready.connect(self._ready)

    def set_zoom(self, on: bool):
        self.zoom = bool(on)
        if self._item is not None:
            self.show_item(self._item)

    def show_item(self, it):
        self._item = it
        if it is None:
            self._pm = None
            self.pic.setText("Select a photo")
            self.caption.hide()
            return
        from .gui_widgets import _ImageJob
        self._current = str(it.raw.path)
        self.pic.setText("Loading…")
        d = it.decision
        txt = f"{it.raw.path.name}    {d.label or d.folder or 'not identified yet'}"
        if d.confidence and d.status != "pending":
            txt += f"    {d.confidence:.0%}"
        if it.focus:
            txt += f"    focus: {it.focus}"
        if self.zoom:
            txt += "    zoomed to subject (Z)" if it.box else "    no subject box to zoom to"
        self.caption.setText(txt)
        self.caption.adjustSize()
        self.caption.show()
        self._place_caption()
        QThreadPool.globalInstance().start(_ImageJob(it.raw.path, it.box, self._signals,
                                                     zoom=self.zoom and bool(it.box)))

    def _ready(self, path, qimg):
        if path != self._current:
            return
        if qimg.isNull():
            self.pic.setText("Could not show this RAW file")
            self._pm = None
            return
        self._pm = QPixmap.fromImage(qimg)
        self._scale()

    def _scale(self):
        if self._pm is not None:
            size = self.pic.size()
            if self.zoom and self._pm.width() <= size.width() and self._pm.height() <= size.height():
                self.pic.setPixmap(self._pm)         # already at 100 %: never blow it up
            else:
                self.pic.setPixmap(self._pm.scaled(size, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _place_caption(self):
        self.caption.move(24, self.height() - self.caption.height() - 24)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._scale()
        self._place_caption()
