# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Focus measurement.

There is no reliable off-the-shelf eye detector for all birds and mammals, so Vaanam
measures *peak* sharpness on the subject: the crop is split into tiles and the sharpest
few tiles are scored. When focus is right that is almost always the eye/head; on a
missed-focus frame every tile is soft. Scores are compared within a burst and within a
species folder, so camera, lens and ISO differences cancel out.
"""
from __future__ import annotations

import numpy as np


def _laplacian_energy(gray: np.ndarray) -> np.ndarray:
    g = gray.astype(np.float32)
    lap = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
    return lap * lap


def peak_sharpness(img, grid: int = 6, top: int = 3) -> float:
    """Sharpness of the sharpest regions of an image (PIL). Higher = sharper."""
    from PIL import ImageFilter
    gray = img.convert("L").filter(ImageFilter.GaussianBlur(0.8))  # tame sensor noise
    a = np.asarray(gray)
    if a.shape[0] < 16 or a.shape[1] < 16:
        return 0.0
    e = _laplacian_energy(a)
    h, w = e.shape
    th, tw = max(1, h // grid), max(1, w // grid)
    tiles = [e[y:y + th, x:x + tw].mean() for y in range(0, h - th + 1, th) for x in range(0, w - tw + 1, tw)]
    tiles.sort(reverse=True)
    return float(np.mean(tiles[:top])) if tiles else 0.0
