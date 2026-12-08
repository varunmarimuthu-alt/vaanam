# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""The window with the real PySide6 (offscreen) - runs where PySide6 is installed (the GitHub workflow)."""
import importlib.util
import os
import pathlib
import subprocess
import sys

import pytest


@pytest.mark.skipif(importlib.util.find_spec("PySide6") is None or
                    pathlib.Path(importlib.util.find_spec("PySide6").origin or "").parent.parent.name == "qtstub",
                    reason="PySide6 not installed")
def test_main_window_with_real_qt(tmp_path):
    here = pathlib.Path(__file__).parent
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", WILDSORT_USER_DIR=str(tmp_path / "user_data"),
               VAANAM_SCREENSHOTS=os.environ.get("VAANAM_SCREENSHOTS", str(tmp_path / "screens")))
    env.pop("PYTHONPATH", None)
    r = subprocess.run([sys.executable, str(here / "gui_real_qt.py")], env=env, capture_output=True, text=True,
                       timeout=600)
    assert "REAL QT OK" in r.stdout, r.stdout[-3000:] + r.stderr[-6000:]
    print("\n".join(x for x in r.stdout.splitlines() if x.startswith("CLIPPED")))
