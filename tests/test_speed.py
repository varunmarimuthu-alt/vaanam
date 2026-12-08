# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""0.11 speed work: CPU/GPU setup, preview cache, pipelined AI batches, speed report."""
import os
import time

import pytest
from PIL import Image

from wildsort import accel, installer, previewcache
from test_sorter import FakeEngine, dest, make_sorter, shoot  # noqa: F401  (pytest fixture)


def test_cpu_workers_auto_and_override():
    assert accel.cpu_workers({"workers": 3}) == 3
    n = accel.cpu_workers({})
    assert 2 <= n <= 12


def test_shrink_only_reduces():
    big = Image.new("RGB", (4000, 3000))
    small = accel.shrink(big, 448)
    assert max(small.size) == 448 and big.size == (4000, 3000)   # original untouched
    tiny = Image.new("RGB", (300, 200))
    assert accel.shrink(tiny, 448) is tiny
    assert accel.shrink(None, 448) is None


def test_cpu_setup_when_torch_present():
    pytest.importorskip("torch")
    info = accel.setup("cpu", log=lambda m: None)
    assert info["device"] == "cpu" and info["amp"] is None
    with accel.inference(info):
        pass


def test_installer_picks_wheel_per_gpu(monkeypatch):
    monkeypatch.setattr(installer, "nvidia_compute_capability", lambda: "12.0")
    assert installer.XPU_INDEX in steps_text("intel")
    assert installer.CUDA_INDEX in steps_text("nvidia")
    assert installer.CUDA_INDEX in steps_text(True)
    t = steps_text("none")
    assert installer.XPU_INDEX not in t and installer.CUDA_INDEX not in t and installer.CUDA_OLD_INDEX not in t


def steps_text(gpu):
    return " ".join(" ".join(c) for c in installer.steps(gpu))


def test_detect_gpu_from_names(monkeypatch):
    monkeypatch.setattr(installer.shutil, "which", lambda n: None)
    monkeypatch.setattr(installer, "gpu_names", lambda: ["Intel(R) Arc(TM) Graphics"])
    assert installer.detect_gpu() == "intel"
    monkeypatch.setattr(installer, "gpu_names", lambda: ["Intel(R) Iris(R) Xe Graphics"])
    assert installer.detect_gpu() == "none"          # older Intel graphics: CPU build
    monkeypatch.setattr(installer, "gpu_names", lambda: ["NVIDIA GeForce RTX 4070"])
    assert installer.detect_gpu() == "nvidia"


# ------------------------------------------------------------------ preview cache

def _file(tmp_path, name="A.NEF"):
    p = tmp_path / name
    p.write_bytes(os.urandom(2000))
    return p


def test_cache_hit_and_invalidation(tmp_path):
    p = _file(tmp_path)
    assert previewcache.get(p) is None
    previewcache.put(p, Image.new("RGB", (4000, 3000), "green"), (6000, 4000))
    img, full = previewcache.get(p)
    assert full == (6000, 4000) and max(img.size) == previewcache.SIZE
    later = time.time() + 30
    os.utime(p, (later, later))                    # edited / replaced file -> stale entry ignored
    assert previewcache.get(p) is None


def test_cache_disabled(tmp_path):
    p = _file(tmp_path)
    previewcache.configure({"preview_cache": False})
    try:
        previewcache.put(p, Image.new("RGB", (100, 100)), (100, 100))
        assert previewcache.get(p) is None
    finally:
        previewcache.configure({})


def test_cache_prune_keeps_newest(tmp_path):
    rng = __import__("numpy").random.default_rng(1)
    paths = []
    for i in range(4):
        p = _file(tmp_path, f"F{i}.NEF")
        noisy = Image.fromarray((rng.random((1200, 1600, 3)) * 255).astype("uint8"))
        previewcache.put(p, noisy, (1600, 1200))
        paths.append(p)
        time.sleep(0.02)
    total = previewcache.size_bytes()
    assert previewcache.prune(limit_gb=(total * 2) / 2**30, mode="reset") == 0   # under the limit: kept
    removed = previewcache.prune(limit_gb=(total * 0.6) / 2**30, mode="oldest")
    assert removed >= 1 and previewcache.size_bytes() <= total * 0.6
    assert previewcache.get(paths[-1]) is not None
    previewcache.clear()
    assert previewcache.size_bytes() == 0


def test_cache_reset_when_full(tmp_path):
    p = _file(tmp_path)
    previewcache.put(p, Image.new("RGB", (2000, 1500), "red"), (2000, 1500))
    previewcache.put_meta(p, None, None, "")
    previewcache.configure({"preview_cache_gb": 1e-9})          # default mode: reset when the limit is passed
    try:
        assert previewcache.prune() == 2 and previewcache.size_bytes() == 0
        assert previewcache.get(p) is None
    finally:
        previewcache.configure({})


def test_meta_roundtrip(tmp_path):
    from datetime import datetime
    p = _file(tmp_path)
    previewcache.put_meta(p, datetime(2026, 1, 2, 3, 4, 5), (11.0, 76.9), "exif")
    assert previewcache.get_meta(p) == (datetime(2026, 1, 2, 3, 4, 5), (11.0, 76.9), "exif")
    q = _file(tmp_path, "B.NEF")
    previewcache.put_meta(q, None, None, "")
    assert previewcache.get_meta(q) == (None, None, "")


# ------------------------------------------------------------------ sorter pipeline

def test_pipelined_batches_give_same_result(shoot):
    one = make_sorter(burst_keyframes=False, batch_size=0).plan(shoot)
    two = make_sorter(burst_keyframes=False, batch_size=2).plan(shoot)   # many small batches, overlapped
    assert [(i.raw.path.name, i.decision.folder) for i in one.items] == \
           [(i.raw.path.name, i.decision.folder) for i in two.items]
    assert len({j.key for j in FakeEngine.calls}) == len(one.items) - 1   # every readable photo identified


def test_speed_report_names_a_bottleneck(shoot):
    s = make_sorter(burst_keyframes=False)
    plan = s.plan(shoot)
    sp = plan.speed
    assert sp["per_photo"] >= 0 and sp["workers"] >= 1 and sp["text"].startswith("Speed:")
    assert "species AI" in sp["busy"] or "RAW previews" in sp["busy"]
    s.timing.clear()
    s.timing.update({"focus check": 9.0, "species AI": 1.0})
    rep = s._speed_report(10, 10.0)
    assert rep["bottleneck"] == "focus check" and "focus check" in rep["tip"]
