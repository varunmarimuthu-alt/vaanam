# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Stand-ins used inside the worker process in tests (imported by engine_host via Job.factories)."""
import json
import os
from datetime import timedelta
from pathlib import Path


def _patch_rawfiles():
    import test_sorter as T
    from wildsort import rawfiles
    times = json.loads(Path(os.environ["VAANAM_TEST_TIMES"]).read_text())

    def preview(path, size=2048):
        if "corrupt" in Path(path).name:
            raise OSError("bad file")
        img = T.textured("soft" not in Path(path).name, seed=sum(map(ord, Path(path).name)) % 1000)
        img.info["token"] = T.token(Path(path))
        return img
    rawfiles.load_preview = preview
    rawfiles.quick_thumb = lambda p, size=640: preview(p)
    rawfiles.load_region = lambda p, box, target=768, fallback=None: preview(p)
    rawfiles.read_metadata = lambda p: (T.T0 + timedelta(seconds=times[Path(p).name])
                                        if times.get(Path(p).name) is not None else None, None, "exif")
    return T


def make():
    T = _patch_rawfiles()
    return dict(engine_factory=lambda n, s, log: T.FakeEngine(s, log), detector_factory=T.FakeDetector,
                location_factory=T.FakeLocations)


def crash():
    """The worker dies hard in the middle of the job (like a graphics-driver crash)."""
    T = _patch_rawfiles()

    class Boom(T.FakeEngine):
        def predict(self, *a, **k):
            os._exit(3)
    return dict(engine_factory=lambda n, s, log: Boom(s, log), detector_factory=T.FakeDetector,
                location_factory=T.FakeLocations)
