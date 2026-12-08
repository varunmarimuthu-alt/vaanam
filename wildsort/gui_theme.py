# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Dark, Lightroom-inspired look in the colours of the night sky: deep blue-grey panels, one sky-blue accent."""
from __future__ import annotations

BG = "#111a26"          # window / grid background
PANEL = "#172334"       # side panels
PANEL_2 = "#1e2d42"     # section headers, inputs
LINE = "#2a3c55"
TEXT = "#c9d6e6"
TEXT_DIM = "#8798ad"
TEXT_BRIGHT = "#f2f7fc"
ACCENT = "#4aa8e8"      # selection / primary
GREEN = "#6fbf73"
AMBER = "#e0a83c"
RED = "#d9605a"

STATUS_COLOR = {"sorted": GREEN, "review": AMBER, "unreadable": RED, "pending": "#5f7187", "unclear": "#8798ad"}

QSS = f"""
* {{ font-family: "Segoe UI", "Nirmala UI", "Latha", "SF Pro Text", "Helvetica Neue", Arial; font-size: 10pt; color: {TEXT}; }}
QMainWindow, QWidget#central, QStackedWidget, QListView#grid {{ background: {BG}; }}
QWidget#leftPanel, QWidget#rightPanel, QScrollArea#leftScroll, QScrollArea#rightScroll,
QScrollArea#leftScroll > QWidget > QWidget, QScrollArea#rightScroll > QWidget > QWidget {{ background: {PANEL}; }}
QWidget#topBar {{ background: #0b1420; border-bottom: 1px solid #050a12; }}
QLabel#brand {{ font-size: 17pt; font-weight: 300; color: {TEXT_BRIGHT}; letter-spacing: 1px; }}
QLabel#brandSub {{ color: {TEXT_DIM}; font-size: 9pt; }}
QLabel#module {{ color: {TEXT_DIM}; font-size: 12pt; padding: 0 10px; }}
QLabel#moduleActive {{ color: {TEXT_BRIGHT}; font-size: 12pt; padding: 0 10px; }}
QLabel#dim {{ color: {TEXT_DIM}; font-size: 9pt; }}
QLabel#fileTitle {{ color: {TEXT_BRIGHT}; font-size: 12pt; font-weight: 600; }}
QLabel#species {{ color: {TEXT_BRIGHT}; font-size: 13pt; }}
QLabel#tamil {{ color: #9fd3ff; font-size: 13pt; font-family: "Nirmala UI", "Latha", "Noto Sans Tamil", "Segoe UI"; }}
QLabel#sci {{ color: {TEXT_DIM}; font-style: italic; }}
QLabel#loupeCaption {{ color: {TEXT}; background: rgba(0,0,0,150); padding: 6px 10px; border-radius: 4px; }}

QToolButton#sectionHeader {{
    background: {PANEL_2}; color: {TEXT_BRIGHT}; border: none; border-bottom: 1px solid #0e1724;
    padding: 7px 10px; text-align: left; font-weight: 600; font-size: 9.5pt; letter-spacing: 0.5px;
}}
QToolButton#sectionHeader:hover {{ background: #24364e; }}
QWidget#sectionBody {{ background: {PANEL}; }}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit {{
    background: #132032; border: 1px solid {LINE}; border-radius: 3px; padding: 4px 6px;
    selection-background-color: {ACCENT}; color: {TEXT_BRIGHT};
}}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border: 1px solid {ACCENT}; }}
QLineEdit:disabled, QComboBox:disabled {{ color: #5f7187; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{ background: #152335; border: 1px solid {LINE}; selection-background-color: {ACCENT}; }}

QPushButton {{
    background: #22344b; border: 1px solid #2f4562; border-radius: 3px; padding: 5px 12px; color: {TEXT_BRIGHT};
}}
QPushButton:hover {{ background: #2c4260; border-color: #3d5677; }}
QPushButton:pressed {{ background: #192838; }}
QPushButton:disabled {{ color: #56677e; background: #192838; border-color: #26384f; }}
QPushButton#primary {{ background: {ACCENT}; border-color: {ACCENT}; color: white; font-weight: 600; }}
QPushButton#primary:hover {{ background: #6cbbef; }}
QPushButton#primary:disabled {{ background: #24405e; color: #7d92aa; border-color: #24405e; }}
QPushButton#danger:hover {{ background: #5a2d2b; border-color: {RED}; }}
QPushButton#chip {{ background: transparent; border: 1px solid #2f4460; border-radius: 11px; padding: 3px 10px; color: {TEXT}; }}
QPushButton#chip:checked {{ background: #e6e6e6; color: #0a121d; border-color: #e6e6e6; }}
QPushButton#chip:hover:!checked {{ border-color: #5f7187; }}
QPushButton#flagKeep:hover {{ border-color: {GREEN}; }}
QPushButton#flagReject:hover {{ border-color: {RED}; }}
QPushButton#flagReview:hover {{ border-color: {AMBER}; }}
QToolButton#viewToggle {{ background: transparent; border: 1px solid #2f4460; padding: 3px 10px; color: {TEXT}; }}
QToolButton#viewToggle:checked {{ background: #2f4562; color: {TEXT_BRIGHT}; }}

QCheckBox {{ spacing: 7px; color: {TEXT}; }}
QCheckBox::indicator {{ width: 14px; height: 14px; border: 1px solid #3d5677; border-radius: 3px; background: #132032; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; border-color: {ACCENT}; }}
QCheckBox:disabled {{ color: #5a5a5a; }}
QCheckBox::indicator:disabled {{ background: #172334; border-color: #2a3c55; }}
QLabel:disabled {{ color: #5a5a5a; }}

QListView#grid {{ border: none; outline: none; }}
QListWidget {{ background: transparent; border: none; outline: none; }}
QListWidget::item {{ padding: 4px 6px; border-radius: 3px; }}
QListWidget::item:selected {{ background: #2a3c55; color: {TEXT_BRIGHT}; }}
QListWidget::item:hover {{ background: #213148; }}
QListWidget#gallery {{ background: {BG}; }}
QListWidget#gallery::item {{ background: #18263a; border-radius: 6px; padding: 8px; margin: 2px; color: {TEXT_BRIGHT}; }}
QListWidget#gallery::item:hover {{ background: #22344b; }}
QListWidget#gallery::item:selected {{ background: #2a3c55; }}

QProgressBar {{ background: #0a121d; border: none; border-radius: 2px; height: 4px; text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 2px; }}
QProgressBar#mainProgress {{ background: #18263a; border: 1px solid #2a3c55; border-radius: 4px; color: {TEXT_BRIGHT};
    font-weight: 600; text-align: center; }}
QProgressBar#mainProgress::chunk {{ background: {ACCENT}; border-radius: 3px; }}
QProgressBar#confidence {{ height: 6px; }}
QSlider::groove:horizontal {{ height: 3px; background: #2f4562; border-radius: 1px; }}
QSlider::handle:horizontal {{ background: #ddd; width: 12px; margin: -5px 0; border-radius: 6px; }}

QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #2f4562; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: #3d5677; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: #2f4562; border-radius: 4px; min-width: 30px; }}
QScrollBar::handle:horizontal:hover {{ background: #3d5677; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QSplitter::handle {{ background: #132032; }}
QSplitter::handle:hover {{ background: #2f4562; }}
QSplitter::handle:pressed {{ background: {ACCENT}; }}
QWidget#stepBar {{ background: #111a26; border-bottom: 1px solid #050a12; }}
QToolButton#step {{ background: transparent; border: 1px solid transparent; border-radius: 4px; padding: 4px 10px; color: {TEXT_DIM}; }}
QToolButton#step:hover {{ border-color: #2f4460; color: {TEXT}; }}
QToolButton#step[state="active"] {{ background: {ACCENT}; color: #0a121d; font-weight: 600; }}
QToolButton#step[state="next"] {{ border-color: {ACCENT}; color: {TEXT_BRIGHT}; }}
QToolButton#step[state="done"] {{ color: {TEXT}; }}
QWidget#navBar {{ background: #0e1724; border-bottom: 1px solid #050a12; }}
QToolButton#navButton {{ background: transparent; border: 1px solid #2f4460; border-radius: 4px; padding: 2px 9px; color: {TEXT}; }}
QToolButton#navButton:disabled {{ color: #56677e; border-color: #1e2d42; }}
QToolButton#crumb {{ background: transparent; border: none; padding: 2px 6px; color: {TEXT_BRIGHT}; }}
QToolButton#crumb:hover {{ color: {ACCENT}; }}
QToolButton#menuButton {{ background: #1e2d42; border: 1px solid #2f4460; border-radius: 4px; padding: 4px 12px; color: {TEXT}; }}
QToolButton#menuButton::menu-indicator {{ image: none; width: 0; }}
QMenuBar {{ background: #0b1420; color: {TEXT}; border-bottom: 1px solid #050a12; padding: 1px 6px; }}
QMenuBar::item {{ background: transparent; padding: 4px 10px; border-radius: 3px; }}
QMenuBar::item:selected {{ background: #24364e; color: {TEXT_BRIGHT}; }}
QMenu {{ background: #152335; color: {TEXT}; border: 1px solid #2f4460; padding: 4px 0; }}
QMenu::item {{ padding: 5px 28px 5px 24px; }}
QMenu::item:selected {{ background: #2a3c55; color: {TEXT_BRIGHT}; }}
QMenu::item:disabled {{ color: #56677e; }}
QMenu::separator {{ height: 1px; background: #2f4460; margin: 4px 10px; }}
QLabel#folderHead {{ background: #0e1724; color: {TEXT_BRIGHT}; padding: 8px 12px; border-bottom: 1px solid #050a12; }}
QListWidget#countryList {{ background: #0e1724; border: 1px solid #2f4460; border-radius: 4px; }}
QStatusBar {{ background: #0b1420; color: {TEXT_DIM}; border-top: 1px solid #050a12; }}
QStatusBar QLabel {{ color: {TEXT_DIM}; }}
QToolTip {{ background: #1b2a40; color: {TEXT_BRIGHT}; border: 1px solid #3d5677; padding: 4px; }}
QDialog {{ background: {PANEL}; }}
QMessageBox {{ background: {PANEL}; }}
QGroupBox {{ border: none; margin-top: 4px; font-weight: 600; }}
QGroupBox::title {{ color: {TEXT_DIM}; }}
QPlainTextEdit#activity {{ background: #0a121d; border: none; font-family: Consolas, "Cascadia Mono", monospace; font-size: 9pt; color: #94a6bb; }}
"""


