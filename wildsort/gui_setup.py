# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""The step-by-step setup, shown when Vaanam starts (and with File > New sorting session):

  1 Keys (eBird, Gemini or Claude) - the first time only; later only if a key is needed
  2 Photos: the folder with your RAWs and where the sorted folders go
  3 Where and when: the place, typed freely (spelling forgiven), and the month of the trip
  4 Species list: built for that place and month (eBird with a key), kept in Vaanam's species index
  5 Options: which AI, copy or move, keywords, life list
  6 Ready: begin identification?"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QPushButton, QStackedWidget, QVBoxLayout, QWidget,
)

from .geo import MONTHS, season_label


def _page(title: str, intro: str = "") -> tuple[QWidget, QVBoxLayout]:
    w = QWidget()
    v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(10)
    t = QLabel(title); t.setObjectName("species"); t.setWordWrap(True)
    v.addWidget(t)
    if intro:
        i = QLabel(intro); i.setObjectName("dim"); i.setWordWrap(True); i.setTextFormat(Qt.RichText)
        v.addWidget(i)
    return w, v


class PlaceSearch(QWidget):
    """Type the region; matching places appear below (spelling mistakes forgiven - 'Did you mean ...?')."""

    def __init__(self, s: dict, parent=None):
        super().__init__(parent)
        self.s = s
        self.chosen: dict | None = None
        self.line = QLineEdit(s.get("place", ""))
        self.line.setPlaceholderText("e.g. Thattekad, Masai Mara, Valparai, Pantanal…")
        self.line.setClearButtonEnabled(True)
        self.status = QLabel(""); self.status.setObjectName("dim"); self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.RichText)
        self.results = QListWidget(); self.results.setObjectName("placeResults")
        self.results.setMinimumHeight(120)
        self.results.currentRowChanged.connect(self._row)
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(450)
        self.timer.timeout.connect(self.search)
        self.line.textEdited.connect(self._edited)
        self.line.returnPressed.connect(self.search)
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(6)
        v.addWidget(self.line); v.addWidget(self.status); v.addWidget(self.results, 1)
        self._hits: list[dict] = []
        pt = s.get("place_point") or []
        if s.get("place") and len(pt) >= 2:          # the place from last time, already found
            self.set_hits([{"name": s["place"], "short": s["place"], "lat": pt[0], "lng": pt[1],
                            "country": s.get("place_country", ""), "cc": s.get("place_cc", ""),
                            "radius_km": s.get("place_radius_km", 40), "source": "last time"}])

    def text(self) -> str:
        return self.line.text().strip()

    def _edited(self, _t):
        """Typing again: the earlier choice no longer counts until the new search answers."""
        self._hits = []
        self.results.clear()
        self.chosen = None
        self.status.setText("Keep typing - places appear here…" if len(self.text()) < 3 else "Searching…")
        self.timer.start()

    def search(self):
        text = self.text()
        if len(text) < 3:
            return
        self.status.setText("Searching…")
        from . import geo
        from .gui_widgets import run_bg
        known = list(self.s.get("recent_places") or [])

        def done(hits):
            if self.text() != text:
                return                                   # you kept typing
            self.set_hits(hits or [], typed=text)
        run_bg(self, lambda: geo.search(text, known=known), done,
               lambda _m: self.status.setText("Could not search (no internet?) - check the spelling and try again."))

    def set_hits(self, hits, typed: str = ""):
        from .geo import did_you_mean
        self._hits = [h for h in hits if h.get("name")]
        self.results.clear()
        for h in self._hits:
            extra = f"   ·  {h['source']}" if h.get("source") else ""
            it = QListWidgetItem(h["name"] + extra)
            it.setToolTip(f"{h.get('lat')}, {h.get('lng')}" if h.get("lat") is not None else "")
            self.results.addItem(it)
        if not self._hits:
            self.chosen = None
            self.status.setText("No place found. Check the spelling, or type a nearby town or the park's name.")
            return
        self.results.setCurrentRow(0)
        dym = did_you_mean(typed, self._hits) if typed else None
        if dym:
            self.status.setText(f"Did you mean <b>{dym['name']}</b>? It is selected - pick another below if not.")
        else:
            self.status.setText("Pick the place below (the first one is selected).")

    def _row(self, i):
        self.chosen = self._hits[i] if 0 <= i < len(self._hits) else None

    def store(self, s: dict) -> bool:
        """Put the chosen place into the settings. False when nothing is chosen."""
        h = self.chosen
        if not h:
            return False
        s["place"] = h["name"]
        s["region_hint"] = h["name"]
        if h.get("lat") is not None:
            s.update(place_point=[h["lat"], h["lng"]], place_cc=h.get("cc", ""),
                     place_country=h.get("country", ""), place_radius_km=int(h.get("radius_km") or 40))
        else:
            s.update(place_point=[], place_cc="", place_country="")     # looked up when the list is built
        recent = [h["name"]] + [p for p in (s.get("recent_places") or []) if p != h["name"]]
        s["recent_places"] = recent[:10]
        return True


