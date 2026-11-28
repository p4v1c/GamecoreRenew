#!/bin/sh
# mkw-recomp: Mario Kart World (Switch 2) recompiled natively, set up once from
# the player's 1.0.0 or 1.8.0 dump into $GAME (steps/install-ports.sh prints how).
# Saves: $GAME/profile for the primary profile; another GameCore profile gets
# its own folder through GAMECORE_SAVES_DIR -> MKW_PROFILE_DIR.
GAME=@RECOMP@/MarioKartWorld/game
export MKW_GAME_DIR="$GAME" MKW_START_SCREEN=skip MKW_FULLSCREEN=1 MKW_UPDATE_CHECK=0
[ -n "${GAMECORE_SAVES_DIR:-}" ] && export MKW_PROFILE_DIR="$GAMECORE_SAVES_DIR"
# The built game (start screen compiled in) once setup made it, else the AppImage.
[ -x "$GAME/mkw" ] && exec "$GAME/mkw"
exec @RECOMP@/MarioKartWorld/mkw-recomp.AppImage
