# Vaanam - notes for Claude

Vaanam (வானம், "sky") sorts wildlife RAW photos into species folders. Created by Varun Marimuthu;
free for personal, non-commercial use (PolyForm Noncommercial 1.0.0, LICENSE). Windows first; Linux too.

## Layout
- `wildsort/` - the app (Python 3.12, PySide6). `gui.py` window, `sorter.py` pipeline, `engine_host.py`
  worker process (0.20: heavy work runs in a separate process), `location.py` / `worldlists.py` species lists,
  `errorlog.py` always-on error log, `learning.py` corrections.
- `tests/` - pytest. `qtstub/` is a stand-in Qt for the session test; `gui_real_qt.py` drives the same session
  with the real PySide6 offscreen and saves screenshots (CI uploads them as artifacts - look at them).
- `setup-exe/` - the Go Windows installer (embeds the signed release zip as payload.zip at release time).
- `tools/` - `build_release.py` (signed manifest + zip + Linux tarball), `sign_pe.py` / `verify_pe.py`
  (Authenticode). Private keys are NEVER in the repo: GitHub secrets VAANAM_RELEASE_KEY,
  VAANAM_CODESIGN_KEY, VAANAM_CODESIGN_CERT.

## Workflow
- Work on a branch, open a pull request; CI (`.github/workflows/ci.yml`) runs tests on Windows and Linux
  with the real Qt and uploads screenshots. Check them before asking Varun to merge.
- Release: bump `VERSION`, add a `## x.y.z - date - title` section at the top of CHANGELOG.md (plain words,
  what changed for the user), merge, then tag `vx.y.z` - `.github/workflows/release.yml` builds, signs and
  publishes the installer on the Releases page.
- Always deliver complete builds (never partial updates). Keep the licence line at the top of new files.

## Product rules from Varun (do not break)
- Originals are copied, never moved by default. JPEGs are never shown or sorted (cloud check / fallback only).
- The GPS in photos is not used; the typed place is. Species lists are only a hint (soft), never a wall.
- Tamil names (Tamil script) in the app only, never in folder names.
- Blue "sky" palette; copyright "© 2026 Varun Marimuthu" top right; no text clipping; panels resizable;
  mouse wheel never changes combo boxes; no built-in Chromium in the main process (it crashed).
