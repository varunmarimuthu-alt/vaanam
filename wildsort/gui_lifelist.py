# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Life List window and the eBird export (asks for bird numbers per checklist)."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QDate, QUrl, Qt
from PySide6.QtGui import QColor, QDesktopServices, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
    QVBoxLayout,
)

from . import gui_theme as _T
from .lifelist import EBIRD_HELP, EBIRD_SUBMIT, LifeList, fill_regions, write_ebird_files

GROUPS = [("", "All groups"), ("bird", "Birds"), ("mammal", "Mammals"), ("reptile", "Reptiles"),
          ("amphibian", "Amphibians")]


def _open_folder(path: str):
    target = path if os.path.isdir(path) else os.path.dirname(path)
    if not os.path.isdir(target):
        return
    if sys.platform.startswith("win"):
        os.startfile(target)  # noqa
    elif sys.platform == "darwin":
        subprocess.Popen(["open", target])
    else:
        subprocess.Popen(["xdg-open", target])


class LifeListDialog(QDialog):
    def __init__(self, s: dict, parent=None):
        super().__init__(parent)
        self.s = s
        self.setWindowTitle("Life List")
        self.resize(1100, 680)
        self.ll = LifeList()
        v = QVBoxLayout(self); v.setContentsMargins(18, 14, 18, 14); v.setSpacing(8)
        self.head = QLabel(""); self.head.setObjectName("species")
        self.sub = QLabel(""); self.sub.setObjectName("dim"); self.sub.setWordWrap(True)
        v.addWidget(self.head); v.addWidget(self.sub)
        top = QHBoxLayout()
        self.group = QComboBox()
        for key, label in GROUPS:
            self.group.addItem(label, key)
        self.year = QComboBox(); self.year.addItem("All years", "")
        for y in self.ll.years():
            self.year.addItem(y, y)
        self.year.setToolTip("Year list: only the species photographed in that year")
        self.trip = QComboBox(); self.trip.addItem("All trips", "")
        for run, label in self.ll.trips():
            self.trip.addItem(label, run)
        self.trip.setToolTip("Trip list: the species of one sorted shoot")
        self.trip.setMinimumContentsLength(18)
        self.trip.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.search = QLineEdit(); self.search.setPlaceholderText("search species (English / Tamil) or place…")
        for c in (self.group, self.year, self.trip):
            c.currentIndexChanged.connect(self._fill)
        self.search.textChanged.connect(self._fill)
        top.addWidget(self.group); top.addWidget(self.year); top.addWidget(self.trip, 1)
        top.addWidget(self.search, 1)
        v.addLayout(top)
        self.table = QTableWidget(0, 9)
        self.table.setHorizontalHeaderLabels(["#", "Common name", "Tamil", "Scientific name", "Group", "First seen",
                                              "Where first", "Days seen", "Photos"])
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(1, QHeaderView.Stretch); hh.setSectionResizeMode(6, QHeaderView.Stretch)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.doubleClicked.connect(lambda _i: self._open_selected())
        v.addWidget(self.table, 1)
        bb = QHBoxLayout()
        b_open = QPushButton("Open photos folder"); b_open.clicked.connect(self._open_selected)
        b_csv = QPushButton("Save list (CSV)…"); b_csv.clicked.connect(self._save_csv)
        b_map = QPushButton("Map of sightings")
        b_map.setToolTip("Open a map of the places in this list in your browser")
        b_map.clicked.connect(self._map)
        b_eb = QPushButton("Export to eBird…"); b_eb.setObjectName("primary"); b_eb.clicked.connect(self._ebird)
        b_close = QPushButton("Close"); b_close.clicked.connect(self.accept)
        for b in (b_open, b_csv, b_map):
            bb.addWidget(b)
        bb.addStretch(1); bb.addWidget(b_eb); bb.addWidget(b_close)
        v.addLayout(bb)
        self._fill()

    def _tamil(self, sci: str) -> str:
        if not sci or not self.s.get("show_tamil_names", True):
            return ""
        try:
            from .tamil import shared
            return shared().get(sci)
        except Exception:
            return ""

    def _filters(self):
        return self.group.currentData() or "", self.year.currentData() or "", self.trip.currentData() or ""

    def _fill(self):
        group, year, run = self._filters()
        rows = self.ll.species(group, year, run)
        t = (self.search.text() or "").lower().strip()
        if t:
            rows = [r for r in rows if t in r["common"].lower() or t in r["scientific"].lower()
                    or t in self._tamil(r["scientific"]).lower() or any(t in p.lower() for p in r["places"])]
        self._rows = rows
        c = self.ll.counts(year, run)
        total = sum(c.values())
        scope = f" in {year}" if year and not run else (" on this trip" if run else "")
        self.head.setText(f"{total} species photographed{scope}" if total else
                          ("Your life list is empty" if not self.ll.sightings else "No species match"))
        parts = [f"{c[k]} {label.lower()}" for k, label in GROUPS[1:] if c.get(k)]
        if total:
            self.sub.setText(" · ".join(parts) + f"  ·  {len(self.ll.sightings)} photos recorded")
        else:
            self.sub.setText("Turn on Output > 'Add sightings to my life list', then sort a shoot. Every species "
                             "you photograph is recorded with its date and place.")
        self.table.setRowCount(len(rows))
        for i, r in enumerate(rows):
            vals = [str(i + 1), r["common"], self._tamil(r["scientific"]), r["scientific"], r["category"],
                    r["first"], r["first_place"], str(r["days"]), str(r["photos"])]
            for col, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if col == 3:
                    f = QFont(it.font()); f.setItalic(True); it.setFont(f)
                self.table.setItem(i, col, it)
        self.table.resizeColumnToContents(0)

    def _open_selected(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if rows and rows[0] < len(self._rows):
            _open_folder(self._rows[rows[0]]["photo"])

    def _map(self):
        import tempfile
        group, year, run = self._filters()
        if not self.ll.map_points(group, year, run):
            QMessageBox.information(self, "Map", "None of these sightings has a location yet. Vaanam records the "
                                                 "place you choose under Location (checked on iNaturalist) when "
                                                 "you sort a shoot.")
            return
        path = self.ll.write_map(Path(tempfile.gettempdir()) / "Vaanam sightings map.html", group, year, run)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    def _save_csv(self):
        f, _ = QFileDialog.getSaveFileName(self, "Save life list", str(Path.home() / "Vaanam life list.csv"),
                                           "CSV (*.csv)")
        if f:
            self.ll.export_csv(Path(f))
            QMessageBox.information(self, "Life list", f"Saved:\n{f}")

    def _ebird(self):
        EBirdExportDialog(self.ll, self.s, self).exec()
        self._fill()


class EBirdExportDialog(QDialog):
    """Bird sightings grouped into eBird checklists (one per date and place). You enter how many of each
    bird you saw (0 = present, not counted -> 'X'), then Vaanam writes the eBird import file."""

    def __init__(self, ll: LifeList, s: dict, parent=None):
        super().__init__(parent)
        self.ll, self.s = ll, s
        self.setWindowTitle("Export to eBird")
        self.resize(980, 700)
        v = QVBoxLayout(self); v.setContentsMargins(18, 14, 18, 14); v.setSpacing(8)
        intro = QLabel("Your bird sightings, grouped into one eBird checklist per date and place. Enter <b>how many</b> "
                       "of each bird you saw (leave 0 for 'present, not counted' = X). You can rename each place. "
                       "Vaanam then writes an <b>eBird Record Format</b> file that you upload at eBird › Submit "
                       "› Import Data. Checklists are 'Incidental' (photography, not a complete count).")
        intro.setWordWrap(True); intro.setObjectName("dim")
        v.addWidget(intro)
        f = QHBoxLayout()
        self.only_new = QCheckBox("Only sightings not exported before"); self.only_new.setChecked(True)
        self.d_from = QDateEdit(); self.d_to = QDateEdit()
        for d in (self.d_from, self.d_to):
            d.setCalendarPopup(True); d.setDisplayFormat("dd MMM yyyy")
        self.d_from.setDate(QDate(2000, 1, 1)); self.d_to.setDate(QDate.currentDate())
        b_load = QPushButton("Refresh"); b_load.clicked.connect(self._load)
        f.addWidget(self.only_new); f.addSpacing(12); f.addWidget(QLabel("From")); f.addWidget(self.d_from)
        f.addWidget(QLabel("to")); f.addWidget(self.d_to); f.addWidget(b_load); f.addStretch(1)
        v.addLayout(f)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Checklist / bird", "Scientific name", "Photos", "How many (0 = X)"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        v.addWidget(self.table, 1)
        self.info = QLabel(""); self.info.setObjectName("dim"); self.info.setWordWrap(True)
        v.addWidget(self.info)
        bb = QDialogButtonBox()
        self.b_write = bb.addButton("Write eBird file…", QDialogButtonBox.AcceptRole)
        self.b_write.setObjectName("primary")
        b_help = bb.addButton("How to import", QDialogButtonBox.HelpRole)
        bb.addButton("Close", QDialogButtonBox.RejectRole)
        bb.accepted.connect(self._write)
        bb.rejected.connect(self.reject)
        b_help.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(EBIRD_HELP)))
        v.addWidget(bb)
        self.only_new.toggled.connect(lambda _x: self._load())
        self._load()

    def _load(self):
        self.checklists = self.ll.ebird_checklists(
            self.only_new.isChecked(), self.d_from.date().toString("yyyy-MM-dd"), self.d_to.date().toString("yyyy-MM-dd"))
        self._rowmap = []          # row -> ("place", checklist) | ("count", species row)
        n_rows = sum(1 + len(c["species"]) for c in self.checklists)
        self.table.setRowCount(n_rows)
        r = 0
        for c in self.checklists:
            y, m, d = c["date"].split("-")
            head = QTableWidgetItem(c["place"])
            head.setToolTip("Double-click to rename this place (as it will appear in eBird)")
            f = QFont(head.font()); f.setBold(True); head.setFont(f)
            head.setBackground(QColor(_T.PANEL_2))
            self.table.setItem(r, 0, head)
            when = QTableWidgetItem(f"{d}/{m}/{y}  {c['time']}" + (f"   GPS {c['lat']:.4f}, {c['lon']:.4f}"
                                                                  if c["lat"] is not None else "   (no GPS)"))
            when.setFlags(when.flags() & ~Qt.ItemIsEditable)
            when.setBackground(QColor(_T.PANEL_2))
            self.table.setItem(r, 1, when)
            self.table.setSpan(r, 1, 1, 3)
            self._rowmap.append(("place", c))
            r += 1
            for sp in c["species"]:
                for col, val in enumerate(["      " + sp["common"], sp["scientific"], str(sp["photos"])]):
                    it = QTableWidgetItem(val)
                    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                    self.table.setItem(r, col, it)
                box = QSpinBox(); box.setRange(0, 100000); box.setValue(int(sp.get("count") or 0))
                box.setSpecialValueText("X")
                self.table.setCellWidget(r, 3, box)
                self._rowmap.append(("count", sp))
                r += 1
        birds = sum(len(c["species"]) for c in self.checklists)
        self.info.setText(f"{len(self.checklists)} checklists, {birds} bird records." if self.checklists else
                          "Nothing to export - no bird sightings match (or all were exported already).")
        self.b_write.setEnabled(bool(self.checklists))

    def _collect(self):
        for r, (kind, obj) in enumerate(self._rowmap):
            if kind == "place":
                cell = self.table.item(r, 0)
                obj["place"] = (cell.text() if cell is not None else obj["place"]).strip() or obj["place"]
            else:
                box = self.table.cellWidget(r, 3)
                obj["count"] = box.value() if box is not None else 0

    def _write(self):
        self._collect()
        folder = QFileDialog.getExistingDirectory(self, "Folder for the eBird import file", str(Path.home()))
        if not folder:
            return
        fill_regions(self.checklists, self.s.get("ebird_api_key", ""))
        files = write_ebird_files(self.checklists, Path(folder))
        self.ll.mark_exported(self.checklists)
        names = "\n".join(str(f) for f in files)
        msg = (f"Written:\n{names}\n\nNext, in your browser: eBird › Submit › Import Data › "
               f"'eBird Record Format (Extended)' › choose the file. eBird shows a preview where you can fix "
               f"names and map places before anything is submitted.\n\nOpen eBird now?")
        if QMessageBox.question(self, "eBird file ready", msg) == QMessageBox.Yes:
            QDesktopServices.openUrl(QUrl(EBIRD_SUBMIT))
        _open_folder(folder)
        self.accept()
