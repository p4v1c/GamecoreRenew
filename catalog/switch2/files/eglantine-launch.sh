#!/bin/sh
# Usage: eglantine-launch.sh <eglantine.AppImage> <game folder>
# A game is a folder (roms.scanDirs) holding either a packed dump (.nup/.nx) or a
# loose one (exefs/ + romfs/, nesting allowed). Eglantine opens <folder>/main for
# a folder, so it gets the package or the exefs folder.
# Eglantine keeps its files apart: on first start it adopts any eden/yuzu/citron
# folder it finds by replacing its own with a link to it.
set -eu
appimage="$1"
game="$2"
if [ -d "$game" ]; then
  found="$(find "$game" -maxdepth 3 -type f \( -iname '*.nup' -o -iname '*.nx' \) -print -quit)"
  if [ -z "$found" ]; then
    main="$(find "$game" -maxdepth 3 -type f -path '*/exefs/main' -print -quit)"
    [ -n "$main" ] && found="$(dirname "$main")"
  fi
  if [ -z "$found" ]; then
    echo "eglantine-launch: no .nup, .nx or exefs/main under $game" >&2
    exit 1
  fi
  game="$found"
fi
base="$HOME/.local/share/gamecore-eglantine"
export XDG_DATA_HOME="$base/data" XDG_CONFIG_HOME="$base/config" XDG_CACHE_HOME="$base/cache"
exec "$appimage" -f -g "$game"
