#!/usr/bin/env bash
# The Switch 2 games are native ports (recompiled from the player's own dump):
# fetch the two port launchers, then add the tile of every game already built.
# Run again (`gamecore-emu install switch2`) after a setup to add its tile.
# Games live in $GAMECORE_DATA/Recomp/<Game>; nothing of a game is downloaded.
set -euo pipefail

PACK="$(cd "$(dirname "$0")/.." && pwd)"
RECOMP="$GAMECORE_DATA/Recomp"
TILES="$GAMECORE_DATA/emu/switch2"

# Pinned: GitHub's sha256 digest of each asset. The launchers update themselves.
MKW_URL=https://github.com/adriadam10/mkw-recomp/releases/download/v0.1.18/mkw-recomp-0.1.18-x86_64.AppImage
MKW_SHA=2f480f4d7d43651dcaaf6979317b1b4db91356c207f3a1bf59df342375cae74d
POKO_URL=https://github.com/Dittobyte/Recompia/releases/download/v0.18.1/Recompia-0.18.1-linux-x86_64.tar.gz
POKO_SHA=4c4dfe605bdd86e14766d06b814ffa7b42902c764479eb2d493f1e0da05a76af

fetch() {  # url sha256 dest
  local part="$3.part"
  curl -fsSL --retry 3 -o "$part" "$1" || { rm -f "$part"; return 1; }
  if ! echo "$2  $part" | sha256sum -c --quiet -; then
    rm -f "$part"
    echo "switch2: checksum mismatch for $1" >&2
    return 1
  fi
  mv "$part" "$3"
}

mkdir -p "$RECOMP/MarioKartWorld/game" "$RECOMP/Pokopia/launcher" "$RECOMP/Pokopia/game" "$TILES"
# Offline or a bad download: the other games still get their tiles.
if [ ! -x "$RECOMP/MarioKartWorld/mkw-recomp.AppImage" ]; then
  if fetch "$MKW_URL" "$MKW_SHA" "$RECOMP/MarioKartWorld/mkw-recomp.AppImage"; then
    chmod 755 "$RECOMP/MarioKartWorld/mkw-recomp.AppImage"
  else
    echo "switch2: Mario Kart World launcher not fetched; run the install again"
  fi
fi
if [ -z "$(ls -A "$RECOMP/Pokopia/launcher")" ]; then
  if fetch "$POKO_URL" "$POKO_SHA" "$RECOMP/Pokopia/recompia.tar.gz"; then
    tar -xzf "$RECOMP/Pokopia/recompia.tar.gz" -C "$RECOMP/Pokopia/launcher"
    rm -f "$RECOMP/Pokopia/recompia.tar.gz"
  else
    echo "switch2: Pokopia launcher not fetched; run the install again"
  fi
fi

# A tile only for a game that is built: an unbuilt one would fail at launch.
is_built() {
  case "$1" in
    "The Legend of Zelda Ocarina of Time") [ -x "$RECOMP/Longshot/game/bin/longshot" ] ;;
    "Mario Kart World") grep -qs '^romfs *=' "$RECOMP/MarioKartWorld/game/mkw.ini" ;;
    "Pokemon Pokopia") [ -x "$RECOMP/Pokopia/game/pkp" ] && [ -f "$RECOMP/Pokopia/game/pkp.ini" ] ;;
    *) return 1 ;;
  esac
}

# How to build a game: once, from the player's dump, in the port's own window.
setup_hint() {
  case "$1" in
    "The Legend of Zelda Ocarina of Time")
      echo "Longshot's builder: --cli --nup <dump.nup> --out $RECOMP/Longshot/game" ;;
    "Mario Kart World")
      echo "MKW_GAME_DIR=$RECOMP/MarioKartWorld/game $RECOMP/MarioKartWorld/mkw-recomp.AppImage, Game files, Set up" ;;
    "Pokemon Pokopia")
      echo "Recompia.AppImage in $RECOMP/Pokopia/launcher, game folder $RECOMP/Pokopia/game, Set up" ;;
  esac
}

for src in "$PACK"/files/ports/*.sh; do
  name="$(basename "$src" .sh)"
  dest="$TILES/$name.sh"
  if [ -e "$dest" ]; then continue; fi        # the player's copy wins
  if ! is_built "$name"; then
    echo "switch2: $name not built yet, no tile. Build it: $(setup_hint "$name")"
    continue
  fi
  sed "s#@RECOMP@#$RECOMP#g" "$src" > "$dest.part"
  chmod 755 "$dest.part"
  mv "$dest.part" "$dest"
  echo "switch2: $name tile added"
done
