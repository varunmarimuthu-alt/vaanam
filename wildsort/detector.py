# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""MegaDetector: finds animals, people and vehicles and returns their boxes.

Used to (1) crop the subject so a small, distant bird is identified from a close-up,
(2) catch people/vehicles, (3) stop a frame with an animal in it being filed as
"landscape", and (4) give the focus check the subject area to measure.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

from .settings import USER_DIR

CATEGORY = {"1": "animal", "2": "person", "3": "vehicle"}


@dataclass
class Box:
    kind: str                 # animal | person | vehicle
    conf: float
    x0: float                 # normalised 0..1, in the displayed (rotated) image
    y0: float
    x1: float
    y1: float

    @property
    def area(self) -> float:
        return max(0.0, self.x1 - self.x0) * max(0.0, self.y1 - self.y0)

    def padded(self, pad: float = 0.2, square: bool = True, aspect: float = 1.0):
        """Box grown by `pad` of its size on each side, clipped to the frame.

        aspect = image width / height, so 'square' means square in pixels."""
        w, h = self.x1 - self.x0, self.y1 - self.y0
        cx, cy = (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2
        w, h = w * (1 + 2 * pad), h * (1 + 2 * pad)
        if square:
            side_px = max(w * aspect, h)
            w, h = side_px / aspect, side_px
        x0, x1 = cx - w / 2, cx + w / 2
        y0, y1 = cy - h / 2, cy + h / 2
        # shift back inside the frame rather than just clipping
        if x0 < 0: x1, x0 = x1 - x0, 0.0
        if y0 < 0: y1, y0 = y1 - y0, 0.0
        if x1 > 1: x0, x1 = x0 - (x1 - 1), 1.0
        if y1 > 1: y0, y1 = y0 - (y1 - 1), 1.0
        return (max(0.0, x0), max(0.0, y0), min(1.0, x1), min(1.0, y1))


def main_subject(boxes: list[Box], threshold: float) -> Box | None:
    """The most prominent confident animal: confidence weighted by size."""
    animals = [b for b in boxes if b.kind == "animal" and b.conf >= threshold]
    if not animals:
        return None
    return max(animals, key=lambda b: b.conf * (b.area ** 0.5))


class Detector:
    """MegaDetector. Two backends:
    * 'MDV5A' / 'MDV5B' / 'MDV1000-redwood' (default MDV5A) via the `megadetector` package - documented API;
    * 'MDV6' or 'MDV6-<version>' via Microsoft's PytorchWildlife package (optional: setup.bat --md6)."""

    def __init__(self, settings: dict, log=print):
        os.environ.setdefault("TORCH_HOME", str(USER_DIR / "models" / "torch"))
        model = (settings.get("md_model") or "MDV5A").strip()
        self.min_conf = 0.1
        self.v6 = model.upper().startswith("MDV6")
        size = int(settings.get("md_image_size", 0) or 0)
        if not size:
            try:
                import torch
                size = 1280 if torch.cuda.is_available() else 960   # smaller input = ~1.8x faster on CPU
            except ImportError:
                size = 960
        self.size = size
        log(f"Loading MegaDetector ({model})...")
        cwd = os.getcwd()
        models = USER_DIR / "models" / "megadetector"
        models.mkdir(parents=True, exist_ok=True)
        try:  # some versions download weights to the working folder: keep them in user_data
            os.chdir(models)
            if self.v6:
                self.model = self._load_v6(model, settings)
            else:
                try:
                    from megadetector.detection import run_detector
                except ImportError as e:
                    raise RuntimeError("MegaDetector is not installed. Run setup.bat again.") from e
                with _trusted_torch_load():
                    self.model = run_detector.load_detector(model)
        finally:
            os.chdir(cwd)

    @staticmethod
    def _load_v6(model: str, settings: dict):
        try:
            from PytorchWildlife.models import detection as pw_detection
        except ImportError as e:
            raise RuntimeError("MegaDetector V6 needs PytorchWildlife: run  setup.bat --md6") from e
        device = settings.get("device", "auto")
        if device == "auto":
            try:
                import torch
                device = "cuda" if torch.cuda.is_available() else "cpu"
            except ImportError:
                device = "cpu"
        version = model.split("-", 1)[1] if "-" in model else None
        kwargs = {"device": device, "pretrained": True}
        if version:
            kwargs["version"] = f"MDV6-{version}" if not version.upper().startswith("MDV6") else version
        try:
            return pw_detection.MegaDetectorV6(**kwargs)
        except TypeError:   # older/newer signature: fall back to the documented no-argument form
            return pw_detection.MegaDetectorV6()

    def detect(self, img) -> list[Box]:
        from .accel import shrink
        img = shrink(img, self.size)            # MegaDetector resizes to this anyway; boxes are relative
        if self.v6:
            return self._detect_v6(img)
        try:
            result = self.model.generate_detections_one_image(img, "image", detection_threshold=self.min_conf,
                                                              image_size=self.size)
        except TypeError:   # older megadetector versions
            result = self.model.generate_detections_one_image(img)
        boxes = []
        for d in result.get("detections") or []:
            conf = float(d.get("conf", 0))
            if conf < self.min_conf:
                continue
            x, y, w, h = d["bbox"]  # normalised [x_min, y_min, width, height]
            boxes.append(Box(CATEGORY.get(str(d.get("category")), "animal"), conf, x, y, x + w, y + h))
        return boxes

    def _detect_v6(self, img) -> list[Box]:
        """single_image_detection(path) is the documented call; its result is read defensively."""
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as tf:
            tmp = tf.name
        try:
            img.save(tmp, "JPEG", quality=92)
            result = self.model.single_image_detection(tmp)
        finally:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        return parse_v6(result, img.width, img.height, self.min_conf)


V6_CLASSES = {0: "animal", 1: "person", 2: "vehicle"}


def parse_v6(result, width: int, height: int, min_conf: float = 0.1) -> list[Box]:
    """PytorchWildlife result -> Boxes. Handles a dict with a supervision-style 'detections' object
    (xyxy in pixels, confidence, class_id) and plain lists."""
    det = result.get("detections") if isinstance(result, dict) else getattr(result, "detections", result)
    xyxy = getattr(det, "xyxy", None)
    if xyxy is None and isinstance(det, dict):
        xyxy = det.get("xyxy")
    conf = getattr(det, "confidence", None)
    if conf is None and isinstance(det, dict):
        conf = det.get("confidence")
    cls = getattr(det, "class_id", None)
    if cls is None and isinstance(det, dict):
        cls = det.get("class_id")
    if xyxy is None:
        return []
    boxes = []
    for i, b in enumerate(list(xyxy)):
        c = float(conf[i]) if conf is not None else 1.0
        if c < min_conf:
            continue
        x0, y0, x1, y1 = (float(v) for v in b)
        if max(x0, y0, x1, y1) > 1.5:   # pixels -> normalised
            x0, x1, y0, y1 = x0 / width, x1 / width, y0 / height, y1 / height
        kind = V6_CLASSES.get(int(cls[i]) if cls is not None else 0, "animal")
        boxes.append(Box(kind, c, max(0.0, x0), max(0.0, y0), min(1.0, x1), min(1.0, y1)))
    return boxes


_cache: dict = {}


class _trusted_torch_load:
    """PyTorch 2.6+ loads checkpoints in 'weights only' mode by default, which the YOLOv5 code inside older
    MegaDetector versions cannot use ("Can not safely load weights when explicit pickle_module is
    specified"). The MegaDetector weights are Microsoft's official release, so while MegaDetector itself is
    loading, every torch.load is asked for the classic mode.

    Only the call's own argument is used - no environment switches: PyTorch refuses to load anything when
    both TORCH_FORCE_WEIGHTS_ONLY_LOAD and TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD are set (newer MegaDetector
    versions set the first one themselves). A TORCH_FORCE_WEIGHTS_ONLY_LOAD that is set is lifted for
    the duration of each MegaDetector load and put back afterwards."""

    FORCE = ("TORCH_FORCE_WEIGHTS_ONLY_LOAD", "TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD")

    def __enter__(self):
        try:
            import torch
        except ImportError:
            self.torch = None
            return self
        self.torch, self.orig = torch, torch.load
        orig = self.orig

        def load(*args, **kwargs):
            kwargs["weights_only"] = False
            saved = {k: os.environ.pop(k) for k in self.FORCE if k in os.environ}
            try:
                return orig(*args, **kwargs)
            finally:
                os.environ.update(saved)
        torch.load = load
        return self

    def __exit__(self, *exc):
        if self.torch is not None:
            self.torch.load = self.orig
        return False


def get(settings: dict, log=print) -> Detector:
    key = settings.get("md_model", "MDV5A")
    if key not in _cache:
        _cache.clear()
        _cache[key] = Detector(settings, log)
    return _cache[key]
