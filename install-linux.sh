#!/usr/bin/env bash
# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
# Vaanam installer for Linux - the same choices as Vaanam-Setup.exe on Windows.
#   ./install-linux.sh                      asks where and which type
#   ./install-linux.sh --target ~/Vaanam --mode hybrid|online [--yes] [--no-models] [--no-desktop]
# Checks the signed release first, then copies Vaanam into the folder you choose and runs setup.sh.
# (c) 2026 Varun Marimuthu
set -uo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
VER="$(cat "$SRC/VERSION")"
TARGET="" MODE="" YES=0 EXTRA=()
while [ $# -gt 0 ]; do
  case "$1" in
    --target) TARGET="$2"; shift;; --mode) MODE="$2"; shift;; --yes|-y) YES=1;;
    --no-models|--models|--no-desktop|--no-packages|--cpu) EXTRA+=("$1");;
    *) echo "Unknown option $1";;
  esac
  shift
done
echo
echo " Vaanam $VER installer for Linux  -  (c) 2026 Varun Marimuthu"
echo

# ---- 1. release check: signed file list + every file's SHA-256
check_release() {
  local man="$SRC/installer/release.manifest" sig="$SRC/installer/release.manifest.sig" key="$SRC/installer/release-key.pem"
  if [ ! -f "$man" ] || [ ! -f "$sig" ]; then echo " Release check: no signed file list (development copy)."; return 0; fi
  if ! command -v openssl >/dev/null 2>&1; then echo " Release check skipped: openssl not found."; return 0; fi
  local tmp; tmp=$(mktemp)
  base64 -d "$sig" > "$tmp" 2>/dev/null
  if ! openssl dgst -sha256 -verify "$key" -signature "$tmp" "$man" >/dev/null 2>&1; then
    rm -f "$tmp"; echo " ERROR: the release signature is NOT valid - download Vaanam again."; return 1
  fi
  rm -f "$tmp"
  local bad=0 n=0 want path have
  while IFS=$'\t' read -r want path; do
    [ -z "$want" ] || [ "${want:0:1}" = "#" ] && continue
    n=$((n + 1))
    if [ ! -f "$SRC/$path" ]; then echo "   missing: $path"; bad=$((bad + 1)); continue; fi
    have=$(sha256sum "$SRC/$path" | cut -d' ' -f1 | tr 'a-f' 'A-F')
    [ "$have" = "$want" ] || { echo "   changed: $path"; bad=$((bad + 1)); }
  done < "$man"
  if [ "$bad" -gt 0 ]; then echo " ERROR: $bad of $n files differ from the signed list - download Vaanam again."; return 1; fi
  local mod fp
  mod=$(openssl rsa -pubin -in "$key" -modulus -noout 2>/dev/null | cut -d= -f2)
  fp=$(python3 -c "import hashlib,sys;h=hashlib.sha256(bytes.fromhex(sys.argv[1])).hexdigest().upper()[:32];print(' '.join(h[i:i+4] for i in range(0,32,4)))" "$mod" 2>/dev/null)
  echo " Signed release verified: $n files (Vaanam release key ${fp:-unknown})."
}
check_release || exit 2

# ---- 2. this computer
THREADS=$(nproc 2>/dev/null || echo 4)
RAM=$(awk '/MemTotal/ {printf "%.0f", $2/1048576}' /proc/meminfo 2>/dev/null || echo 0)
GPU="no graphics card the AI can use" KIND=none CAP=0
if command -v nvidia-smi >/dev/null 2>&1 && nvidia-smi -L >/dev/null 2>&1; then
  GPU=$(nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>/dev/null | head -1 | sed 's/, / (/; s/$/)/')
  KIND=nvidia; CAP=$(nvidia-smi --query-gpu=compute_cap --format=csv,noheader 2>/dev/null | head -1 | cut -d. -f1)
elif command -v lspci >/dev/null 2>&1 && lspci 2>/dev/null | grep -i -E "vga|display" | grep -qi "arc"; then
  GPU=$(lspci | grep -i -E "vga|display" | grep -i arc | head -1 | cut -d: -f3-); KIND=intel
