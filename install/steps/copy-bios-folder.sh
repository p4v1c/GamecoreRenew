#!/usr/bin/env bash
# Copy the folder of BIOS, firmware and key files chosen in the installer into
# the one GameCore watches. The originals stay; a file already there is kept.
#
#   copy-bios-folder.sh <source folder> <data root>/bios <user>
set -euo pipefail

SRC="$1" DEST="$2" OWNER="$3"
MAX_MB=8192     # a wrong folder (a home, a ROM library) must not fill the disk

[[ -d "$SRC" ]] || { echo "[bios] $SRC is not a folder." >&2; exit 1; }
SRC="$(realpath "$SRC")"
mkdir -p "$DEST"
DEST="$(realpath "$DEST")"
[[ "$SRC" == "$DEST" ]] && exit 0
[[ "$DEST/" == "$SRC/"* ]] && { echo "[bios] $SRC holds GameCore's own data." >&2; exit 1; }

SIZE_MB="$(du -sm -- "$SRC" | cut -f1)"
if (( SIZE_MB > MAX_MB )); then
  echo "[bios] $SRC holds $SIZE_MB MB: more than BIOS and firmware files ever take." >&2
  exit 1
fi

# -r without -l or -D: links and devices are not copied.
rsync -rt --ignore-existing --chmod=D755,F644 -- "$SRC/" "$DEST/"
chown -R "$OWNER:" "$DEST"
