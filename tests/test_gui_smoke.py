# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""The whole app window, driven end to end with a stand-in Qt (no display or PySide6 needed)."""
import os
import pathlib
import subprocess
import sys


def test_main_window_session(tmp_path):
    here = pathlib.Path(__file__).parent
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(here / "qtstub"), str(here.parent)]),
               WILDSORT_USER_DIR=str(tmp_path / "user_data"))
    r = subprocess.run([sys.executable, str(here / "gui_smoke_flow.py")], env=env, capture_output=True,
                       text=True, timeout=120)
    assert "GUI SMOKE OK" in r.stdout, r.stdout[-2000:] + r.stderr[-3000:]
