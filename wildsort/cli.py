# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Command line: python -m wildsort sort "D:\\Photos\\Trip" [--engine offline] [--dry-run]"""
from __future__ import annotations

import argparse
import sys

from . import __version__, settings
from .sorter import Sorter, undo


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="vanam", description=f"Vaanam {__version__}")
    sub = ap.add_subparsers(dest="cmd")
    sp = sub.add_parser("sort", help="sort a folder of RAW files")
    sp.add_argument("folder")
    sp.add_argument("--output", help="where the sorted folders go (default: inside the folder)")
    sp.add_argument("--engine", choices=["offline", "hybrid", "gemini", "claude"])
    sp.add_argument("--dry-run", action="store_true", help="show what would happen, move nothing")
    sp.add_argument("--recursive", action="store_true", help="include subfolders")
    sp.add_argument("--region", help='where the photos were taken, e.g. "Karnataka"')
    sp.add_argument("--ebird", help='eBird region or hotspot code(s), e.g. "IN-KA" or "IN-KA,IN-KL" or "L123456"')
    sp.add_argument("--move", action="store_true", help="move instead of copy (default: copy, originals untouched)")
    sp.add_argument("--tag-only", action="store_true", help="write .xmp keywords, do not move files")
    sp.add_argument("--cull", action="store_true", help="check focus: <species>/Sharp and <species>/Culled")
    sp.add_argument("--no-cull", action="store_true", help="skip the focus check")
    up = sub.add_parser("undo", help="undo the last sort in a folder")
    up.add_argument("folder")
    sub.add_parser("gui", help="open the app window (default)")
    vp = sub.add_parser("view", help="fast RAW viewer")
    vp.add_argument("path", nargs="?", help="folder or RAW file")
    sub.add_parser("install-offline", help="add the offline AI to an online-only installation")
    bp = sub.add_parser("benchmark", help="measure this PC: where does the time go?")
    bp.add_argument("folder")
    bp.add_argument("-n", type=int, default=30, help="number of photos (default 30)")
    sub.add_parser("make-icon", help="(re)build the logo / shortcut icon from the settings")
    sub.add_parser("version")
    sub.add_parser("prepare", help="download the offline AI models now")
    a = ap.parse_args(argv)

    if a.cmd in (None, "gui"):
        from .gui import run
        return run()
    if a.cmd == "view":
        from .gui_viewer import run as run_viewer
        return run_viewer(a.path)
    if a.cmd == "install-offline":
        from .installer import install_offline
        return 0 if install_offline(print) else 1
    if a.cmd == "benchmark":
        return benchmark(a.folder, a.n)
    if a.cmd == "make-icon":
        from . import branding
        print(branding.build(settings.load(), force=True).with_suffix(".ico"))
        return 0
    if a.cmd == "version":
        print(__version__)
        return 0
    if a.cmd == "prepare":
        from . import detector
        from .engines.offline import MODELS_DIR, OfflineEngine
        s = settings.load()
        OfflineEngine(s, print)
        detector.get(s, print)
        (MODELS_DIR / ".ready-0.2").write_text(__version__, encoding="utf-8")
        print("Offline models and MegaDetector are ready.")
        return 0
    if a.cmd == "undo":
        from .sorter import find_undo_folder
        undo(find_undo_folder(a.folder, settings.load()))
        return 0

    s = settings.load()
    if a.engine:
        s["engine"] = a.engine
    if a.recursive:
        s["include_subfolders"] = True
    if a.region:
        s["region_hint"] = a.region
    if a.ebird:
        s["ebird_regions"] = [c.strip() for c in a.ebird.split(",") if c.strip()]
        s["ebird_region_label"] = a.ebird
    if a.tag_only:
        s["transfer"], s["write_xmp"] = "none", True
    if a.move:
        s["transfer"] = "move"
    if a.cull:
        s["culling"] = True
    if a.no_cull:
        s["culling"] = False

    def progress(done, total, msg=""):
        print(f"\r[{done}/{total}] {msg:<60}", end="", file=sys.stderr, flush=True)

    sorter = Sorter(s, log=lambda m: print(f"\n{m}"), progress=progress)
    plan = sorter.plan(a.folder, a.output)
    print()
    for it in plan.items:
        d = it.decision
        focus = f" [{it.focus}]" if it.focus else ""
        print(f"{it.raw.path.name:<28} -> {d.folder:<60} {d.confidence:5.0%}  {d.reason}{focus}")
    cloud = f", {plan.cloud_calls} sent to the cloud ({plan.cloud_resolved} resolved)" if plan.cloud_calls else ""
    print(f"\n{len(plan.items)} photos, {plan.analysed} identified by AI{cloud}. Summary:", dict(plan.summary()))
    if a.dry_run:
        print("Dry run: nothing was moved.")
        return 0
    sorter.apply(plan)
    return 0


def benchmark(folder: str, n: int = 30) -> int:
    """Run the identification pipeline twice on N photos (nothing is moved): a first look with an empty
    preview cache, then a second look, and report the time per stage and the bottleneck."""
    import tempfile
    from . import previewcache
    from .accel import cpu_workers
    s = settings.load()
    s["_limit_files"] = n
    print(f"Vaanam {__version__} benchmark - {n} photos from {folder}")
    print(f"CPU threads for decoding: {cpu_workers(s)}")
    try:
        from . import accel
        info = accel.setup(s.get("device", "auto"), s.get("precision", "auto"), print)
        print(f"AI device: {info['name']}" + (" (FP16)" if info["amp"] is not None else "")
              + f", batch {info['batch']}, MegaDetector input {s.get('md_image_size') or info['md_size']} px")
    except ImportError:
        print("Offline AI not installed (online-only): the cloud AI will be timed instead.")
    from .capabilities import cloud_provider, offline_available
    factory = None
    if not offline_available() and not cloud_provider(s):
        print("No AI available (offline AI not installed, no cloud key): timing file reading and decoding only.")
        from .categories import Prediction
        from .engines.base import Engine

        class _NoAI(Engine):
            name = "none"

            def predict(self, jobs):
                return {j.key: Prediction(engine="none") for j in jobs}
        factory = lambda name, st, log: _NoAI(st, log)  # noqa: E731
    with tempfile.TemporaryDirectory() as tmp:
        previewcache._state["dir"] = tmp
        for label in ("first look (empty preview cache)", "second look (previews cached)"):
            srt = Sorter(s, log=lambda m: None, engine_factory=factory)
            plan = srt.plan(folder)
            sp = plan.speed
            if not sp:
                print("No RAW files found.")
                return 1
            print(f"\n{label}: {sp['per_photo']:.2f} s per photo ({sp['wall']:.1f} s for {len(plan.items)})")
            for k, v in sorted(sp["busy"].items(), key=lambda kv: -kv[1]):
                if v < 0.05:
                    continue
                print(f"   {k:<16} {v:6.1f} s busy  ({v / max(len(plan.items), 1) * 1000:5.0f} ms per photo)")
            if sp["tip"]:
                print(f"   Bottleneck: {sp['bottleneck']}. {sp['tip']}")
        previewcache._state["dir"] = None
    return 0