fi
REC=hybrid WHY="the AI runs on this computer"
if [ "$RAM" -gt 0 ] && [ "$RAM" -lt 8 ]; then REC=online; WHY="only $RAM GB memory - the offline AI needs about 8 GB"
elif [ "$KIND" = none ] && { [ "$THREADS" -le 4 ] || [ "$RAM" -lt 12 ]; }; then
  REC=online; WHY="no graphics card the AI can use and a modest processor - the offline AI would be slow (Hybrid still works, in light mode)"
elif [ "$KIND" != none ]; then WHY="the AI will use the graphics card"; fi
echo " This computer: $GPU, $RAM GB memory, $THREADS processor threads."
echo " Recommended: $([ "$REC" = hybrid ] && echo Hybrid || echo 'Online only') - $WHY."
echo

# ---- 3. where
CONF="${XDG_CONFIG_HOME:-$HOME/.config}/vaanam/location"
EXISTING=""
[ -f "$CONF" ] && [ -f "$(cat "$CONF")/VERSION" ] && EXISTING="$(cat "$CONF")"
if [ -z "$TARGET" ]; then
  DEFAULT="${EXISTING:-$HOME/Vaanam}"
  [ -n "$EXISTING" ] && echo " Vaanam $(cat "$EXISTING/VERSION") is installed in $EXISTING - installing there updates it (settings and AI models kept)."
  echo " Drives / mounted disks:"
  df -h --output=target,avail -x tmpfs -x devtmpfs -x squashfs -x overlay 2>/dev/null | tail -n +2 | sed 's/^/    /'
  if [ "$YES" = 1 ]; then TARGET="$DEFAULT"; else read -r -p " Install folder [$DEFAULT]: " TARGET; TARGET="${TARGET:-$DEFAULT}"; fi
fi
TARGET="${TARGET/#\~/$HOME}"
mkdir -p "$TARGET" || { echo " ERROR: cannot create $TARGET"; exit 1; }
TARGET="$(cd "$TARGET" && pwd)"
if [ -n "$(ls -A "$TARGET" 2>/dev/null)" ] && [ ! -f "$TARGET/VERSION" ]; then TARGET="$TARGET/Vaanam"; mkdir -p "$TARGET"; fi
FREE=$(df -BG --output=avail "$TARGET" 2>/dev/null | tail -1 | tr -dc '0-9')
echo " Installing to $TARGET (${FREE:-?} GB free)"

# ---- 4. which type
if [ -z "$MODE" ]; then
  OLDMODE=$(cat "$TARGET/user_data/install_mode.txt" 2>/dev/null | tr -d ' \r\n' || true)
  DEF=${OLDMODE:-$REC}; [ "$DEF" = full ] && DEF=hybrid; [ "$DEF" = offline ] && DEF=hybrid
  if [ "$YES" = 1 ]; then MODE=$DEF; else
    echo " Installation type:"
    echo "   1  Hybrid - offline AI on this computer + cloud AI when you add a key. About 12 GB."
    echo "   2  Online only - cloud AI (Gemini / Claude) only. About 0.6 GB."
    read -r -p " Choose 1 or 2 [$([ "$DEF" = online ] && echo 2 || echo 1)]: " c
    case "${c:-x}" in 1) MODE=hybrid;; 2) MODE=online;; *) MODE=$DEF;; esac
  fi
fi
NEED=$([ "$MODE" = online ] && echo 1 || echo 12)
if [ -n "$FREE" ] && [ "$FREE" -lt "$NEED" ]; then echo " ERROR: only $FREE GB free - about $NEED GB is needed."; exit 1; fi

# ---- 5. copy (code folders replaced, user_data / .venv kept) and set up
if [ "$SRC" != "$TARGET" ]; then
  for d in wildsort vaanam vanam installer assets config docs tests; do rm -rf "${TARGET:?}/$d"; done
  (cd "$SRC" && tar --exclude=./user_data --exclude=./.venv --exclude=./.cache -cf - .) | (cd "$TARGET" && tar -xf -)
  mkdir -p "$TARGET/user_data/models"
fi
chmod +x "$TARGET"/*.sh
QUIET=(); [ "$YES" = 1 ] && QUIET=(--quiet)
"$TARGET/setup.sh" "--$MODE" "${QUIET[@]}" "${EXTRA[@]}" || { echo " Installation stopped - see above. Run the installer again to finish."; exit 1; }
echo
echo " Vaanam $VER is installed in $TARGET. Start it from the applications menu or with $TARGET/vaanam.sh"
echo " Uninstall: $TARGET/uninstall-linux.sh"
