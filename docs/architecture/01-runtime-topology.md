# 1 — Runtime topology

What runs, where it listens, who starts it, and in what order.

## The four processes

| Process | Started by | Listens | Owns |
|---|---|---|---|
| **Backend** | `gamecore-backend.service` (system unit) | `127.0.0.1:8765` | the emulator process, playtime DB, covers, standby, evdev |
| **Electron** | `gamecore-ui.service` (system unit) | — | the kiosk window, the bezel overlay, HUD toasts |
| **overlay_monitor** | Electron, `spawn()` | — | one X11 window watch, JSON-lines on stdio |
| **The emulator** | Backend, `create_subprocess_exec` | — | its own process group |

Plus, out of band:

| Process | Unit | Listens |
|---|---|---|
| rom-manager | `gamecore-addon-rom-manager.service` (**user** unit) | `127.0.0.1:8770` |
| rpcs3-manager | `gamecore-addon-rpcs3-manager.service` | `127.0.0.1:8771` |
| save-manager | `gamecore-addon-save-manager.service` | `127.0.0.1:8772` |
| bios-manager | `gamecore-addon-bios-manager.service` | `127.0.0.1:8773` |
| Caddy | `caddy.service` | `:8443` — **the only LAN-facing port** |

Ports 8770-8799 are reserved for addons. Vite (`:5173`) exists in development
only.

## The shape of it, including the sandbox boundary

```mermaid
flowchart TB
    tv["TV — physical access<br/><i>this is the trust boundary</i>"]
    lan["LAN client (phone, PC)"]

    subgraph box["the box"]
        subgraph host["host processes — all bound to 127.0.0.1"]
            be["<b>backend</b> :8765<br/>gamecore-backend.service<br/>REST · WebSocket · serves frontend/dist"]
            el["<b>Electron</b><br/>gamecore-ui.service<br/>kiosk window · overlay · HUD"]
            mon["overlay_monitor.py<br/>JSON-lines on stdio"]
            addons["addons :8770-8773<br/><i>systemd user units</i>"]
            caddy["<b>Caddy</b> :8443<br/>TLS + shared password<br/><i>the only LAN-facing port</i>"]
        end

        subgraph sandbox["Flatpak sandbox — a different filesystem view"]
            emu["<b>the emulator</b><br/>own process group"]
        end
    end

    el -->|"http://localhost:8765"| be
    el -->|spawn| mon
    el --> tv
    be -->|"spawn · killpg"| emu
    be -.->|"WebSocket events"| el
    addons -->|"POST /api/addons/notify"| be
    lan -->|https| caddy
    caddy -->|forward_auth| be
    caddy --> addons
    caddy -. "/api/* → 403" .-> be

    style sandbox stroke-dasharray: 6 4,stroke:#b3261e,stroke-width:2px
    style caddy stroke-width:2px
```

**The dashed box is the part that catches people out.** The emulator does not
share the backend's filesystem view: it sees only what its Flatpak permissions
grant. That is why the installer adds `--filesystem` for the ROM directory and
`--device=all` for controllers per app, why a config written to
`~/.var/app/<id>/…` is the emulator's real config and one written elsewhere is
not, and why `flatpak kill <app-id>` has to come before any signal — a signal to
the wrapper never reaches inside.

**Everything except Caddy binds `127.0.0.1`.** The TV reaches the backend over
loopback with no authentication at all: physical access *is* the trust boundary.
The LAN only ever sees Caddy, and `/api/*` is 403 through it. If you add an
endpoint, assume the LAN can never call it — and see [9](09-gotchas.md) for why
"not LAN-exposed" still is not "not reachable" on a box that runs browsers.

## Boot sequence

```mermaid
sequenceDiagram
    participant sd as systemd
    participant be as backend
    participant el as Electron
    participant ui as React

    sd->>be: start gamecore-backend.service
    be->>be: lifespan() → init_db()
    be->>be: create_task ×4<br/>gamepad_monitor · battery · standby · prefetch
    Note over be: uvicorn now serving 127.0.0.1:8765
    sd->>el: start gamecore-ui.service (after display-manager)
    el->>el: backendAlive()? else startBackend()
    el->>el: createWindow() → loadURL(localhost:8765)
    be-->>ui: frontend/dist (SPA)
    ui->>be: WS /ws  +  GET /api/systems, /api/sysinfo…
    Note over ui: Splash plays while data loads,<br/>then Home is already populated
```

