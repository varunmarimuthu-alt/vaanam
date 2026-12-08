# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
class _V(str):
    """Return value of any fake Qt call: behaves as '' / 0 / False, any method chains."""
    def __getattr__(self, n): return _V()
    def __lt__(self, o): return False
    def __gt__(self, o): return False
    def __int__(self): return 0
    def __index__(self): return 0
    def __or__(self, o): return _V()
    def __invert__(self): return _V()
    def __add__(self, o): return _V()
    def __radd__(self, o): return _V()
    def __mul__(self, o): return _V()
    def __sub__(self, o): return _V()
    def __rsub__(self, o): return _V()
    def __truediv__(self, o): return _V()
    def __and__(self, o): return _V()
    def __float__(self): return 0.0
    def __call__(self, *a, **k): return _V()
def _call(*a, **k): return _V()
class _Meta(type):
    def __getattr__(cls, n): return _V(n)
def make(name):
    def __init__(self, *a, **k): pass
    def __getattr__(self, n): return _V()
    return _Meta(name, (object,), {"__init__": __init__, "__getattr__": __getattr__})
class Signal:
    def __init__(self, *a): pass
    def __set_name__(self, owner, name): self.name = name
    def __get__(self, obj, objtype=None):
        if obj is None: return self
        return _V()