DEFAULT_ACCENT = ACCENT

# grid cells (drawn by the thumbnail delegate) follow the theme too
CELL, CELL_HOVER, CELL_SELECTED, STACK_1, STACK_2, BADGE = "#152335", "#18263a", "#2f4460", "#0e1724", "#132032", "#3d5677"
DARK = dict(BG=BG, PANEL=PANEL, PANEL_2=PANEL_2, LINE=LINE, TEXT=TEXT, TEXT_DIM=TEXT_DIM, TEXT_BRIGHT=TEXT_BRIGHT,
            CELL=CELL, CELL_HOVER=CELL_HOVER, CELL_SELECTED=CELL_SELECTED, STACK_1=STACK_1, STACK_2=STACK_2, BADGE=BADGE)

# Day-sky light theme: every dark colour of the style sheet mapped to a light one
LIGHT_MAP = {
    "#111a26": "#eef4fa", "#172334": "#f7fafd", "#1e2d42": "#e3ecf5", "#2a3c55": "#c9d6e4", "#0b1420": "#dde8f3",
    "#050a12": "#b8c7d8", "#0e1724": "#d4e0ec", "#24364e": "#d7e3ef", "#132032": "#ffffff", "#152335": "#ffffff",
    "#2c4260": "#cfdceb", "#192838": "#e6edf5", "#2f4460": "#bcd2ea", "#213148": "#e3ecf5", "#18263a": "#edf3f9",
    "#1b2a40": "#ffffff", "#0a121d": "#f4f7fb", "#22344b": "#e8eff6", "#3d5677": "#9fb3c8", "#2f4562": "#c4d3e3",
    "#26384f": "#c9d6e4", "#56677e": "#9aa8b7", "#5f7187": "#7d8b9a", "#6f8196": "#7d8b9a",
    "#c9d6e6": "#24313f", "#8798ad": "#5b6b7c", "#f2f7fc": "#0d1722", "#94a6bb": "#4e5d6d", "#e6e6e6": "#2a3b4f",
    "#9fd3ff": "#1565b8", "#24405e": "#a9c4e0", "#7d92aa": "#5b6b7c",
}
LIGHT = {k: LIGHT_MAP.get(v, v) for k, v in DARK.items()}
LIGHT_ACCENT = "#1f7fd1"      # the light theme needs a deeper blue for contrast