`backend/main.py:lifespan()` is the single place background tasks are created
and cancelled:

```python
monitor_task  = asyncio.create_task(gamepad_monitor.run())
battery_task  = asyncio.create_task(battery.run())
standby_task  = asyncio.create_task(standby.run())
prefetch_task = asyncio.create_task(prefetch.run())
```

Electron's `startBackend()` is a **fallback for development only**: on a
managed box systemd owns the backend, and Electron never competes for the port.
"Managed" is read from `INVOCATION_ID`, which systemd sets in every service it
runs — `start-ui.sh` is the unit's `ExecStart`, so Electron inherits it.
`GAMECORE_MANAGED` overrides it either way.

## When the interface appears

Nothing is timed. The shell waits on `GET /api/ready` — 200 once the backend's
required startup is done, 503 with the outstanding step until then — and the
interface then tells the shell it is worth looking at through `boot:ready`
(`electron/preload.js`), decided in the host by `frontend/src/lib/boot.ts`:
the theme resolved, the dashboard's own data settled, "Who's using this
controller?" decided (not asked, or drawn under the splash), and a frame painted.

The states are `STARTING → WAITING_BACKEND → LOADING_UI → PRESENTABLE →
RUNNING`, plus `RECOVERING`. Durations appear in exactly one role: bounding a
failure so it can be reported. Nothing is promoted by a clock.

A fixed 4 s hold used to be appended to the URL whenever the machine had booted
recently (`splashHoldMs()`), so the boot animation would not play against a
screen the TV had not finished re-syncing. The reason was real; the mechanism
was a duration measured on one box and paid by all of them. The splash now
holds its LAST frame until the host says the interface is ready — see
`docs/themes/README.md` §8.

## Who talks to whom

```mermaid
flowchart LR
    ui["React UI"]
    pre["preload.js<br/>window.gamecore"]
    main["Electron main"]
    api["Backend /api"]
    ws["Backend /ws"]
    mon["overlay_monitor"]
    emu["emulator"]
    ev["/dev/input/event*"]

    ui -->|fetch| api
    ws -->|broadcast| ui
    ui -->|contextBridge IPC| pre --> main
    main -->|stdin JSON| mon
    mon -->|stdout JSON| main
    api -->|spawn| emu
    ev -->|evdev| api
    api -->|"POST /api/games/kill"| emu
```

Three separate channels, deliberately:

1. **HTTP `/api`** — request/response, UI-initiated.
2. **WebSocket `/ws`** — backend-initiated push (game started/finished,
   battery, standby, addon notifications).
3. **IPC over `contextBridge`** — UI → Electron only, for things the browser
   cannot do (reboot, show an overlay window). `preload.js` exposes exactly
   ten methods and nothing else; `nodeIntegration` is off.

## Systemd units

`gamecore-backend.service` — system unit, written by `install/arch.sh`:

```ini
Environment=GAMECORE_PATH=/opt/GameCore
ExecStart=/opt/GameCore/.venv/bin/uvicorn backend.main:app --host 127.0.0.1 --port 8765
```

The TheGamesDB key is added as a local drop-in
(`systemctl edit gamecore-backend` → `Environment=THEGAMESDB_API_KEY=…`), never
committed.

On a box with a separate data root — what the ISO produces — the installer adds
a second drop-in, `10-data.conf`, with `Environment=GAMECORE_DATA=/userdata`.
That one variable is the split: `GAMECORE_PATH` is code (root-owned, replaced
wholesale by an OTA), `GAMECORE_DATA` is everything the player accumulates
(`config/`, `emu/`, `assets/overlays/`, `assets/logos/`, `addons/`). When the
drop-in is absent, `backend/services/paths.py` falls back to `GAMECORE_PATH` — the
pre-split single-root layout every older box still runs. The unit drop-in is
the **source of truth** for the data root: `gamecore-ui.service` gets the same
`Environment=` line, and the three consumers that cannot inherit it — the
updater, the `gamecore-addon` CLI, addon units — each read it back from
`systemctl cat gamecore-backend` rather than guessing
([13-release-and-ota.md](13-release-and-ota.md) shows the exact mechanism).
The Flatpak sandbox is the seventh consumer, and the one that fails silently:
each emulator's override must list the data root
(`flatpak override --user --filesystem=/userdata`), or every ROM under it is
"not found" from inside the sandbox while every path check on the host passes
([09-gotchas.md](09-gotchas.md)).

