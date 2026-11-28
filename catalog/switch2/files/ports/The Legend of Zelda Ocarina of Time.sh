#!/bin/sh
# Longshot v3.2.0: OoT (Switch 2) recompiled natively. Built from the player's .nup with Longshot's builder.
# The game copies save/ to save-work/ while it runs: both follow the profile.
# gamecore-saves: ~/.local/share/longshot/save
# gamecore-saves: ~/.local/share/longshot/save-work
# Fullscreen, 720p output: game/longshot_options.ini. bin/longshot directly, not
# ./longshot, which reopens the builder AppImage's launcher window.
GAME=@RECOMP@/Longshot/game
cd "$GAME" || exit 1
LONGSHOT_NO_UPDATE_CHECK=1 exec ./bin/longshot
