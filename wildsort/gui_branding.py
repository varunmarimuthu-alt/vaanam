# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Logo and app icon picker: built-in designs or your own picture, colours, shape, top-bar title."""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from . import branding

PICTURES = "Pictures (*.png *.jpg *.jpeg *.bmp *.gif *.webp *.ico *.tif *.tiff)"


class LogoDialog(QDialog):
    """Changes are previewed live; Save writes the icon files, updates the windows and the shortcuts."""

    def __init__(self, s: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Logo and app icon")
        self.c = branding.config(s)
        self._picture = None            # a newly chosen picture (copied in on Save)
        self.resize(760, 560)
        root = QHBoxLayout(self)

        left = QVBoxLayout()
        left.addWidget(QLabel("<b>Design</b>"))
        self.styles = QListWidget()
        self.styles.setViewMode(QListWidget.IconMode)
        self.styles.setIconSize(QSize(72, 72))
        self.styles.setGridSize(QSize(112, 112))
        self.styles.setResizeMode(QListWidget.Adjust)
        self.styles.setMovement(QListWidget.Static)
        self.styles.setMinimumWidth(380)
        for key, label in branding.STYLES.items():
            it = QListWidgetItem(label)
            it.setData(Qt.UserRole, key)
            self.styles.addItem(it)
        left.addWidget(self.styles, 1)

        form = QFormLayout()
        self.palette = QComboBox()
        for key, (label, _bg, _fg) in branding.PALETTES.items():
            self.palette.addItem(label, key)
        self.bg_btn = QPushButton(); self.fg_btn = QPushButton()
        self.bg_btn.clicked.connect(lambda: self._pick_colour("logo_bg"))
        self.fg_btn.clicked.connect(lambda: self._pick_colour("logo_fg"))
        cols = QHBoxLayout(); cols.addWidget(QLabel("Background")); cols.addWidget(self.bg_btn)
        cols.addWidget(QLabel("Mark")); cols.addWidget(self.fg_btn); cols.addStretch(1)
        self.shape = QComboBox()
        for key, label in branding.SHAPES.items():
            self.shape.addItem(label, key)
        self.text = QLineEdit(); self.text.setMaxLength(3); self.text.setPlaceholderText("V")
        self.pic_btn = QPushButton("Choose picture...")
        self.pic_btn.clicked.connect(self._pick_picture)
        self.fit = QComboBox()
        self.fit.addItem("Fit inside the background", "fit")
        self.fit.addItem("Fill the whole shape", "fill")
        self.title = QLineEdit(); self.title.setMaxLength(40); self.title.setPlaceholderText("Vaanam")
        self.accent = QCheckBox("Use the logo colour for buttons and highlights")
        form.addRow("Colours", self.palette)
        form.addRow("", self._wrap(cols))
        form.addRow("Shape", self.shape)
        form.addRow("Initials (1-3 letters)", self.text)
        form.addRow("Your own picture", self.pic_btn)
        form.addRow("Picture placement", self.fit)
        form.addRow("Name in the top bar", self.title)
        form.addRow("", self.accent)
        left.addLayout(form)
        root.addLayout(left, 3)

        right = QVBoxLayout()
        right.addWidget(QLabel("<b>Preview</b>"))
        self.big = QLabel(); self.big.setFixedSize(192, 192); self.big.setAlignment(Qt.AlignCenter)
        right.addWidget(self.big, 0, Qt.AlignHCenter)
        right.addWidget(QLabel("Taskbar and title bar sizes"))
        sm = QHBoxLayout()
        self.small = []
        for n in (16, 24, 32, 48):
            lab = QLabel(); lab.setFixedSize(52, 52); lab.setAlignment(Qt.AlignCenter)
            self.small.append((n, lab)); sm.addWidget(lab)
        right.addLayout(sm)
        self.bar = QLabel(); self.bar.setObjectName("dim")
        right.addWidget(self.bar)
        note = QLabel("Saved logos are used for the window, the taskbar, the Desktop and Start-menu "
                      "shortcuts and the entry in Windows Settings > Apps.")
        note.setWordWrap(True); note.setObjectName("dim")
        right.addWidget(note)
        right.addStretch(1)
        reset = QPushButton("Back to the original logo")
        reset.clicked.connect(self._reset)
        right.addWidget(reset)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept); bb.rejected.connect(self.reject)
        right.addWidget(bb)
        root.addLayout(right, 2)

        self._load()
        self.styles.currentItemChanged.connect(lambda *_: self._changed())
        self.palette.currentIndexChanged.connect(lambda *_: self._changed())
        self.shape.currentIndexChanged.connect(lambda *_: self._changed())
        self.fit.currentIndexChanged.connect(lambda *_: self._changed())
        self.text.textChanged.connect(lambda *_: self._changed())
        self.title.textChanged.connect(lambda *_: self._changed())
        self._thumbs()
        self._changed()

    @staticmethod
    def _wrap(layout):
        w = QWidget(); layout.setContentsMargins(0, 0, 0, 0); w.setLayout(layout)
        return w

    # ------------------------------------------------------------ state
    def _load(self):
        c = self.c
        for i in range(self.styles.count()):
            if self.styles.item(i).data(Qt.UserRole) == c["logo_style"]:
                self.styles.setCurrentRow(i)
        self.palette.setCurrentIndex(max(0, self.palette.findData(c["logo_palette"])))
        self.shape.setCurrentIndex(max(0, self.shape.findData(c["logo_shape"])))
        self.fit.setCurrentIndex(max(0, self.fit.findData(c["logo_custom_fit"])))
        self.text.setText(c["logo_text"])
        self.title.setText(c["brand_title"])
        self.accent.setChecked(bool(c["accent_from_logo"]))

    def values(self) -> dict:
        it = self.styles.currentItem()
        return {
            "logo_style": it.data(Qt.UserRole) if it else "vaanam",
            "logo_palette": self.palette.currentData() or "vaanam",
            "logo_bg": self.c["logo_bg"], "logo_fg": self.c["logo_fg"],
            "logo_shape": self.shape.currentData() or "rounded",
            "logo_text": (self.text.text() or "V").strip()[:3],
            "logo_custom_fit": self.fit.currentData() or "fit",
            "brand_title": self.title.text().strip() or "Vaanam",
            "accent_from_logo": self.accent.isChecked(),
        }

    def _source(self):
        return self._picture or (branding.CUSTOM_SRC if branding.CUSTOM_SRC.exists() else None)

    def _pix(self, v: dict, size: int):
        from PySide6.QtGui import QPixmap
        import io
        buf = io.BytesIO()
        branding.render(v, size, custom_source=self._source()).save(buf, format="PNG")
        pm = QPixmap(); pm.loadFromData(buf.getvalue(), "PNG")
        return pm

    def _thumbs(self):
        from PySide6.QtGui import QIcon
        v = self.values()
        for i in range(self.styles.count()):
            it = self.styles.item(i)
            it.setIcon(QIcon(self._pix({**v, "logo_style": it.data(Qt.UserRole)}, 144)))

    def _changed(self):
        v = self.values()
        custom = v["logo_palette"] == "custom"
        self.bg_btn.setEnabled(custom); self.fg_btn.setEnabled(custom)
        bg, fg = branding.colours(v)
        self.bg_btn.setText(bg); self.fg_btn.setText(fg)
        self.bg_btn.setStyleSheet(f"background: {bg}; color: {'#111' if _light(bg) else '#eee'};")
        self.fg_btn.setStyleSheet(f"background: {fg}; color: {'#111' if _light(fg) else '#eee'};")
        self.text.setEnabled(v["logo_style"] == "monogram")
        is_pic = v["logo_style"] == "custom"
        self.pic_btn.setEnabled(True); self.fit.setEnabled(is_pic)
        self.big.setPixmap(self._pix(v, 192))
        for n, lab in self.small:
            lab.setPixmap(self._pix(v, n))
        self.bar.setText(f"Top bar:  {v['brand_title']}")
        if getattr(self, "_last_look", None) != (v["logo_palette"], v["logo_shape"], v["logo_text"],
                                                 v["logo_custom_fit"], bg, fg, str(self._source())):
            self._last_look = (v["logo_palette"], v["logo_shape"], v["logo_text"], v["logo_custom_fit"], bg, fg,
                               str(self._source()))
            self._thumbs()

    # ------------------------------------------------------------ actions
    def _pick_colour(self, key):
        from PySide6.QtGui import QColor
        col = QColorDialog.getColor(QColor(self.c[key]), self, "Background colour" if key == "logo_bg" else "Mark colour")
        if col.isValid():
            self.c[key] = col.name()
            self._changed()

    def _pick_picture(self):
        f, _ = QFileDialog.getOpenFileName(self, "Your logo picture (square works best)", "", PICTURES)
        if not f:
            return
        try:
            from PIL import Image
            with Image.open(f) as im:
                im.verify()
        except Exception:
            QMessageBox.warning(self, "Logo", "That file could not be opened as a picture.")
            return
        self._picture = f
        for i in range(self.styles.count()):
            if self.styles.item(i).data(Qt.UserRole) == "custom":
                self.styles.setCurrentRow(i)
        self._last_look = None
        self._changed()

    def _reset(self):
        self.c = dict(branding.DEFAULTS)
        self._picture = None
        self._load()
        self._last_look = None
        self._changed()

    def save(self) -> dict:
        """Write the files; returns the settings to store."""
        v = self.values()
        if self._picture:
            branding.set_custom_picture(self._picture)
        if v["logo_style"] == "custom" and not branding.CUSTOM_SRC.exists():
            v["logo_style"] = "vaanam"
        branding.build(v, force=True)
        return v


def _light(hex_colour: str) -> bool:
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b > 150
