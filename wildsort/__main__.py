# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
import sys

from ._console import ensure_streams

if __name__ == "__main__":
    # (guarded: the worker process of 0.20 imports this module too, and must not start a second window)
    ensure_streams()  # must run before any library that prints progress bars is imported
    from .cli import main
    sys.exit(main())