`gamecore-ui.service` — starts `electron/start-ui.sh` after the display
manager. That wrapper is not decoration: it exports `XDG_RUNTIME_DIR` (without
it Chromium has **no audio at all** under a systemd service) and probes
`:1`, `:0`, `:2` with `xdpyinfo` to find the live X display, plus the matching
`XAUTHORITY` cookie under `/run/user/<uid>/`.

Addons are **user** units (`systemctl --user`), so they inherit the graphical
session and stop with it.

`gamecore-wake.service` — oneshot at boot, runs `/usr/local/bin/gamecore-wake-setup`
(source `install/bin/gamecore-wake-setup`): enables USB `power/wakeup` on the
Bluetooth adapter and on USB pads, so Rest mode can be woken by a pad. The
attribute resets at every boot and replug; `/etc/udev/rules.d/90-gamecore-wake.rules`
(source `install/system/90-gamecore-wake.rules`) re-runs the helper for a pad or
adapter plugged in later. `/etc/systemd/logind.conf.d/90-gamecore.conf` (source
`install/system/logind-gamecore.conf`): power key short press = suspend, and
`InhibitDelayMaxSec=15` for the backend's sleep lock. Changed only by a logind
**reload** where logind supports it; never a restart, which would end the
session. Installed by `install/steps/setup-rest-mode.sh`, see
[Rest mode](02-request-flows.md#5b-rest-mode-and-the-wake).

## The session the kiosk runs in

SDDM auto-logs the gaming user into **GameCore's own X11 session**,
`gamecore` (`/usr/share/xsessions/gamecore.desktop`, started by
`install/bin/gamecore-session`), and `gamecore-ui.service` draws the kiosk in
it. The whole stack is X11-only — the bezel overlays, the fullscreen enforcer,
`gamecore-xsetup`'s 1080p pin and the gamepad→keyboard bridge's window
detection all speak X11 — so a Wayland session is not a supported target.

The desktop is the way out, not the host. `install/bin/gamecore-session-select
pick-desktop` ranks the installed sessions (Plasma first, then the other full
desktops, X11 or Wayland); `install/arch.sh` records the winner in
`/var/lib/gamecore/manifest.env` as `DESKTOP_SESSION`, writes `gamecore` into
`/etc/sddm.conf.d/zz-gamecore-autologin.conf` and records that as
`KIOSK_SESSION`. `check-install.sh` reads them back from the manifest rather
than comparing to a literal.

> The kiosk used to be drawn over the Plasma session, and before that over a
> bare openbox session. Why it got a session of its own:
> `docs/reports/boot-console-2026-09-06.md`.

`zz-` in that filename is load-bearing. SDDM reads `/etc/sddm.conf.d/*` in name
order and the **last** `[Autologin]` wins; Manjaro Plasma ships
`kde_settings.conf`, and `k` sorts before `z`. The installer also strips the
competing `User`/`Session`/`Relogin` keys out of that file (keeping a backup in
the manifest directory), because the Login Screen KCM rewrites it whenever
someone opens it.

The console session (`install/bin/gamecore-session`) hands `kwin_x11` a config
directory of its own, `$XDG_RUNTIME_DIR/gamecore/wm`: no window-manager key
bindings, and none of KWin's window animations (`fade`, `glide`, `scale`,
`fullscreen`). The theme draws the handovers; KWin's zoomed and faded the
interface in over them on every suspend, because the kiosk window is unmapped
while a game runs.

`sudo gamecore-session-select desktop` / `… gamecore` chooses the session the
box logs into: it rewrites the auto-login file above and verifies that its own
file is the one SDDM will read. `desktop` goes back to the session the box used
before the console was armed (remembered in `/var/lib/gamecore/`), else to the
ranked pick. `--restart-dm` applies the change now; `--once` (the interface's
Return to desktop) leaves for this session only, and the next boot opens
GameCore again. Arming `gamecore` is refused when no X11 window manager is
installed (`kwin_x11`, `kwin` or `openbox`), unless `--force`: a console with no
window manager looks like it works until the first fullscreen emulator.

