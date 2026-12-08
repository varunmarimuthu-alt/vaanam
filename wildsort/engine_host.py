# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""The heavy work in its own process (0.20).

The window (one process) only shows photos and your choices. Everything heavy - reading RAW files,
MegaDetector, BioCLIP on the graphics card, the cloud checks, copying files - runs in a separate worker
process started for each job. They talk through a pipe: the worker sends log lines, progress, results as
they arrive and the finished plan; the window sends "stop".

Why: a crash inside a native library (graphics driver, CUDA, LibRaw on a damaged RAW, PyTorch) now ends
only the worker. The window stays open, says what happened (the worker's own error log has the crash
stack), and can run the job again - on the CPU if the graphics card was the problem. The graphics card's
memory is also completely freed after every job, and the window never freezes."""
from __future__ import annotations

import multiprocessing as mp
import os
import threading
import time
import traceback
from dataclasses import dataclass, field, fields
from pathlib import Path

CRASHED = "crashed"


@dataclass
class Job:
    settings: dict
    input_dir: str
    output_dir: str | None
    mode: str                         # preview | sort | reidentify | suggest
    plan: object = None               # sorter.Plan (sort / reidentify)
    targets: list = field(default_factory=list)   # PlanItems (reidentify / suggest) - items of `plan`
    scope: str = "same"
    engine: str = ""
    factories: str = ""               # tests only: "module:function" giving Sorter(...) engine stand-ins


# ---------------------------------------------------------------- the worker process

def child_main(conn, cancel_event, job) -> None:
    """Entry point of the worker process. `job`: a Job, or the pickled bytes of one."""
    if isinstance(job, (bytes, bytearray)):
        import pickle
        job = pickle.loads(job)
    from ._console import ensure_streams
    ensure_streams()
    from . import __version__, errorlog
    try:
        errorlog.setup(__version__, name="worker")
    except Exception:
        pass
    lock = threading.Lock()

    def send(*msg):
        with lock:
            try:
                conn.send(msg)
            except (BrokenPipeError, EOFError, OSError):
                pass                       # the window has gone: nothing to tell

    from .sorter import Cancelled, Sorter
    extra = {}
    if job.factories:
        import importlib
        mod, fn = job.factories.split(":")
        extra = getattr(importlib.import_module(mod), fn)()
    sorter = Sorter(job.settings, **extra, log=lambda m: send("log", str(m)),
                    progress=lambda d, t, m="": send("progress", int(d), int(t), str(m)),
                    on_update=lambda items: send("items", list(items)))

    def watch():
        cancel_event.wait()
        sorter.cancel()
    threading.Thread(target=watch, daemon=True, name="vaanam-stop").start()
    try:
        plan, targets = job.plan, job.targets
        if job.mode == "suggest":
            send("suggested", sorter.suggest(targets, 3, engine=job.engine))
            send("done", None, [])
        elif job.mode == "reidentify":
            sorter.reidentify(targets, job.scope, job.engine)
            if plan is not None and plan.applied_mode:
                sorter.relocate(plan, targets)
            send("done", plan, targets)
        else:
            if plan is None:
                plan = sorter.plan(job.input_dir, job.output_dir or None)
            if job.mode == "sort":
                sorter.apply(plan)
            send("done", plan, [])
    except Cancelled:
        send("failed", "Stopped. Anything already copied or moved is recorded, so Undo still works.", "cancelled")
    except Exception as e:
        send("log", traceback.format_exc())
        send("failed", str(e) or e.__class__.__name__, "error")
    finally:
        try:
            conn.close()
        except OSError:
            pass


# ---------------------------------------------------------------- the window's side

def merge_items(own: list, new: list) -> list:
    """Copy the worker's results onto the window's own PlanItem objects (matched by file path)."""
    by = {os.path.normcase(str(Path(n.raw.path))): n for n in new}
    out = []
    for it in own:
        n = by.get(os.path.normcase(str(Path(it.raw.path))))
        if n is None:
            continue
        for f in fields(it):
            if f.name != "raw":
                setattr(it, f.name, getattr(n, f.name))
        it.raw.sidecars = getattr(n.raw, "sidecars", it.raw.sidecars)
        out.append(it)
    return out


def merge_plan(own, new) -> object:
    """The window keeps its plan object (the grid, the undo history and the panels point at its photos);
    the worker's changes are copied onto it."""
    if own is None:
        return new
    if new is None:
        return own
    merge_items(own.items, new.items)
    for f in fields(own):
        if f.name != "items":
            setattr(own, f.name, getattr(new, f.name))
    return own


class Host:
    """Runs one job in a worker process and turns its messages into callbacks (call `run` from a thread)."""

    def __init__(self, job, on_log, on_progress, on_items, on_suggested, on_done, on_failed):
        self.job = job
        self.cb = dict(log=on_log, progress=on_progress, items=on_items, suggested=on_suggested,
                       done=on_done, failed=on_failed)
        self.ctx = mp.get_context("spawn")
        self.cancel_event = self.ctx.Event()
        self.proc = None
        self.finished = False

    def cancel(self):
        self.cancel_event.set()
        threading.Thread(target=self._hard_stop, daemon=True).start()

    def _hard_stop(self, grace: float = 20.0):
        """Stop asked: the worker normally stops at the next photo; if it is stuck in native code, end it."""
        t0 = time.monotonic()
        while self.proc is not None and self.proc.is_alive() and time.monotonic() - t0 < grace:
            time.sleep(0.2)
        if self.proc is not None and self.proc.is_alive():
            self.proc.terminate()

    def run(self):
        parent, child = self.ctx.Pipe(duplex=False)
        try:
            self.proc = self.ctx.Process(target=child_main, args=(child, self.cancel_event, self.job),
                                         daemon=True, name="vaanam-worker")
            self.proc.start()
        except Exception as e:
            self.cb["failed"](f"Could not start the worker process: {e}", "start")
            return
        finally:
            child.close()
        got_end = False
        while True:
            try:
                if parent.poll(0.25):
                    msg = parent.recv()
                elif not self.proc.is_alive():
                    if parent.poll(0.1):
                        continue
                    break
                else:
                    continue
            except (EOFError, OSError):
                break
            kind = msg[0]
            if kind == "log":
                self.cb["log"](msg[1])
            elif kind == "progress":
                self.cb["progress"](msg[1], msg[2], msg[3])
            elif kind == "items":
                self.cb["items"](msg[1])
            elif kind == "suggested":
                self.cb["suggested"](msg[1])
            elif kind == "done":
                got_end = True
                self.cb["done"](msg[1], msg[2])
            elif kind == "failed":
                got_end = True
                self.cb["failed"](msg[1], msg[2])
        self.proc.join(5)
        if not got_end:
            code = self.proc.exitcode
            if self.cancel_event.is_set():
                self.cb["failed"]("Stopped.", "cancelled")
            else:
                self.cb["failed"](f"The worker process stopped unexpectedly (exit code {code}). The window is "
                                  "fine; the details are in the error log (worker-*.log, hard-crashes).", CRASHED)
        self.finished = True
