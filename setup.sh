#!/usr/bin/env bash
# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
# Vaanam setup / in-place update for Linux (and macOS). Safe to re-run: only what changed is installed.
# Same steps and options as setup.bat on Windows:
#   ./setup.sh [--hybrid | --online] [--quiet] [--models | --no-models] [--no-desktop] [--force] [--cpu] [--md6]
#   --no-packages   (testing only: skip every download; uses the Python packages already on this computer)
set -uo pipefail
cd "$(dirname "$0")"
APP="$PWD"
CUDA_INDEX="https://download.pytorch.org/whl/cu128"       # NVIDIA RTX 20-series and newer (incl. RTX 50)
CUDA_OLD_INDEX="https://download.pytorch.org/whl/cu126"   # older NVIDIA cards (GTX 900 / 10-series)
CPU_INDEX="https://download.pytorch.org/whl/cpu"
XPU_INDEX="https://download.pytorch.org/whl/xpu"          # Intel Arc graphics

MODE="" QUIET=0 MODELS=ask DESKTOP=1 FORCE=0 CPUONLY=0 MD6=0 NOPKG=0
for a in "$@"; do
  case "$a" in
    --online) MODE=online;; --offline) MODE=offline;; --hybrid|--full|--add-offline) MODE=hybrid;;
    --quiet) QUIET=1;; --models) MODELS=yes;; --no-models) MODELS=no;; --no-desktop) DESKTOP=0;;
    --force) FORCE=1;; --cpu) CPUONLY=1;; --md6) MD6=1;; --no-packages) NOPKG=1;;
  esac
done
fail() { echo " ERROR: $*"; exit 1; }
mkdir -p user_data
[ -z "$MODE" ] && [ -f user_data/install_mode.txt ] && MODE=$(tr -d ' \r\n' < user_data/install_mode.txt)
[ "$MODE" = "full" ] && MODE=hybrid
case "$MODE" in online|offline|hybrid) ;; *) MODE=hybrid;; esac
echo "$MODE" > user_data/install_mode.txt
export PIP_CACHE_DIR="$APP/.cache/pip" PIP_DISABLE_PIP_VERSION_CHECK=1
echo " Vaanam $(cat VERSION) setup  -  $MODE installation"
echo " Folder: $APP"

# ---- 1. Python 3.10 - 3.13 and a private environment
if [ ! -x .venv/bin/python ]; then
  PY=""
  CANDIDATES="python3.12 python3.13 python3.11 python3.10 python3"
  [ "$NOPKG" = 1 ] && CANDIDATES="python3 $CANDIDATES"   # testing: the Python that already has the packages
  for v in $CANDIDATES; do
    if command -v "$v" >/dev/null 2>&1 && "$v" -c 'import sys; sys.exit(0 if (3,10)<=sys.version_info[:2]<=(3,13) else 1)'; then
      PY=$v; break
    fi
  done
  [ -z "$PY" ] && fail "Python 3.10-3.13 not found. Install it (e.g. sudo apt install python3 python3-venv) and run again."
  echo " [1/5] Creating private Python environment with $PY ..."
  if [ "$NOPKG" = 1 ]; then "$PY" -m venv --system-site-packages .venv; else "$PY" -m venv .venv; fi \
    || fail "could not create the Python environment (on Debian/Ubuntu: sudo apt install python3-venv)"
else
  echo " [1/5] Python environment already present."
fi
VPY="$APP/.venv/bin/python"
[ "$NOPKG" = 1 ] || "$VPY" -m pip install --upgrade pip --quiet

# ---- 2. PyTorch: the build for this computer's graphics card
if [ "$MODE" = "online" ]; then
  echo " [2/5] Online only - offline AI (PyTorch) not installed."
elif [ "$NOPKG" = 1 ]; then
  echo " [2/5] (testing) PyTorch not installed."
elif ! "$VPY" -c "import torch" >/dev/null 2>&1 || [ "$FORCE" = 1 ]; then
  INDEX="$CPU_INDEX"
  if [ "$(uname)" = "Darwin" ]; then
    INDEX=""            # macOS: the default build uses the Apple GPU (MPS)
  elif [ "$CPUONLY" = 0 ] && command -v nvidia-smi >/dev/null 2>&1; then
    CAP=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null | head -1 | cut -d. -f1)
    if [[ "$CAP" =~ ^[0-9]+$ ]] && [ "$CAP" -ge 7 ]; then INDEX="$CUDA_INDEX"; else INDEX="$CUDA_OLD_INDEX"; fi
    echo "       NVIDIA graphics card, compute capability ${CAP:-unknown}"
  elif [ "$CPUONLY" = 0 ] && command -v lspci >/dev/null 2>&1 && lspci 2>/dev/null | grep -i -E "vga|display" | grep -qi "arc"; then
    INDEX="$XPU_INDEX"
  fi
  echo " [2/5] Installing PyTorch ${INDEX:+from $INDEX }(large download, first time only) ..."
  "$VPY" -m pip install --upgrade torch torchvision ${INDEX:+--index-url "$INDEX"} || fail "PyTorch install failed."
