# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""python -m vaanam ...  (same as python -m wildsort ...)"""
import sys

if __name__ == "__main__":      # guarded for the worker process (multiprocessing imports the main module)
    from wildsort.cli import main
    sys.exit(main())
