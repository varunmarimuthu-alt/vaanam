# Contributing to Vaanam

Thank you for helping! Vaanam is free software under the **GNU GPL v3 or later** (see LICENSE); by sending a
change you agree that it is shared under the same licence.

## Reporting a problem

Use **About › Report a problem** in the app (it adds the version and the end of today's error log), or open
an issue with the *Problem report* form. Wrong species? Say what it really was - and the place and month.
Never paste API keys.

## Changing the code

* Python 3.12, PySide6 (Qt). The app is in `wildsort/`; the Windows installer (Go) in `setup-exe/`.
* Run the tests: `pip install -r requirements.txt pytest` then `python -m pytest -q`. `tests/qtstub/` stands in
  for Qt; with PySide6 installed, `tests/gui_real_qt.py` also runs the window offscreen and saves screenshots.
* Work on a branch and open a pull request. CI runs the tests on Windows and Linux with the real Qt and
  publishes screenshots (branches `screenshots-windows` / `screenshots-linux`) - look at them for clipped
  text or layout problems.
* Start every new source file with the licence line used in the others:
  `Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later`
  (a test checks it).
* Add a line for users to the top section of CHANGELOG.md: what changed for them, in plain words.

## Rules Vaanam keeps

* Original photos are **copied, never moved** unless the user chooses Move; nothing is touched before Finalise.
* JPEGs are never shown or sorted (only used for the cloud check).
* The place typed in the setup is used, not the GPS in photos. Species lists are a hint, never a wall.
* Tamil names (Tamil script) appear in the app only, never in folder names.
* No text clipping; panels resizable; the mouse wheel never changes a dropdown.
* No web browser engine inside the app.

## Releases

The maintainer bumps `VERSION`, merges, and runs *Actions › Release*: it builds, signs and publishes the
installer. Signing keys exist only as GitHub secrets - never commit keys.
