# Vaanam (c) 2026 Varun Marimuthu - free for personal, non-commercial use (PolyForm Noncommercial 1.0.0, see LICENSE).
"""The same session as gui_smoke_flow.py, but with the REAL PySide6 / Qt (offscreen - no screen needed),
then screenshots of the window in its main states. Run by test_gui_real_qt.py (skipped without PySide6) and
by the GitHub workflow on Windows and Linux, which uploads the screenshots."""
import os
import pathlib
import runpy
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
here = pathlib.Path(__file__).parent
sys.path.insert(0, str(here.parent))

from PySide6.QtGui import QDesktopServices  # noqa: E402
from PySide6.QtWidgets import (QApplication, QDialog, QFileDialog, QInputDialog, QMenu,  # noqa: E402
                               QMessageBox)

app = QApplication.instance() or QApplication(sys.argv)
# nobody is there to click: every modal dialog returns at once
QMessageBox.exec = lambda self: 0
for name in ("question", "warning", "information", "critical"):
    setattr(QMessageBox, name, staticmethod(lambda *a, **k: QMessageBox.No))
QDialog.exec = lambda self: 0
QMenu.exec = lambda self, *a, **k: None
QInputDialog.getText = staticmethod(lambda *a, **k: ("", False))
QInputDialog.getItem = staticmethod(lambda *a, **k: ("", False))
QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: "")
QDesktopServices.openUrl = staticmethod(lambda *a, **k: True)

# 0.20.0 crashed (access violation) because background results were handled IN the background thread.
# Every background helper must hand its result to the window's thread:
from PySide6.QtCore import QEventLoop, QThread, QTimer  # noqa: E402
from wildsort import refphotos  # noqa: E402
from wildsort.gui_extras import fetch_sets_bg  # noqa: E402
from wildsort.gui_widgets import run_bg  # noqa: E402

seen = {}


def _wait(key):
    loop = QEventLoop()
    t = QTimer(); t.timeout.connect(lambda: key in seen and loop.quit()); t.start(20)
    QTimer.singleShot(10000, loop.quit)
    loop.exec()


run_bg(None, lambda: 42, lambda v: seen.update(bg=(v, QThread.currentThread() == app.thread())))
_wait("bg")
assert seen.get("bg") == (42, True), f"run_bg callback ran in the wrong thread: {seen}"
run_bg(None, lambda: 1 / 0, lambda v: None, lambda m: seen.update(fail=QThread.currentThread() == app.thread()))
_wait("fail")
assert seen.get("fail") is True, f"run_bg failure callback ran in the wrong thread: {seen}"
real_fetch = refphotos.fetch_sets
refphotos.fetch_sets = lambda names, *a, **k: 3
_keep = fetch_sets_bg(["A b"], lambda n: seen.update(sets=(n, QThread.currentThread() == app.thread())))
_wait("sets")
refphotos.fetch_sets = real_fetch
assert seen.get("sets") == (3, True), f"photo download callback ran in the wrong thread: {seen}"
print("THREADS OK")

g = runpy.run_path(str(here / "gui_smoke_flow.py"), run_name="__main__")
w, gui, plan = g["w"], g["gui"], g["plan"]

out = pathlib.Path(os.environ.get("VAANAM_SCREENSHOTS", here.parent / "screenshots"))
out.mkdir(parents=True, exist_ok=True)


def shot(name, size=(1600, 1000)):
    w.resize(*size)
    w.show()
    for _ in range(5):
        app.processEvents()
    for sc in (w.left_scroll, w.right_scroll):          # as a person would see it: scrolled to the start
        sc.horizontalScrollBar().setValue(0)
    app.processEvents()
    # what is cut off: the widest thing inside each side panel compared with the panel itself
    for label, sc in (("left", w.left_scroll), ("right", w.right_scroll)):
        need, have = sc.widget().minimumSizeHint().width(), sc.viewport().width()
        if need > have:
            print(f"CLIPPED {name} {label}: content needs {need}px, panel shows {have}px")
            if name.startswith("1-"):
                from PySide6.QtWidgets import QWidget
                kids = []
                for k in sc.widget().findChildren(QWidget):
                    if not k.isVisible():
                        continue
                    try:
                        txt = str(k.text())[:40]
                    except Exception:
                        txt = ""
                    kids.append((k.minimumSizeHint().width(), type(k).__name__, k.objectName(), txt))
                for wdt, cls, obj, txt in sorted(kids, reverse=True)[:12]:
                    print(f"WIDEST {label} {wdt}px {cls} {obj} {txt!r}")
    w.grab().save(str(out / f"{name}.png"))


w._set_look(theme="dark", scale=1.0)
w._navigate("")
shot("1-folders-dark")
w._navigate("Birds")
shot("2-birds")
w._show_all()
shot("3-all-photos")
shot("4-small-window", (900, 640))            # nothing may be cut off at small sizes
w._toggle_log(True)
shot("5-activity-open")
w._toggle_log(False)
rv = next(i for i in plan.items if i.raw.path.name == "kingfisher_002.NEF")
g["sorter"].set_destination(rv, "_Needs_Review", w.s)
w._review_start()
shot("6-review")
w._review_end()
w._set_look(theme="light", scale=1.15)
w._navigate("")
shot("7-folders-light-large-text")
w.close()
print("REAL QT OK", out)
