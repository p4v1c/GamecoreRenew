#!/usr/bin/env bash
# The browser runs on GameCore's own Electron: nothing to download, but the
# arch.sh npm step that provides it is a warn, not a failure. Without this
# check a box where it failed gets a tile that opens nothing and says nothing.
set -uo pipefail
BIN="$GAMECORE_PATH/electron/node_modules/electron/dist/electron"
APP="$GAMECORE_PATH/electron/browser"
# A first install gets here before that step: nothing to check yet.
[[ -d "$GAMECORE_PATH/electron/node_modules" ]] || { echo "browser: Electron comes later in this install"; exit 0; }
[[ -x "$BIN" ]] || { echo "Electron missing at $BIN — rerun the installer's Electron step" >&2; exit 1; }
[[ -f "$APP/main.js" ]] || { echo "browser app missing at $APP" >&2; exit 1; }
echo "browser: Electron $("$BIN" --version 2>/dev/null || echo '?') ready"