def _scale_fonts(qss: str, scale: float) -> str:
    import re
    if abs(scale - 1.0) < 0.01:
        return qss
    return re.sub(r"font-size: (\d+(?:\.\d+)?)pt", lambda m: f"font-size: {float(m.group(1)) * scale:.1f}pt", qss)


def apply(app, accent: str | None = None, theme: str = "dark", text_scale: float = 1.0) -> None:
    """Dark (night sky) or light (day sky) theme, text size 100-140 %; accent = the logo colour when the user
    chose "use the logo colour" (else the default blue)."""
    global ACCENT, BG, PANEL, PANEL_2, LINE, TEXT, TEXT_DIM, TEXT_BRIGHT, CELL, CELL_HOVER, CELL_SELECTED
    global STACK_1, STACK_2, BADGE
    from PySide6.QtGui import QColor, QPalette
    light = theme == "light"
    colours = LIGHT if light else DARK
    (BG, PANEL, PANEL_2, LINE, TEXT, TEXT_DIM, TEXT_BRIGHT, CELL, CELL_HOVER, CELL_SELECTED, STACK_1, STACK_2,
     BADGE) = (colours[k] for k in ("BG", "PANEL", "PANEL_2", "LINE", "TEXT", "TEXT_DIM", "TEXT_BRIGHT", "CELL",
                                    "CELL_HOVER", "CELL_SELECTED", "STACK_1", "STACK_2", "BADGE"))
    ACCENT = accent or (LIGHT_ACCENT if light else DEFAULT_ACCENT)
    if light:   # a pale logo colour would vanish on white: use it only if it is dark enough
        r, g, b = (int(ACCENT[i:i + 2], 16) for i in (1, 3, 5))
        if 0.2126 * r + 0.7152 * g + 0.0722 * b > 150:
            ACCENT = LIGHT_ACCENT
    r, g, b = (int(ACCENT[i:i + 2], 16) for i in (1, 3, 5))
    on_accent = "#111111" if 0.2126 * r + 0.7152 * g + 0.0722 * b > 165 else "white"   # readable button text
    app.setStyle("Fusion")
    pal = QPalette()
    m = (lambda c: LIGHT_MAP.get(c, c)) if light else (lambda c: c)
    for role, col in ((QPalette.Window, PANEL), (QPalette.Base, m("#132032")), (QPalette.AlternateBase, PANEL_2),
                      (QPalette.Text, TEXT_BRIGHT), (QPalette.WindowText, TEXT), (QPalette.Button, m("#22344b")),
                      (QPalette.ButtonText, TEXT_BRIGHT), (QPalette.Highlight, ACCENT),
                      (QPalette.HighlightedText, on_accent), (QPalette.ToolTipBase, m("#1b2a40")),
                      (QPalette.ToolTipText, TEXT_BRIGHT), (QPalette.PlaceholderText, m("#6f8196"))):
        pal.setColor(role, QColor(col))
    app.setPalette(pal)
    hover = "#" + "".join(f"{min(255, int(c + (255 - c) * 0.18)):02x}" for c in (r, g, b))
    qss = (QSS.replace(DEFAULT_ACCENT, ACCENT).replace("#6cbbef", hover)
           .replace(f"border-color: {ACCENT}; color: white;", f"border-color: {ACCENT}; color: {on_accent};"))
    if light:
        import re
        qss = re.sub(r"#[0-9a-fA-F]{6}\b", lambda mm: LIGHT_MAP.get(mm.group(0).lower(), mm.group(0)), qss)
    app.setStyleSheet(_scale_fonts(qss, max(0.8, min(1.6, float(text_scale or 1.0)))))


def app_icon(s: dict | None = None):
    """The user's chosen logo (Logo and app icon dialog); the built-in mark if that cannot be drawn."""
    try:
        from . import branding, settings
        icon = branding.qicon(s if s is not None else settings.load())
        if icon is not None and not icon.isNull():
            return icon
    except Exception:
        pass
    return _fallback_icon()


def _fallback_icon():
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPainterPath, QPixmap
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QBrush(QColor("#222"))); p.setPen(Qt.NoPen)
    p.drawRoundedRect(2, 2, 60, 60, 14, 14)
    path = QPainterPath(QPointF(16, 50))
    path.cubicTo(QPointF(18, 26), QPointF(34, 12), QPointF(50, 12))
    path.cubicTo(QPointF(48, 30), QPointF(36, 44), QPointF(16, 50))
    p.setBrush(QBrush(QColor(DEFAULT_ACCENT)))
    p.drawPath(path)
    p.setPen(QColor("#dddddd"))
    p.drawLine(16, 50, 40, 24)
    p.end()
    return QIcon(pm)