else
  echo " [2/5] PyTorch already installed - skipped."
fi

# ---- 3. app packages, only when the package lists (or the type) changed
HASH=$(WS_MODE=$MODE "$VPY" -c "import hashlib,os;m=os.environ['WS_MODE'];d=open('requirements-core.txt','rb').read()+(b'' if m=='online' else open('requirements-offline.txt','rb').read())+(b'online' if m=='online' else b'full');print(hashlib.sha256(d).hexdigest())" 2>/dev/null || echo unknown)
OLD=$(cat .venv/requirements.sha256 2>/dev/null || true)
if [ "$NOPKG" = 1 ]; then
  echo " [3/5] (testing) app packages not installed."
elif [ "$HASH" != "$OLD" ] || [ "$HASH" = unknown ] || [ "$FORCE" = 1 ]; then
  echo " [3/5] Installing / updating app packages ..."
  if [ "$MODE" != "online" ]; then "$VPY" -m pip install --upgrade -r requirements-core.txt -r requirements-offline.txt
  else "$VPY" -m pip install --upgrade -r requirements-core.txt; fi || fail "package install failed - see the messages above."
  [ "$HASH" != unknown ] && echo "$HASH" > .venv/requirements.sha256
else
  echo " [3/5] App packages unchanged - skipped."
fi
if [ "$MODE" != "online" ] && [ "$MD6" = 1 ] && [ "$NOPKG" = 0 ]; then "$VPY" -m pip install --upgrade PytorchWildlife; fi

# the packages Vaanam needs must import - otherwise stop with a clear error
if [ "$NOPKG" = 0 ]; then
  "$VPY" -c "import PySide6, rawpy, PIL, numpy, requests, exifread" \
    || { rm -f .venv/requirements.sha256; fail "Vaanam's packages are not installed correctly. Run the installer again."; }
  if [ "$MODE" != "online" ]; then
    "$VPY" -c "import torch, bioclip" \
      || { rm -f .venv/requirements.sha256; fail "the offline AI packages (PyTorch, BioCLIP) are not installed correctly."; }
  fi
  "$VPY" -m pip check >/dev/null 2>&1 && echo "       Package check: OK" || echo "       Note: pip reports package conflicts; Vaanam usually still works."
fi

# ---- 4. menu entries (Linux)
echo " [4/5] Menu entries ..."
cp -f config/species_filter_example.txt user_data/ 2>/dev/null || true
cp -f config/species_list_example.csv user_data/ 2>/dev/null || true
chmod +x vaanam.sh setup.sh uninstall-linux.sh 2>/dev/null || true
if [ "$(uname)" = "Linux" ]; then
  APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
  mkdir -p "$APPS"
  ICON="$APP/assets/vaanam.png"
  for kind in main viewer; do
    if [ "$kind" = main ]; then name="Vaanam"; args=""; file="vaanam.desktop"; comment="Sort wildlife RAW photos into species folders"
    else name="Vaanam Viewer"; args=" view"; file="vaanam-viewer.desktop"; comment="Fast RAW photo viewer"; fi
    cat > "$APPS/$file" <<EOF
[Desktop Entry]
Type=Application
Name=$name
Comment=$comment
Exec="$APP/vaanam.sh"$args
Icon=$ICON
Terminal=false
Categories=Graphics;Photography;
EOF
  done
  if [ "$DESKTOP" = 1 ] && [ -d "$HOME/Desktop" ]; then
    cp -f "$APPS/vaanam.desktop" "$HOME/Desktop/vaanam.desktop" && chmod +x "$HOME/Desktop/vaanam.desktop"
  fi
  mkdir -p "${XDG_CONFIG_HOME:-$HOME/.config}/vaanam"
  echo "$APP" > "${XDG_CONFIG_HOME:-$HOME/.config}/vaanam/location"
fi

# ---- 5. offline AI models (once)
if [ "$MODE" = "online" ]; then
  echo " [5/5] Online only - no offline AI models. Add them any time: ./setup.sh --add-offline"
elif [ -f user_data/models/.ready-0.2 ]; then
  echo " [5/5] Offline AI models already downloaded - skipped."
elif [ "$NOPKG" = 1 ]; then
  echo " [5/5] (testing) models not downloaded."
else
  echo " [5/5] Offline AI models + MegaDetector (about 5 GB the first time)."
  if [ "$MODELS" = ask ] && [ "$QUIET" = 0 ]; then
    read -r -p "       Download them now? [Y/n] " ans
    [[ "$ans" =~ ^[Nn] ]] && MODELS=no || MODELS=yes
  fi
  if [ "$MODELS" = yes ]; then
    "$VPY" -m wildsort prepare || fail "the offline AI models could not be downloaded (see above). Vaanam is installed; they download on first use."
  else
    echo "       Skipped. They download the first time you identify photos."
  fi
fi
"$VPY" -m wildsort version > .venv/installed_version.txt 2>/dev/null || true
echo " Done. Start Vaanam from the applications menu or with ./vaanam.sh"
