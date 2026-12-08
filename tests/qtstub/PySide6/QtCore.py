# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
from ._stub import make, Signal
import sys
def __getattr__(name):
    if name == "Signal": return Signal
    cls = make(name); setattr(sys.modules[__name__], name, cls); return cls
