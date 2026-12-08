# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""0.20: the heavy work runs in a separate process. These tests start a real worker process."""
import json
import pickle
import threading

from test_sorter import S
from wildsort import engine_host

NAMES = {"kingfisher_001.NEF": 0.0, "kingfisher_002.NEF": 0.1, "kingfisher_003.NEF": 0.2,
         "tiger_010.CR3": 30, "meh_070.PEF": 60, "corrupt_090.CR2": 90}


def _shoot(tmp_path, monkeypatch):
    for n in NAMES:
        (tmp_path / n).write_bytes(b"raw")
    t = tmp_path / "times.json"
    t.write_text(json.dumps(NAMES))
    monkeypatch.setenv("VAANAM_TEST_TIMES", str(t))
    return tmp_path


def _run(job):
    got = {"log": [], "progress": 0, "items": 0, "done": None, "failed": None, "suggested": None}
    h = engine_host.Host(pickle.dumps(job),
                         lambda m: got["log"].append(m),
                         lambda d, t, m: got.__setitem__("progress", got["progress"] + 1),
                         lambda items: got.__setitem__("items", got["items"] + len(items)),
                         lambda s: got.__setitem__("suggested", s),
                         lambda plan, targets: got.__setitem__("done", (plan, targets)),
                         lambda msg, kind: got.__setitem__("failed", (msg, kind)))
    th = threading.Thread(target=h.run)
    th.start()
    th.join(120)
    assert not th.is_alive()
    return got, h


def _settings(tmp_path, **over):
    return {**S, "engine": "offline", "write_xmp": False, "culling": False, "check_every_frame": True, **over}


def test_preview_and_sort_in_a_worker_process(tmp_path, monkeypatch):
    shoot = _shoot(tmp_path, monkeypatch)
    job = engine_host.Job(_settings(tmp_path), str(shoot), None, "preview",
                          factories="worker_fakes:make")
    got, _ = _run(job)
    assert got["failed"] is None, got["log"][-5:]
    plan = got["done"][0]
    assert {i.raw.path.name for i in plan.items} == set(NAMES)
    kf = next(i for i in plan.items if i.raw.path.name == "kingfisher_001.NEF")
    assert kf.decision.scientific == "Alcedo atthis" and got["progress"] > 0 and got["items"] > 0
    # the window keeps its own objects: run "sort" on a copy, then merge the results back
    own = pickle.loads(pickle.dumps(plan))
    job = engine_host.Job(_settings(tmp_path, transfer="copy"), str(shoot), None, "sort", plan=own,
                          factories="worker_fakes:make")
    got, _ = _run(job)
    assert got["failed"] is None, got["log"][-5:]
    ids = [id(i) for i in own.items]
    merged = engine_host.merge_plan(own, got["done"][0])
    assert merged is own and [id(i) for i in own.items] == ids          # same objects, new results
    assert own.applied_mode == "copy"
    k = next(i for i in own.items if i.raw.path.name == "kingfisher_001.NEF")
    assert k.placed is not None and k.placed.exists()


def test_a_crash_in_the_worker_leaves_the_window_running(tmp_path, monkeypatch):
    _shoot(tmp_path, monkeypatch)
    job = engine_host.Job(_settings(tmp_path), str(tmp_path), None, "preview", factories="worker_fakes:crash")
    got, h = _run(job)
    assert got["done"] is None
    msg, kind = got["failed"]
    assert kind == engine_host.CRASHED and "exit code 3" in msg and h.finished


def test_stop_ends_the_worker(tmp_path, monkeypatch):
    _shoot(tmp_path, monkeypatch)
    job = engine_host.Job(_settings(tmp_path), str(tmp_path), None, "preview", factories="worker_fakes:make")
    got = {"failed": None, "done": None}
    h = engine_host.Host(pickle.dumps(job), lambda m: None, lambda d, t, m: None, lambda i: None, lambda s: None,
                         lambda p, t: got.__setitem__("done", p), lambda m, k: got.__setitem__("failed", (m, k)))
    h.cancel()                                       # stop asked before it even started
    th = threading.Thread(target=h.run); th.start(); th.join(120)
    assert not th.is_alive()
    assert got["done"] is None and got["failed"][1] == "cancelled"


def test_reidentify_results_land_on_the_windows_own_photos(tmp_path, monkeypatch):
    shoot = _shoot(tmp_path, monkeypatch)
    got, _ = _run(engine_host.Job(_settings(tmp_path), str(shoot), None, "preview", factories="worker_fakes:make"))
    own = got["done"][0]
    targets = [i for i in own.items if i.raw.path.name == "kingfisher_002.NEF"]
    before = id(targets[0])
    got, _ = _run(engine_host.Job(_settings(tmp_path), str(shoot), None, "reidentify", plan=own, targets=targets,
                                  scope="anywhere", factories="worker_fakes:make"))
    assert got["failed"] is None, got["log"][-5:]
    engine_host.merge_items(targets, got["done"][1])
    assert id(targets[0]) == before and "re-identified" in targets[0].decision.reason
