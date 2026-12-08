# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
from __future__ import annotations

from dataclasses import dataclass

from ..categories import Prediction


@dataclass
class Job:
    """One photo to identify."""
    key: str
    image: object                 # PIL image of the whole frame
    crop: object = None           # PIL close-up of the main subject (from MegaDetector), if any
    checklist: object = None      # location.Checklist restricting which species are possible
    region: str = ""              # text for cloud engines, e.g. "Karnataka, India (GPS 12.1, 76.4)"
    subject_area: float = 1.0     # fraction of the frame covered by the subject box
    hints: list = None            # Smart Hybrid: the local AI's top guesses, e.g. ["Indian Grey Hornbill (Ocyceros birostris) 41%"]


class Engine:
    """An engine turns Jobs into Predictions: predict(jobs) -> {job.key: Prediction}.

    It should never raise for a single bad image; put the message in Prediction.error
    (or Prediction.note for a soft failure that should send the photo to review).
    """
    name = "base"

    def __init__(self, settings: dict, log=print):
        self.settings = settings
        self.log = log

    def predict(self, jobs: list[Job]) -> dict[str, Prediction]:
        raise NotImplementedError

    def close(self) -> None:
        pass
