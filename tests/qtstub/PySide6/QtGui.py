# Vaanam (c) 2026 Varun Marimuthu - free for personal, non-commercial use (PolyForm Noncommercial 1.0.0, see LICENSE).
from ._stub import make, Signal
import sys
def __getattr__(name):
    if name == "Signal": return Signal
    cls = make(name); setattr(sys.modules[__name__], name, cls); return cls
