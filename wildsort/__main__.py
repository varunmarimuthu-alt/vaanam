# Vaanam (c) 2026 Varun Marimuthu - free for personal, non-commercial use (PolyForm Noncommercial 1.0.0, see LICENSE).
import sys

from ._console import ensure_streams

if __name__ == "__main__":
    # (guarded: the worker process of 0.20 imports this module too, and must not start a second window)
    ensure_streams()  # must run before any library that prints progress bars is imported
    from .cli import main
    sys.exit(main())
