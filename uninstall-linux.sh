#!/usr/bin/env bash
# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
# Remove Vaanam from this Linux computer. Your photos are never touched.
set -uo pipefail
APP="$(cd "$(dirname "$0")" && pwd)"
[ -f "$APP/wildsort/__init__.py" ] || { echo "This does not look like a Vaanam folder: $APP"; exit 1; }
echo " This removes Vaanam $(cat "$APP/VERSION") from $APP (your photos are not touched)."
read -r -p " Uninstall? [y/N] " ans; [[ "$ans" =~ ^[Yy] ]] || exit 0
read -r -p " Keep settings, life list and AI models (user_data) for a later reinstall? [Y/n] " keep
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
rm -f "$APPS/vaanam.desktop" "$APPS/vaanam-viewer.desktop" "$HOME/Desktop/vaanam.desktop"
rm -f "${XDG_CONFIG_HOME:-$HOME/.config}/vaanam/location"
if [[ "$keep" =~ ^[Nn] ]]; then
  rm -rf "${APP:?}"
  echo " Vaanam is uninstalled."
else
  find "$APP" -mindepth 1 -maxdepth 1 ! -name user_data -exec rm -rf {} +
  echo " Vaanam is uninstalled. Kept: $APP/user_data"
fi
