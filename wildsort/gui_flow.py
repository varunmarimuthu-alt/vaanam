# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""A layout that wraps its buttons onto a second line when the panel is narrow, instead of making the
window wider than the screen (which is what clipped the edges in 0.18). Port of Qt's Flow Layout example."""
from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QLayout, QSizePolicy, QWidget

PAD = 12      # the same gaps everywhere: panel edge -> content
GAP = 8       # between controls


class FlowLayout(QLayout):
    def __init__(self, parent=None, margins=(PAD, 6, PAD, 6), spacing=GAP):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing
        self.setContentsMargins(*margins)

    def addItem(self, item):
        self._items.append(item)

    def addStretch(self, *_a):
        pass                                 # a flow has no stretch: lines are filled left to right

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do(self, rect, test_only):
        m = self.contentsMargins()
        eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, line_h = eff.x(), eff.y(), 0
        sp = self._spacing
        for item in self._items:
            w = item.widget()
            if w is not None and w.isHidden():
                continue
            hint = item.sizeHint()
            next_x = x + hint.width() + sp
            if next_x - sp > eff.right() + 1 and line_h > 0:
                x = eff.x()
                y = y + line_h + sp
                next_x = x + hint.width() + sp
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_h = max(line_h, hint.height())
        return y + line_h - rect.y() + m.bottom()


def flow_bar(object_name: str = "leftPanel") -> tuple[QWidget, FlowLayout]:
    w = QWidget()
    w.setObjectName(object_name)
    lay = FlowLayout(w)
    sp = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
    sp.setHeightForWidth(True)
    w.setSizePolicy(sp)
    return w, lay


class WrapCheck(QWidget):
    """A check box whose text wraps onto more lines in a narrow panel (a plain QCheckBox keeps its text on
    one line and makes the whole panel at least that wide). Same calls as a QCheckBox."""

    def __init__(self, text: str, parent=None):
        super().__init__(parent)
        self.box = QCheckBox()
        self.label = QLabel(text)
        self.label.setWordWrap(True)
        self.label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.label.setMinimumWidth(60)
        self.label.mousePressEvent = lambda _e: self.box.toggle()
        h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6)
        h.addWidget(self.box, 0, Qt.AlignTop); h.addWidget(self.label, 1)
        self.toggled = self.box.toggled
        sp = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)

    def isChecked(self):
        return self.box.isChecked()

    def setChecked(self, on):
        self.box.setChecked(on)

    def setToolTip(self, tip):          # on the box and its text (where the pointer is)
        self.box.setToolTip(tip); self.label.setToolTip(tip)

    def setText(self, text):
        self.label.setText(text)

    def text(self):
        return self.label.text()

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        return max(self.box.sizeHint().height(), self.label.heightForWidth(max(w - 26, 40)))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = e.size().width()
        if isinstance(w, int) and w > 0:          # tall enough for every wrapped line of the text
            self.setMinimumHeight(self.heightForWidth(w))
