# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
"""Build a signed Vaanam release zip and Linux tarball:
    python3 tools/build_release.py <repo> <outdir> [<release private key .pem>]
The key may also come from the VAANAM_RELEASE_KEY environment variable (a path), as in the GitHub workflow.
The private key is never in the repository."""
import base64
import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

repo, outdir = Path(sys.argv[1]), Path(sys.argv[2])
KEY = Path(sys.argv[3] if len(sys.argv) > 3 else os.environ.get("VAANAM_RELEASE_KEY", "")
           or Path(__file__).with_name("vanam-release-private.pem"))
if not KEY.is_file():
    sys.exit(f"release signing key not found: {KEY}")
ver = (repo / "VERSION").read_text().strip()
name = f"Vaanam-{ver}"
stage = Path("/tmp/vaanam_stage") / name
shutil.rmtree(stage.parent, ignore_errors=True)
ign = shutil.ignore_patterns(".git", ".github", ".gitignore", ".gitattributes", "setup-exe", "tools", "CLAUDE.md",
                             "user_data", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", "*.pyc", "settings.json", "cache", "branding",
                             "install_mode.txt", "*.log", "logs")
shutil.copytree(repo, stage, ignore=ign)
for f in stage.rglob("*"):
    if f.is_file() and f.suffix.lower() in (".bat", ".ps1", ".cmd"):
        b = f.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
        f.write_bytes(b)
man_rel = "installer/release.manifest"
lines = [f"# Vaanam {ver} - SHA-256 of every file in the release"]
for f in sorted(p for p in stage.rglob("*") if p.is_file()):
    rel = f.relative_to(stage).as_posix()
    if rel.startswith("installer/release.manifest"):
        continue
    lines.append(f"{hashlib.sha256(f.read_bytes()).hexdigest().upper()}\t{rel}")
man = stage / man_rel
man.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(KEY), str(man)], capture_output=True, check=True).stdout
(stage / (man_rel + ".sig")).write_text(base64.b64encode(sig).decode() + "\n")

outdir.mkdir(parents=True, exist_ok=True)
zpath = outdir / f"{name}.zip"
if zpath.exists():
    zpath.unlink()
with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for f in sorted(stage.rglob("*")):
        arc = f.relative_to(stage.parent).as_posix()
        if f.is_dir():
            if not any(f.iterdir()):
                z.writestr(arc + "/", "")
        else:
            z.write(f, arc)
digest = hashlib.sha256(zpath.read_bytes()).hexdigest().upper()
(outdir / f"{name}.zip.sha256").write_text(f"{digest}  {name}.zip\n")
print(zpath, digest, len(lines) - 1, "files signed")

# Linux edition: the same signed files, as a tarball with the scripts executable
import tarfile
tpath = outdir / f"{name}-linux.tar.gz"
def exec_bits(ti):
    if ti.isfile() and (ti.name.endswith(".sh")):
        ti.mode = 0o755
    elif ti.isfile():
        ti.mode = 0o644
    else:
        ti.mode = 0o755
    ti.uid = ti.gid = 0
    ti.uname = ti.gname = ""
    return ti
with tarfile.open(tpath, "w:gz") as t:
    t.add(stage, arcname=name, filter=exec_bits)
tdig = hashlib.sha256(tpath.read_bytes()).hexdigest().upper()
(outdir / f"{name}-linux.tar.gz.sha256").write_text(f"{tdig}  {name}-linux.tar.gz\n")
print(tpath, tdig)
