# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""0.17: adapting to the PC - GPU test run and fallback, light mode on slow PCs, CUDA build per card."""
import types

import pytest

from wildsort import accel, installer


class FakeCuda:
    def __init__(self, ok=True, works=True):
        self.ok, self.works = ok, works

    def is_available(self):
        return self.ok

    def get_device_properties(self, i):
        return types.SimpleNamespace(name="Old Card", total_memory=4 * 2**30)

    def empty_cache(self):
        pass


def fake_torch(cuda_ok=True, cuda_works=True):
    t = types.SimpleNamespace()
    t.cuda = FakeCuda(cuda_ok, cuda_works)
    t.backends = types.SimpleNamespace(cudnn=types.SimpleNamespace(), cuda=types.SimpleNamespace(
        matmul=types.SimpleNamespace()), mps=types.SimpleNamespace(is_available=lambda: False))
    t.float16 = "fp16"
    t.threads = 0

    class X:
        def __matmul__(self, o):
            if not cuda_works:
                raise RuntimeError("CUDA error: no kernel image is available for execution on the device")
            return self

        def sum(self):
            return self

        def item(self):
            return 1.0

    t.randn = lambda *a, **k: X()
    t.set_num_threads = lambda n: setattr(t, "threads", n)
    t.get_num_threads = lambda: t.threads
    t.set_float32_matmul_precision = lambda p: None
    return t


def test_gpu_that_fails_its_test_run_is_not_used(monkeypatch):
    import sys
    t = fake_torch(cuda_ok=True, cuda_works=False)
    monkeypatch.setitem(sys.modules, "torch", t)
    msgs = []
    info = accel.setup("auto", "auto", msgs.append)
    assert info["device"] == "cpu" and info["amp"] is None
    assert any("cannot run the AI" in m for m in msgs)
    assert t.cuda.is_available() is False            # MegaDetector / BioCLIP now see no GPU either


def test_working_gpu_is_used(monkeypatch):
    import sys
    monkeypatch.setitem(sys.modules, "torch", fake_torch(cuda_ok=True, cuda_works=True))
    info = accel.setup("auto", "auto", lambda m: None)
    assert info["device"] == "cuda" and info["batch"] == 16 and info["amp"] == "fp16"


def test_light_mode_only_on_slow_pcs(monkeypatch):
    monkeypatch.setattr(accel.os, "cpu_count", lambda: 4)
    monkeypatch.setattr(accel, "ram_gb", lambda: 8.0)
    s, why = accel.apply_light_mode({"keyframes_per_burst": 2}, device="cpu")
    assert why and s["keyframes_per_burst"] == 1 and s["md_image_size"] == 640 and s["preview_max_size"] == 1536
    assert accel.apply_light_mode({}, device="cuda")[1] == ""             # a graphics card: full quality
    assert accel.apply_light_mode({"performance_mode": "full"}, device="cpu")[1] == ""
    monkeypatch.setattr(accel.os, "cpu_count", lambda: 16)
    monkeypatch.setattr(accel, "ram_gb", lambda: 32.0)
    assert accel.apply_light_mode({}, device="cpu")[1] == ""              # fast processor: full quality
    s, why = accel.apply_light_mode({"performance_mode": "light", "md_image_size": 960}, device="cuda")
    assert why and s["md_image_size"] == 960                              # an explicit choice is kept


def test_ram_is_known():
    assert accel.ram_gb() > 0


def test_offline_engine_adapts_instead_of_failing(monkeypatch):
    from wildsort.engines import offline
    eng = offline.OfflineEngine.__new__(offline.OfflineEngine)
    eng.settings, eng.log = {}, (lambda m: None)
    eng.acc, eng.device, eng.batch = {"device": "cuda", "amp": "fp16", "name": "GPU"}, "cuda", 32
    calls = []

    def run(scenes, crops):
        calls.append((eng.batch, eng.acc.get("amp"), eng.device))
        if len(calls) == 1:
            raise RuntimeError("CUDA out of memory. Tried to allocate 2 GiB")
        if len(calls) == 2:
            raise RuntimeError("expected scalar type Half")
        if len(calls) == 3:
            raise RuntimeError("CUDA error: an illegal memory access was encountered")
        return ["scene"], ["species"]
    eng._run_models = run
    eng._to_cpu = lambda e: (setattr(eng, "device", "cpu"), setattr(eng, "batch", 8))
    assert eng._infer([1], [2]) == (["scene"], ["species"])
    assert calls == [(32, "fp16", "cuda"), (16, "fp16", "cuda"), (16, None, "cuda"), (8, None, "cpu")]


@pytest.mark.parametrize("cap,index", [("12.0", installer.CUDA_INDEX), ("8.6", installer.CUDA_INDEX),
                                       ("6.1", installer.CUDA_OLD_INDEX), ("", installer.CUDA_OLD_INDEX)])
def test_cuda_build_follows_the_card(monkeypatch, cap, index):
    import sys
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(installer, "nvidia_compute_capability", lambda: cap)
    assert index in installer.steps("nvidia")[0]