Plasma 6.8 no longer has KWin for X11, so `setup-gamecore-session.sh` keeps
`openbox` and `picom` installed. The session takes openbox when it finds no
KWin, and starts picom with it: openbox draws no transparency, and a bezel would
be a black sheet over the game. A bezel may stay behind its game there.

The desktop's "GameCore" icon runs `install/bin/gamecore-launcher` with no
argument: `gamecore-session-select gamecore --restart-dm`, back to the console
session. It used to draw the interface over the desktop, where games failed to
launch; that is now `gamecore-launcher --over-desktop`, for development only.

## Console mode off: an application

`CONSOLE_MODE` is a line of the installer's conf and of
`/var/lib/gamecore/manifest.env`: `1`, the default, is everything above. With `0`
there is no GameCore session, no auto-login, and nothing is enabled at boot or at
sign-in. No line in the manifest means `1`: every box installed before the setting.

`install/bin/gamecore-app` is what the menu entry runs. In order, it:

1. takes a lock. A second start finds it held, touches `app-show` in
   `$XDG_RUNTIME_DIR/gamecore`, and exits; `electron/app-mode.js` raises the window.
   Another program on GameCore's port is said, and nothing starts;
2. writes `session.env`, as `gamecore-session` does, for the backend to read;
3. moves the packs' and addons' user units from the sign-in targets to
   `gamecore-session.target`, and starts that target: the interface and them;
4. starts `gamecore-backend.service`, `caddy.service` if the Caddyfile is ours, and
   `bluetooth.service` if it was off, by exact command lines in
   `/etc/sudoers.d/gamecore-power`;
5. waits until `gamecore-ui.service` has been down for one more look (an update
   restarts it), waits for an update to end, then has the backend close the games
   (`POST /api/power/close`) and stops all it started. Signing out does the same.

The interface and the updater read the mode from `GAMECORE_CONSOLE_MODE`, set in
both units. Changing it is running the installer again, in either direction:
`install/steps/leave-console-mode.sh` takes the console's files away. The installer
refuses `0` for an account without a password, which only the auto-login opens.

## Environment reconstruction

A process started by systemd has no session environment. Two places rebuild it:

- `electron/start-ui.sh` — for the UI itself.
- `backend/services/session.py:_display_env()` — for every emulator:
  `DISPLAY`, `XDG_RUNTIME_DIR`, `DBUS_SESSION_BUS_ADDRESS`, `XAUTHORITY` and
  `SDL_GAMECONTROLLERCONFIG_FILE` → `backend/data/gamecontrollerdb.txt`.
  It also **removes `WAYLAND_DISPLAY`**, or Qt emulators try Wayland and fail
  silently under the unit.

  `DISPLAY` is **probed, not guessed**. `_probe_display()` enumerates the
  sockets in `/tmp/.X11-unix/X*`, and for each one tries every cookie the uid
  owns — `/tmp/xauth_*` (SDDM's X11 session), `/run/user/<uid>/xauth_*`
  (kwin_wayland), `~/.Xauthority` (startx) — plus no cookie at all, running
  `xdpyinfo` until one answers. `:0` is the last-resort fallback if nothing
  does. Hardcoding `:1` was the original bug: a box with both `X0` and `X1`
  has only one that answers, and a wrong `DISPLAY` makes every emulator exit
  instantly with its output on `DEVNULL` — the UI just flashes
  `game:started` → `game:finished`.

  The result is **memoised**: the display does not move during a session, and
  the probe can block for seconds when X is slow to answer. It is recomputed
  after a failed launch (`invalidate_display_cache()`) and whenever the
  session file changes or disappears: a display probed on the desktop kept its
  deleted cookie after the desktop icon brought the console back, and every
  game exited at once.

## Development topology

```bash
uvicorn backend.main:app --port 8765 --reload   # backend
cd frontend && npm run dev                      # Vite :5173
cd electron && ELECTRON_DEV=1 npx electron .    # shell → :5173
```

`DEBUG` exists twice — `backend/config.py` and `electron/main.js:16` — and
must be `false` on a device. `DEV` is `DEBUG && ELECTRON_DEV=1`; only then does
Electron load `:5173` instead of `:8765`.
