#!/bin/sh
# Recompia (Pokopia Recomp): Pokopia (Switch 2) recompiled natively, built once by
# its launcher into $GAME (pkp + pkp.ini). Started without the launcher, as its
# Play.bat does. Saves: $GAME/save, or the profile's GAMECORE_SAVES_DIR.
GAME=@RECOMP@/Pokopia/game
cd "$GAME" || exit 1
export NXRT_FS_SAVE_DIR="${GAMECORE_SAVES_DIR:-$GAME/save}" NXRT_DISPLAY_WINDOW_MODE=borderless
exec ./pkp --log pkp.log
