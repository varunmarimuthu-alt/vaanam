# Vaanam (c) 2026 Varun Marimuthu - free for personal, non-commercial use (PolyForm Noncommercial 1.0.0, see LICENSE).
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
