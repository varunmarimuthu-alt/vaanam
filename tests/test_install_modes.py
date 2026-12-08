# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Online-only vs full installation (0.10)."""
from pathlib import Path

from wildsort import capabilities, installer, settings


def test_install_mode_file(tmp_path, monkeypatch):
    monkeypatch.setattr(capabilities, "USER_DIR", tmp_path)
    monkeypatch.setattr(capabilities, "offline_available", lambda: False)
    assert capabilities.install_mode() == "online"            # unknown + nothing installed
    capabilities.set_install_mode("full")                    # 0.12 and earlier
    assert capabilities.install_mode() == "hybrid"
    capabilities.set_install_mode("offline")
    assert capabilities.install_mode() == "offline" and not capabilities.cloud_allowed()
    (tmp_path / "install_mode.txt").write_text("online \r\n")   # as written by setup.bat
    assert capabilities.install_mode() == "online"


def test_cloud_provider_choice():
    d = dict(settings.DEFAULTS)
    assert capabilities.cloud_provider(d) == ""
    assert capabilities.cloud_provider(dict(d, claude_api_key="k")) == "claude"
    assert capabilities.cloud_provider(dict(d, claude_api_key="k", gemini_api_key="g")) == "gemini"
    assert capabilities.cloud_provider(dict(d, hybrid_cloud="claude", claude_api_key="k", gemini_api_key="g")) == "claude"


def test_in_app_offline_install(tmp_path, monkeypatch):
    monkeypatch.setattr(capabilities, "USER_DIR", tmp_path)
    monkeypatch.setattr(installer, "set_install_mode", capabilities.set_install_mode)
    calls, log = [], []
    ok = installer.install_offline(log=log.append, runner=lambda cmd, lg: calls.append(cmd) or 0)
    assert ok and capabilities.install_mode() == "hybrid"
    assert "torch" in calls[0] and calls[1][-1].endswith("requirements-offline.txt")
    calls.clear()
    (tmp_path / "install_mode.txt").write_text("online")
    assert not installer.install_offline(log=log.append, runner=lambda cmd, lg: calls.append(cmd) or 1)
    assert len(calls) == 1 and capabilities.install_mode() == "online"   # a failed step stops, mode unchanged


def test_gpu_index_choice(monkeypatch):
    import sys
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(installer, "nvidia_compute_capability", lambda: "8.9")
    assert installer.CUDA_INDEX in installer.steps(gpu=True)[0]
    assert installer.CPU_INDEX in installer.steps(gpu=False)[0]


def test_package_lists_split_cleanly():
    root = Path(__file__).resolve().parent.parent
    core = (root / "requirements-core.txt").read_text()
    offline = (root / "requirements-offline.txt").read_text()
    assert "rawpy" in core and "PySide6" in core and "pybioclip" not in core and "torch" not in core
    assert "pybioclip" in offline and "megadetector" in offline
    full = (root / "requirements.txt").read_text()
    assert "-r requirements-core.txt" in full and "-r requirements-offline.txt" in full


def test_offline_only_never_uses_the_cloud(tmp_path, monkeypatch):
    monkeypatch.setattr(capabilities, "USER_DIR", tmp_path)
    keys = dict(settings.DEFAULTS, gemini_api_key="g", claude_api_key="c")
    capabilities.set_install_mode("offline")
    assert capabilities.cloud_provider(keys) == ""
    capabilities.set_install_mode("hybrid")
    assert capabilities.cloud_provider(keys) == "gemini"


def test_setup_bat_python_snippets_survive_delayed_expansion():
    """setup.bat runs with EnableDelayedExpansion: an exclamation mark inside a python -c snippet is
    silently removed by cmd.exe (0.13-0.15.0 bug: 'm!=' became 'm=' and the packages were skipped)."""
    root = Path(__file__).resolve().parent.parent
    text = (root / "setup.bat").read_text(encoding="utf-8")
    assert "EnableDelayedExpansion" in text
    for line in text.splitlines():
        if ' -c "' in line:
            assert "!" not in line, line
            code = line.split(' -c "', 1)[1].split('"', 1)[0]
            compile(code.replace("%%", "%"), "<setup.bat>", "exec")     # valid Python after cmd's treatment
    assert "import torch, bioclip" in text and "ERROR: Vaanam's packages" in text


def test_setup_bat_desktop_shortcut_paths_are_bracketed():
    """0.19.2 and earlier: in PowerShell a comma binds tighter than +, so
    @(Desktop+'\\Vaanam.lnk', $sm+'\\Vaanam.lnk') ran the two paths together and no shortcut was made."""
    text = (Path(__file__).resolve().parents[1] / "setup.bat").read_text(encoding="utf-8")
    assert "set \"DESK=([Environment]::GetFolderPath('Desktop')+'\\Vaanam.lnk'),\"" in text
    assert "foreach($p in @(%DESK% ($sm+'\\Vaanam.lnk')))" in text
