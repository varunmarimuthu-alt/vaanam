# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Drives the main window through a whole session with a stand-in Qt (tests/qtstub): load, identify (live
updates), folders, stacks, review mode, summary, apply, corrections, rename, re-identify dialog.
Run by test_gui_smoke.py in a separate process so the stand-in never mixes with a real PySide6."""
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import test_sorter as T  # noqa: E402
from wildsort import gui, sorter  # noqa: E402


class MP:
    def setattr(self, obj, name, val):
        setattr(obj, name, val)

    def setitem(self, d, k, v):
        d[k] = v


tmp = pathlib.Path(tempfile.mkdtemp())
T.make_shoot(tmp, {"kingfisher_001.NEF": 0, "kingfisher_002.NEF": 0.1, "tiger_010.CR3": 30, "meh_070.PEF": 60}, MP())
s = T.make_sorter(transfer="copy", output_subfolder="Out", write_xmp=True)
plan = s.plan(tmp)
w = gui.MainWindow()
w.s.update(transfer="copy", output_subfolder="Out", write_xmp=True, show_tamil_names=False)
w.model.set_items(plan.items)
w._by_path = {}
w._live_items(plan.items[:2]); w._flush_folders()
w._done(plan, "preview")


class Item:
    def __init__(self, f):
        self.f = f

    def data(self, role):
        return self.f


w._folder_clicked(Item("_Needs_Review"))
assert len(w._folder_items("_Needs_Review")) == 1
m = w.model
m.filter_key, m.filter_text, m.filter_folder = "all", "", ""
m.stacking, m.expanded = True, set(); m._refilter()
assert len(m.rows) == 3 and list(m._stack.values()) == [(2, True)]
cover = next(r for r in m.rows if m._stack.get(id(r)))
assert len(m.stacked_members(cover)) == 2
m.expanded = {cover.burst}; m._refilter(); assert len(m.rows) == 4
m.stacking = False; m._refilter(); assert len(m.rows) == 4
w._review_start(); assert len(w._rv_queue) == 1
w._review_file("Not Wildlife/Landscapes")
assert next(i for i in plan.items if i.raw.path.name == "meh_070.PEF").decision.folder == "Not Wildlife/Landscapes"
w._summary_card(plan, "preview")
s.apply(plan); w._done(plan, "sort")
it = next(i for i in plan.items if i.raw.path.name == "meh_070.PEF")
sorter.set_destination(it, "Birds/Malabar Grey Hornbill (Ocyceros griseus)", w.s)
w._after_edit([it], "x")
assert "Ocyceros griseus" in str(it.placed) and it.placed.exists()
gui.ReidentifyDialog(w.s, 3, True).choice()
gui.RenameDialog(["A (b c)"], "Birds/X", 2).folder()
gui.SettingsDialog(w.s, w).values()
w._about()

# ---- 0.18: gallery, compare, zoom, drag & drop, Ctrl+Z, lifers, status clock, trip report, first run
from wildsort import gui_extras, gui_lifelist  # noqa: E402
w._show_gallery(); w._fill_gallery()
rows = gui_extras.gallery_rows(plan.items, lambda f: sorter.base_folder(f, w.s))
assert rows and all(r[4] >= 1 for r in rows)
w._gallery_open(rows[0][0]); assert w._current_folder == rows[0][0]
w._zoom_toggled(True); w._zoom_toggled(False)
gui_extras.CompareDialog(plan.items[:2], w._flag_items, w)
w._compare()
tiger = next(i for i in plan.items if i.raw.path.name == "tiger_010.CR3")
before = (tiger.decision.folder, tiger.focus)
w._flag_items([tiger], "reject"); assert tiger.focus == "reject"
w._undo_edit(); assert (tiger.decision.folder, tiger.focus) == before
w._selected = lambda: [tiger]
w._drop_on_folder("Birds/Malabar Grey Hornbill (Ocyceros griseus)")
assert "Ocyceros griseus" in tiger.decision.folder and tiger.placed.exists()
w._drop_on_folder("Birds")                       # a group, not a species: refused
assert "Ocyceros griseus" in tiger.decision.folder
w._undo_edit(); assert tiger.decision.folder == before[0] and tiger.placed.exists()
w._mark_lifers(plan.items); assert w.model.lifers
w.clock.clock = iter([0, 1, 2, 3]).__next__
w._progress(0, 10, "Identifying 1 of 10"); w._progress(4, 10, "Identifying 5 of 10")
assert "left" in w.clock.text(4, 10)
w._log("Cloud check failed: error 429")
out = tmp / "report.html"
gui.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (str(out), ""))
w._open_path = lambda p: None
w._trip_report()
page = out.read_text(encoding="utf-8")
assert "Varun Marimuthu" in page and "Ocyceros griseus" in page, page[:500]
gui_extras.FirstRunDialog(w.s, [("offline", "This PC"), ("gemini", "Gemini")]).values()
w._first_run()
w._show_guesses(plan.items[0])
gui_lifelist.LifeListDialog(w.s, w)
v = gui.SettingsDialog(w.s, w).values(); assert v["theme"] in ("dark", "light")
gui._apply_theme(gui.QApplication.instance() or gui.QApplication(), {"theme": "light", "text_scale": 1.15})

# ---- 0.19: folders explorer, back / forward, "wrong species?" for a whole folder, review skip -> unclear,
#      photos of each guess, finalise + learning, countries, splitters
from wildsort.categories import UNCLEAR_FOLDER  # noqa: E402
w._navigate("")
assert w._current_folder == "" and w.nav.current == ""
w._navigate("Birds"); assert w._current_folder == "Birds"
kf = sorter.base_folder(next(i for i in plan.items if i.raw.path.name == "kingfisher_001.NEF").decision.folder, w.s)
w._navigate(kf); assert w.nav.current == kf
w._nav_back(); assert w._current_folder == "Birds"
w._nav_forward(); assert w._current_folder == kf
w._nav_upwards(); assert w._current_folder == "Birds"
w._navigate(kf)
kitems = w._folder_items(kf)
assert len(kitems) >= 2
for i in kitems:
    i.decision.guesses = [("Common Kingfisher", "Alcedo atthis", 0.6, "bird"),
                          ("Stork-billed Kingfisher", "Pelargopsis capensis", 0.3, "bird"),
                          ("White-throated Kingfisher", "Halcyon smyrnensis", 0.1, "bird")]
w._fx_begin()
assert [a[1] for a in w._fx_alts] == ["Pelargopsis capensis", "Halcyon smyrnensis"]
w._fx_choose(0)
assert all(i.decision.scientific == "Pelargopsis capensis" for i in kitems)
assert all(i.placed.exists() and "Pelargopsis" in str(i.placed) for i in kitems)   # already finalised: moved
w._undo_edit(); assert all(i.decision.scientific == "Alcedo atthis" for i in kitems)
w._fx_suggested([("Pied Kingfisher", "Ceryle rudis", 0.5, "bird")]); assert w._fx_alts[0][1] == "Ceryle rudis"
assert s.suggest(kitems)                                          # the AI looks again (stand-in engine)
rv = next(i for i in plan.items if i.raw.path.name == "tiger_010.CR3")
sorter.set_destination(rv, "_Needs_Review", w.s)
w._review_start(); assert w._reviewing and w._rv_queue == [rv]
w.rv_photos.show_guesses([("Tiger", "Panthera tigris", 0.6, "mammal")], w._tamil)
w.rv_photos.set_typed("leopard", None); w.rv_photos.set_typed("Leopard", "Panthera pardus"); w.rv_photos.set_state("Panthera pardus", "none")
w.rv_photos._more(0); assert "Panthera tigris" in w.rv_photos.expanded
w._review_skip()                                                 # Skip: goes to Unclear and rejects
assert rv.decision.folder == UNCLEAR_FOLDER and rv.decision.status == "unclear" and not w._reviewing
w._navigate(UNCLEAR_FOLDER); assert rv in w._folder_items(UNCLEAR_FOLDER)
plan.applied_mode = "copy"; plan.finalised = False
w._learn(plan); assert plan.learned is not None
gui_extras.LearningDialog(w)
w._countries_changed(); w._update_key_state(); w._update_steps(); w._save_splits(); w._restore_splits()
w._toggle_log(True); w._toggle_log(False); w._escape(); w._show_all()
gui_extras.FirstRunDialog(w.s, [("offline", "This PC")], cloud=False).values()
# ---- 0.19 menus, theme switch, Tamil line, folder header with bursts
w._build_menu()
w._set_look(theme="light"); assert w.s["theme"] == "light"
w._set_look(theme="dark", scale=1.15); assert w.s["text_scale"] == 1.15
w._toggle_setting("show_tamil_names", False); assert w._tamil_line("Alcedo atthis") == ""
w._toggle_setting("show_tamil_names", True)
w._navigate(kf); w._update_folder_head()
from wildsort.tamil import shared  # noqa: E402
shared().names["alcedo atthis"] = "சிறிய மீன்கொத்தி"
assert w._tamil_line("Alcedo atthis") == "சிறிய மீன்கொத்தி"
w._sync_engine_menu(0); w._open_doc = lambda rel: None; w._focus_countries()
# ---- 0.19.2 place box with suggestions
pb = w.place_box
pb._results["Thattekad Bird Sanctuary, IN-KL, IN"] = {"id": 7, "name": "x", "lat": 10.1, "lng": 76.7}
pb._picked("Thattekad Bird Sanctuary, IN-KL, IN")
assert w.s["place"].startswith("Thattekad") and w.s["place_point"] == [10.1, 76.7] and w.s["place_id"] == 7
assert w.s["recent_places"][0].startswith("Thattekad")
w._place_changed(); assert w.s["region_hint"] == w.s["place"]
pb._store("Nowhere", None); assert w.s["place_point"] == []
w._ask_location(str(tmp)); w._collect()
# ---- 0.19.3 docked Activity log, ticking clock, shortcut, about
w._busy(True); w._progress(3, 10, "Identifying 3 of 10"); w._tick(); w._busy(False)
w._toggle_log(True); w._dock_visibility(True); w._toggle_log(False); w._save_splits()
w._about()
gui.subprocess.run = lambda *a, **k: type("R", (), {"returncode": 0, "stdout": "ok", "stderr": ""})()
w._desktop_shortcut()
# ---- 0.19.4 world species lists, weekly
from wildsort import worldlists  # noqa: E402
worldlists.update = lambda s, **k: {"updated": 6, "kept": 0, "failed": []}
w._update_lists(force=True)
import time as _t  # noqa: E402
for _ in range(50):
    if not w._lists_busy:
        break
    _t.sleep(0.02)
w._lists_done({"updated": 6, "kept": 0, "failed": [], "lists_updated": 123.0})
assert w.s["lists_updated"] == 123.0 and not w._lists_busy
w._lists_info()
# ---- 0.19.5 error log, crash notice
w._after_crash("Fatal Python error: test"); w._open_error_logs()
# ---- 0.20 worker process: the window's side
pw = gui.ProcWorker(dict(w.s), str(tmp), None, "sort", plan, [])     # the plan packs (pickles) fine
import pickle  # noqa: E402
assert pickle.loads(pw.blob).plan.items[0].raw.path == plan.items[0].raw.path
got = []
pw.finished.connect(lambda p, m: got.append((p, m)))
pw._done(pickle.loads(pickle.dumps(plan)), [])                       # results merge onto the window's plan
pw._fail("The worker process stopped unexpectedly (exit code 3).", "crashed")
assert pw.fail_kind == "crashed"
w._report_problem()
w.worker = pw; w._last_start = ("preview", False, None, "same", "")
w._failed("The worker process stopped unexpectedly (exit code 3).")
pw.fail_kind = "cancelled"; w._failed("Stopped.")
# ---- 0.21 setup wizard (keys once, photos, place + month with spelling forgiven, list, options, begin)
import PySide6  # noqa: E402
STUB = "qtstub" in (PySide6.__file__ or "")


def ok(cond, msg=""):
    """Checks that need real widgets (text boxes, pages) - with the real Qt only (gui_real_qt.py)."""
    if not STUB:
        assert cond, msg


from wildsort import gui_setup  # noqa: E402
from wildsort.location import Checklist  # noqa: E402
ws = dict(w.s); ws.update(keys_asked=False, welcome_done=False, setup_done=False, last_input=str(tmp),
                          place="", place_point=[], trip_month=0)
engines = [("offline", "This PC (offline AI)"), ("hybrid", "This PC + cloud for unsure photos")]
wz = gui_setup.SetupWizard(ws, w, engines, cloud=True)
assert wz.names == ["keys", "folders", "place", "list", "options", "ready"]
wz.k_ebird.setText("EBIRDKEY"); wz.go(1)
assert ws["keys_asked"]
ok(ws["ebird_api_key"] == "EBIRDKEY" and wz.current() == "folders", (ws.get("ebird_api_key"), wz.current()))
wz.f_in.setText(str(tmp)); wz.go(1); ok(wz.current() == "place", wz.current())
THATTEKAD = {"name": "Thattekad Bird Sanctuary, Kerala, India", "short": "Thattekad Bird Sanctuary",
             "lat": 10.13, "lng": 76.68, "country": "India", "cc": "IN", "state": "Kerala", "kind": "locality",
             "radius_km": 30, "source": "OpenStreetMap"}
wz.place.line.setText("Thatekad")
wz.place.set_hits([THATTEKAD], typed="Thatekad")
wz.place._row(0)
assert wz.place.chosen["cc"] == "IN"
wz.month.setCurrentIndex(1)
wz.no_place.setChecked(False)
wz._commit("place")
ok(ws["trip_month"] == 1, ws["trip_month"])
assert ws["place"].startswith("Thattekad") and ws["place_point"] == [10.13, 76.68] and ws["place_cc"] == "IN"
assert ws["place_radius_km"] == 30 and ws["recent_places"][0].startswith("Thattekad")
built = Checklist("area_x", "Thattekad", {"bird"}); built.info = {"in_season": 3, "month": 1, "season": "Dec–Feb"}
worldlists.build_now = lambda s, log=print: (log("downloading"), built)[1]
wz._enter_list(); wz._build_list()
wz._commit("options"); wz._enter_ready()
ok(ws["engine"] in ("offline", "hybrid"), ws["engine"])
wz.no_place.setChecked(True); wz._commit("place"); ok(ws["place"] == "" and ws["place_point"] == [])
wz.go(1); wz.go(1); wz.go(1); wz.go(1)
wz2 = gui_setup.SetupWizard(dict(ws), w, engines)
assert wz2.names[0] == "folders"                                   # keys asked once only
w.s.update(engine="gemini", gemini_api_key="")
w._keys = lambda first_run=False: None
assert not w._keys_if_needed()
w.s.update(engine="offline"); assert w._keys_if_needed()
w._setup(ask_keys=False); w._update_session(); w._apply_settings_to_widgets()
w._toggle_left(True); w._toggle_left(False)
# ---- 0.21 disk space, review photos deleted after Finalise (species index kept)
w._update_disk(); w._disk_info(); w._after_finalise()
# ---- 0.21 explorer over the photo folder before Identify; the filters are a dropdown
w.plan = None; w._last_plan = None; w._sorted_view = False
for it, sd in zip(plan.items, ["", "Day 1", "Day 1", "Day 2/Evening"]):
    it.src_dir = sd
tree = w._input_tree()
assert sorted(tree) == ["", "Day 1", "Day 2", "Day 2/Evening"] and len(tree["Day 2"]) == 1
w.nav = gui.NavHistory(); w._navigate("")
assert w._current_folder == "" and w._input_mode()
w._navigate("Day 1"); ok(w.model.filter_folder == "src:Day 1", w.model.filter_folder)
w._navigate("" + gui.FILES_HERE); ok(w.model.filter_folder == "src=", w.model.filter_folder)
w._nav_upwards(); assert w._current_folder == ""
w._navigate("Day 2/Evening"); w._nav_back(); w._nav_forward(); w._update_nav()
w._set_filter(key="bird"); w._set_filter(key="all")
w.plan = w._last_plan = plan; w._sorted_view = True                  # back to the sorted folders
print("GUI SMOKE OK")
