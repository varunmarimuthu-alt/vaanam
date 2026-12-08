# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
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
refphotos.fetch_sets = lambda names, *a, on_each=None, **k: (on_each and on_each(names[0], "ok")) or 1
_keep2 = fetch_sets_bg(["A b"], lambda n: None,
                       on_each=lambda s, st: seen.update(each=(s, st, QThread.currentThread() == app.thread())))
_wait("each")
refphotos.fetch_sets = real_fetch
assert seen.get("each") == ("A b", "ok", True), f"per-species photo callback ran in the wrong thread: {seen}"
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
        if need > have and sc.isVisible():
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
# review: photos of each guess (sample pictures stand in for iNaturalist's, so nothing is downloaded)
import json  # noqa: E402
from PySide6.QtGui import QColor, QImage  # noqa: E402
rv.decision.guesses = [("Common Kingfisher", "Alcedo atthis", 0.55, "bird"),
                       ("Stork-billed Kingfisher", "Pelargopsis capensis", 0.25, "bird"),
                       ("White-throated Kingfisher", "Halcyon smyrnensis", 0.12, "bird")]
refphotos.DIR.mkdir(parents=True, exist_ok=True)
for k, (_c, sci, _s, _g) in enumerate(rv.decision.guesses + [("", "Ceryle rudis", 0, "bird")]):
    slug = refphotos._slug(sci)
    for j in range(6):
        img = QImage(400, 300, QImage.Format_RGB32)
        img.fill(QColor.fromHsv((k * 70 + j * 12) % 360, 120, 200))
        img.save(str(refphotos.DIR / f"{slug}_{j + 1}.jpg"))
    (refphotos.DIR / f"{slug}.set.json").write_text(json.dumps(
        {"credits": [f"(c) Photographer {j + 1}, CC BY-NC" for j in range(6)], "available": 6}), encoding="utf-8")
w.s["reference_photos"] = True
w._review_start()
shot("6-review")
w.rv_photos._more(0)                                 # "More photos": six of the first guess
w.rv_photos.set_typed("Pied Kingfisher", "Ceryle rudis")   # the 🔎 next to a typed name
shot("6b-review-more-and-typed")
assert w.rv_photos.rows[0]["lines"][1].isVisible() and w.rv_photos.rows[3]["box"].isVisible()
assert len(w.rv_photos.rows[0]["photos"]) == 6 and len(w.rv_photos.rows[3]["photos"]) == 3
assert w.rv_photos.typed == ("Pied Kingfisher", "Ceryle rudis")
from wildsort.gui_extras import PhotoViewer, SpeciesPhotosDialog  # noqa: E402
pv = PhotoViewer(w.rv_photos.rows[0]["photos"], 0, "Common Kingfisher", w)
pv.step(1); pv.step(-2); assert pv.i == 5
pv.resize(900, 700); pv.show(); app.processEvents(); pv.grab().save(str(out / "6c-photo-large.png")); pv.close()
refphotos.resolve = lambda q, *a, **k: ("Ceryle rudis", "Pied Kingfisher")
dlg = SpeciesPhotosDialog("Pied Kingfisher", w); dlg._found(("Ceryle rudis", "Pied Kingfisher"))
assert len(dlg.photos.rows[3]["photos"]) == 3, dlg.photos.typed
dlg.show(); app.processEvents(); dlg.grab().save(str(out / "6d-see-photos.png")); dlg.close()
assert not [m for m in sys.modules if "QtWebEngine" in m], "a web browser engine was loaded"
w._review_end()
w._set_look(theme="light", scale=1.15)
w._navigate("")
shot("7-folders-light-large-text")

# ---- 0.21: the setup, step by step
from wildsort import gui_setup  # noqa: E402
w._set_look(theme="dark", scale=1.0)
ws = dict(w.s); ws.update(keys_asked=False, welcome_done=False, place="", place_point=[], trip_month=2,
                          ebird_api_key="", last_input=str(g["tmp"]))
engines = [(w.engine.itemData(i), w.engine.itemText(i)) for i in range(w.engine.count())]
wz = gui_setup.SetupWizard(ws, w, engines, cloud=True)


def wshot(name, page):
    wz.show_page(wz.names.index(page))
    wz.resize(760, 600); wz.show()
    for _ in range(10):
        app.processEvents()
    wz.grab().save(str(out / f"{name}.png"))


wshot("8a-setup-keys", "keys")
wshot("8b-setup-photos", "folders")
wz.stack.setCurrentIndex(wz.names.index("place"))
wz.place.line.setText("Thatekad")
wz.place.set_hits([g["THATTEKAD"], {**g["THATTEKAD"], "name": "Thattekad, Kothamangalam, Kerala, India",
                                     "short": "Thattekad", "source": "iNaturalist"}], typed="Thatekad")
assert "Did you mean" in wz.place.status.text(), wz.place.status.text()
wz.month.setCurrentIndex(wz.month.findData(2))
wshot("8c-setup-place-month", "place")
assert wz._commit("place") and ws["trip_month"] == 2 and ws["place_cc"] == "IN"
wz._list_built = None
wz.show_page(wz.names.index("list"))            # starts building the list (a stand-in: no download)
for _ in range(300):
    if wz._list_built is not None:
        break
    app.processEvents(); QThread.msleep(10)
assert wz._list_built is not None, "the species list was not built"
wshot("8d-setup-species-list", "list")
wshot("8e-setup-options", "options")
wz._commit("options")
wshot("8f-setup-ready", "ready")
assert wz.b_next.text() == "Begin identification"
wz.close()

# ---- 0.21: the photo folder like a file explorer before Identify; the filters are a dropdown
w.plan = None; w._last_plan = None; w._sorted_view = False
for it, sd in zip(plan.items, ["", "Day 1", "Day 1", "Day 2/Evening"]):
    it.src_dir = sd
w.nav = gui.NavHistory()
w._navigate("")
assert w.stack.currentIndex() == 4 and w.gallery.count() == 3, w.gallery.count()   # photos here, Day 1, Day 2
shot("9a-explorer-photo-folder")
r0 = w.gallery.visualItemRect(w.gallery.item(0))
print("CARD", w.gallery.item(0).text().replace("\n", " | "), r0.width(), r0.height())
assert r0.height() > 150, f"card too small: {r0.width()}x{r0.height()}"
w._navigate("Day 1")
assert w.stack.currentIndex() == 1 and w.model.rowCount() >= 1
assert w.filter_combo.count() >= 5 and w.nav_back.isEnabled()
shot("9b-explorer-subfolder")
w.close()
print("REAL QT OK", out)