class SetupWizard(QDialog):
    """Vaanam's start: one question at a time. `begin` is True when you chose to start identifying."""

    def __init__(self, s: dict, parent=None, engines=(), cloud: bool = True, ask_keys: bool | None = None):
        super().__init__(parent)
        self.s = s
        self.cloud = cloud
        self.begin = False
        self.setWindowTitle("Vaanam - new sorting session")
        self.setMinimumSize(640, 520)
        self.stack = QStackedWidget()
        self.names: list[str] = []
        if ask_keys is None:           # once only: keys are asked again later only when one is needed
            ask_keys = not (s.get("keys_asked") or s.get("welcome_done"))
        if ask_keys:
            self._add("keys", self._keys_page())
        self._add("folders", self._folders_page())
        self._add("place", self._place_page())
        self._add("list", self._list_page())
        self._add("options", self._options_page(engines))
        self._add("ready", self._ready_page())

        self.crumb = QLabel(""); self.crumb.setObjectName("dim")
        self.b_back = QPushButton("◀ Back"); self.b_back.clicked.connect(lambda: self.go(-1))
        self.b_next = QPushButton("Next ▶"); self.b_next.setObjectName("primary"); self.b_next.clicked.connect(lambda: self.go(1))
        self.b_close = QPushButton("Not now"); self.b_close.clicked.connect(self.reject)
        self.b_close.setToolTip("Close the setup - you can open it again with File > New sorting session")
        self.again = QCheckBox("Show this when Vaanam starts")
        self.again.setChecked(bool(s.get("setup_at_start", True)))
        bar = QHBoxLayout(); bar.addWidget(self.again); bar.addStretch(1)
        bar.addWidget(self.b_close); bar.addWidget(self.b_back); bar.addWidget(self.b_next)
        v = QVBoxLayout(self); v.setContentsMargins(22, 16, 22, 14); v.setSpacing(10)
        v.addWidget(self.crumb); v.addWidget(self.stack, 1); v.addLayout(bar)
        self.show_page(0)

    def _add(self, name, w):
        self.names.append(name)
        self.stack.addWidget(w)

    # ------------------------------------------------------------ pages
    def _keys_page(self):
        w, v = _page("Your keys",
                     "Asked only this once (change them later in Options > Keys). All are optional and free:<br>"
                     "<b>eBird</b> - bird lists of the place you shot (ebird.org/api/keygen).<br>"
                     "<b>Gemini</b> or <b>Claude</b> - a cloud AI for the photos the offline AI is unsure about "
                     "(only those, as small crops). Without one everything stays on this PC.")
        self.k_ebird = QLineEdit(self.s.get("ebird_api_key", ""))
        self.k_ebird.setPlaceholderText("eBird API key (free: ebird.org/api/keygen)")
        self.k_gemini = QLineEdit(self.s.get("gemini_api_key", "")); self.k_gemini.setEchoMode(QLineEdit.Password)
        self.k_gemini.setPlaceholderText("Gemini API key (free: aistudio.google.com)")
        self.k_claude = QLineEdit(self.s.get("claude_api_key", "")); self.k_claude.setEchoMode(QLineEdit.Password)
        self.k_claude.setPlaceholderText("Claude API key (console.anthropic.com)")
        f = QFormLayout(); f.setRowWrapPolicy(QFormLayout.WrapLongRows)
        f.addRow("eBird", self.k_ebird)
        if self.cloud:
            f.addRow("Gemini", self.k_gemini)
            f.addRow("or Claude", self.k_claude)
        v.addLayout(f)
        self.k_test = QPushButton("Check the keys"); self.k_test.clicked.connect(self._test_keys)
        self.k_result = QLabel(""); self.k_result.setObjectName("dim"); self.k_result.setWordWrap(True)
        v.addWidget(self.k_test, 0, Qt.AlignLeft); v.addWidget(self.k_result)
        v.addStretch(1)
        return w

    def _test_keys(self):
        from .gui_widgets import run_bg
        from .keys import test_keys
        vals = dict(self.s); vals.update(self._key_values())
        self.k_result.setText("Checking…"); self.k_test.setEnabled(False)

        def done(res):
            self.k_test.setEnabled(True)
            self.k_result.setText("   ".join(f"{k}: {v}" for k, v in (res or {}).items()) or "No keys to check.")
        run_bg(self, lambda: test_keys(vals), done, lambda m: (self.k_test.setEnabled(True), self.k_result.setText(str(m))))

    def _key_values(self) -> dict:
        if not hasattr(self, "k_ebird"):
            return {}
        out = {"ebird_api_key": self.k_ebird.text().strip()}
        if self.cloud:
            out.update(gemini_api_key=self.k_gemini.text().strip(), claude_api_key=self.k_claude.text().strip())
        return out

    def _folders_page(self):
        w, v = _page("Your photos",
                     "The folder with the RAW files from the trip, and where the species folders should go. "
                     "The originals are copied, never moved (unless you choose Move).")
        self.f_in = QLineEdit(self.s.get("last_input", "")); self.f_in.setPlaceholderText("Folder with your RAW photos")
        b_in = QPushButton("Browse…"); b_in.clicked.connect(lambda: self._browse(self.f_in, "Folder with your RAW photos"))
        self.f_out = QLineEdit(self.s.get("output_folder", ""))
        self.f_out.setPlaceholderText("empty: a new folder 'Vaanam Sorted' inside the photo folder")
        b_out = QPushButton("Browse…"); b_out.clicked.connect(lambda: self._browse(self.f_out, "Sort into"))
        self.f_sub = QCheckBox("Include subfolders"); self.f_sub.setChecked(bool(self.s.get("include_subfolders")))
        self.f_note = QLabel(""); self.f_note.setObjectName("dim"); self.f_note.setWordWrap(True)
        f = QFormLayout(); f.setRowWrapPolicy(QFormLayout.WrapLongRows)
        row_in = QHBoxLayout(); row_in.addWidget(self.f_in, 1); row_in.addWidget(b_in)
        row_out = QHBoxLayout(); row_out.addWidget(self.f_out, 1); row_out.addWidget(b_out)
        f.addRow("Photos (input)", row_in); f.addRow("Sort into (output)", row_out); f.addRow("", self.f_sub)
        v.addLayout(f); v.addWidget(self.f_note); v.addStretch(1)
        self.f_in.textChanged.connect(lambda _t: self._update_buttons())
        return w

    def _browse(self, line, title):
        d = QFileDialog.getExistingDirectory(self, title, line.text() or str(Path.home()))
        if d:
            line.setText(d)

    def _place_page(self):
        w, v = _page("Where and when were they taken?",
                     "Type the region freely - a sanctuary, park, town or district. Spelling mistakes are fine. "
                     "The species recorded there (and in the month you choose, with the months either side, so "
                     "migrants count) are preferred; the country's list is the fallback and the AI decides the rest. "
                     "The GPS in the photos is not used.")
        self.place = PlaceSearch(self.s)
        v.addWidget(self.place, 1)
        self.month = QComboBox()
        self.month.addItem("Any month / not sure", 0)
        for i, m in enumerate(MONTHS, 1):
            self.month.addItem(m, i)
        cur = int(self.s.get("trip_month") or 0)
        if not cur and not self.s.get("setup_done"):   # the very first time: this month ("Any" is kept later)
            from datetime import date
            cur = date.today().month
        self.month.setCurrentIndex(max(self.month.findData(cur), 0))
        row = QHBoxLayout(); lab = QLabel("Month of the trip"); row.addWidget(lab); row.addWidget(self.month, 1)
        v.addLayout(row)
        self.no_place = QCheckBox("I don't want a species list (the AI alone decides)")
        self.no_place.setChecked(False)
        v.addWidget(self.no_place)
        self.place.results.currentRowChanged.connect(lambda _i: self._update_buttons())
        self.no_place.toggled.connect(lambda _x: self._update_buttons())
        return w

    def _list_page(self):
        w, v = _page("Species list for the place")
        self.l_what = QLabel(""); self.l_what.setWordWrap(True); self.l_what.setTextFormat(Qt.RichText)
        self.l_go = QPushButton("Build the species list"); self.l_go.setObjectName("primary")
        self.l_go.clicked.connect(lambda: self._build_list(force=True))
        self.l_state = QLabel(""); self.l_state.setObjectName("dim"); self.l_state.setWordWrap(True)
        self.l_log = QListWidget(); self.l_log.setObjectName("setupLog")
        v.addWidget(self.l_what); v.addWidget(self.l_go, 0, Qt.AlignLeft); v.addWidget(self.l_state)
        v.addWidget(self.l_log, 1)
        self._list_built = None
        return w

    def _options_page(self, engines):
        w, v = _page("A few more choices", "These are remembered; the defaults suit most trips.")
        self.o_engine = QComboBox()
        for key, label in engines:
            self.o_engine.addItem(label, key)
        self.o_engine.setCurrentIndex(max(self.o_engine.findData(self.s.get("engine", "offline")), 0))
        self.o_files = QComboBox()
        self.o_files.addItem("Copy (originals untouched)", "copy")
        self.o_files.addItem("Move", "move")
        self.o_files.addItem("Keywords only (files stay put)", "none")
        self.o_files.setCurrentIndex(max(self.o_files.findData(self.s.get("transfer", "copy")), 0))
        self.o_xmp = QCheckBox("Write species keywords (.xmp for Lightroom)")
        self.o_xmp.setChecked(bool(self.s.get("write_xmp", True)))
        self.o_life = QCheckBox("Add sightings to my life list"); self.o_life.setChecked(bool(self.s.get("life_list")))
        self.o_tamil = QCheckBox("Show Tamil names in the app (folders stay English)")
        self.o_tamil.setChecked(bool(self.s.get("show_tamil_names", True)))
        self.o_clean = QCheckBox("Delete the downloaded comparison photos after Finalise (saves disk space)")
        self.o_clean.setChecked(bool(self.s.get("clear_review_photos", True)))
        f = QFormLayout(); f.setRowWrapPolicy(QFormLayout.WrapLongRows)
        f.addRow("Identify with", self.o_engine); f.addRow("Files", self.o_files)
        v.addLayout(f)
        for c in (self.o_xmp, self.o_life, self.o_tamil, self.o_clean):
            v.addWidget(c)
        v.addStretch(1)
        return w

    def _ready_page(self):
        w, v = _page("Ready")
        self.r_text = QLabel(""); self.r_text.setWordWrap(True); self.r_text.setTextFormat(Qt.RichText)
        v.addWidget(self.r_text)
        q = QLabel("Begin identification now? Nothing is copied or moved until you Finalise.")
        q.setWordWrap(True)
        v.addWidget(q); v.addStretch(1)
        return w

    # ------------------------------------------------------------ moving between pages
    def current(self) -> str:
        return self.names[self.stack.currentIndex()]

    def show_page(self, i):
        self.stack.setCurrentIndex(i)
        name = self.current()
        steps = {"keys": "Keys", "folders": "Photos", "place": "Where and when", "list": "Species list",
                 "options": "Options", "ready": "Ready"}
        self.crumb.setText("  ›  ".join((f"<b>{steps[n]}</b>" if n == name else steps[n]) for n in self.names))
        self.crumb.setTextFormat(Qt.RichText)
        if name == "list":
            self._enter_list()
        if name == "ready":
            self._enter_ready()
        self._update_buttons()

    def _update_buttons(self):
        name = self.current()
        self.b_back.setEnabled(self.stack.currentIndex() > 0)
        self.b_next.setText("Begin identification" if name == "ready" else "Next ▶")
        ok = True
        if name == "folders":
            ok = Path(self.f_in.text().strip()).is_dir() if self.f_in.text().strip() else False
            self.f_note.setText("" if ok else "Choose the folder that holds your RAW files.")
        elif name == "place":
            ok = self.no_place.isChecked() or self.place.chosen is not None
        self.b_next.setEnabled(ok)

    def go(self, d):
        if d > 0 and not self._commit(self.current()):
            return
        i = self.stack.currentIndex() + d
        if i >= self.stack.count():
            self.begin = True
            self._finish()
            return self.accept()
        if i >= 0:
            self.show_page(i)

    def _commit(self, name) -> bool:
        s = self.s
        if name == "keys":
            s.update(self._key_values())
            s["keys_asked"] = True
        elif name == "folders":
            s.update(last_input=self.f_in.text().strip(), output_folder=self.f_out.text().strip(),
                     include_subfolders=self.f_sub.isChecked())
        elif name == "place":
            s["trip_month"] = int(self.month.currentData() or 0)
            if self.no_place.isChecked():
                s.update(place="", region_hint="", place_point=[], place_cc="", place_country="",
                         ask_location=False)           # your choice: Identify does not ask again
            elif not self.place.store(s):
                return False
            else:
                s["ask_location"] = True
        elif name == "options":
            s.update(engine=self.o_engine.currentData() or s.get("engine", "offline"),
                     transfer=self.o_files.currentData(), write_xmp=self.o_xmp.isChecked(),
                     life_list=self.o_life.isChecked(), show_tamil_names=self.o_tamil.isChecked(),
                     clear_review_photos=self.o_clean.isChecked())
            if s["engine"] == "offline" and (s.get("gemini_api_key") or s.get("claude_api_key")) \
                    and self.o_engine.findData("hybrid") >= 0 and not s.get("setup_done"):
                s["engine"] = "hybrid"           # a cloud key given: unsure photos get a second opinion
        return True

    def _enter_list(self):
        s = self.s
        place = s.get("place") or ""
        month = int(s.get("trip_month") or 0)
        if not place:
            self.l_what.setText("No place chosen: the AI identifies on its own (no species list).")
            self.l_go.setEnabled(False)
            return
        eb = "with eBird's bird list of the district" if s.get("ebird_api_key") else \
            "birds from iNaturalist (add an eBird key for eBird's lists)"
        self.l_what.setText(f"<b>{place}</b>, {season_label(month) if month else 'any month'} - "
                            f"species recorded around it, {eb}, and its country's list as the fallback. "
                            "Built once and kept in Vaanam (refreshed weekly).")
        self.l_go.setEnabled(True)
        if self._list_built != (place, month):
            QTimer.singleShot(100, self._build_list)         # start straight away; Next works meanwhile

    def _build_list(self, force: bool = False):
        from .gui_widgets import Relay, run_bg
        from . import worldlists
        from .location import describe
        s_copy = dict(self.s)
        self._log_relay = Relay(lambda m: self.l_log.addItem(str(m)))
        log = self._log_relay.fire.emit
        key = (self.s.get("place") or "", int(self.s.get("trip_month") or 0))
        self.l_go.setEnabled(False)
        self.l_state.setText("Downloading the species lists… (you can go on - identification uses them when ready)")

        def work():
            c = worldlists.build_now(s_copy, log=log, force=force)
            keep = {k: s_copy.get(k) for k in ("place_point", "place_cc", "place_country", "place_radius_km",
                                                "recent_areas")}
            return (describe(c) if c is not None else "", keep)

        def done(res):
            text, keep = res
            self.s.update({k: v for k, v in keep.items() if v is not None})
            self._list_built = key
            self.l_go.setEnabled(True); self.l_go.setText("Build again")
            self.l_state.setText(text or "No species list could be built (no internet?) - the AI will identify "
                                         "on its own, with the country's list if it is saved.")

        def fail(m):
            self.l_go.setEnabled(True)
            self.l_state.setText(f"Could not build the list: {m}")
        run_bg(self, work, done, fail)

    def _enter_ready(self):
        s = self.s
        month = int(s.get("trip_month") or 0)
        rows = [("Photos", s.get("last_input") or "-"),
                ("Sorted into", s.get("output_folder") or "a new 'Vaanam Sorted' folder inside the photo folder"),
                ("Place", s.get("place") or "none (the AI alone)"),
                ("Month", MONTHS[month - 1] + f" (with {season_label(month)})" if month else "any"),
                ("Identify with", self.o_engine.currentText()), ("Files", self.o_files.currentText())]
        self.r_text.setText("<table cellspacing=6>" + "".join(
            f"<tr><td style='color:gray'>{a}</td><td>{b}</td></tr>" for a, b in rows) + "</table>")

    def _finish(self):
        self.s["setup_done"] = True
        self.s["setup_at_start"] = self.again.isChecked()

    def reject(self):
        self.s["setup_at_start"] = self.again.isChecked()
        super().reject()
