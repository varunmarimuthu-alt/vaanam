# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""MegaDetector loading under PyTorch 2.6+ (0.17.1: 'Only one of TORCH_FORCE_WEIGHTS_ONLY_LOAD or
TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD should be set')."""
import os
import sys
import types

from wildsort import detector


def fake_torch(seen):
    t = types.ModuleType("torch")

    def load(*args, **kwargs):
        both = all(os.environ.get(k) for k in detector._trusted_torch_load.FORCE)
        if both:
            raise RuntimeError("Only one of TORCH_FORCE_WEIGHTS_ONLY_LOAD or TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD")
        if os.environ.get("TORCH_FORCE_WEIGHTS_ONLY_LOAD"):
            kwargs["weights_only"] = True
        seen.append(kwargs.get("weights_only"))
        return "model"
    t.load = load
    return t


def test_classic_load_without_conflicting_switches(monkeypatch):
    seen = []
    t = fake_torch(seen)
    monkeypatch.setitem(sys.modules, "torch", t)
    monkeypatch.setenv("TORCH_FORCE_WEIGHTS_ONLY_LOAD", "1")      # set by newer MegaDetector versions
    monkeypatch.delenv("TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD", raising=False)
    with detector._trusted_torch_load():
        assert t.load("md_v5a.pt", map_location="cpu", weights_only=False, pickle_module=None) == "model"
        assert t.load("md_v5a.pt") == "model"
        assert "TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD" not in os.environ
    assert seen == [False, False]
    assert os.environ["TORCH_FORCE_WEIGHTS_ONLY_LOAD"] == "1"      # put back afterwards
    assert t.load("other.pt") == "model" and seen[-1] is True      # outside MegaDetector: untouched
