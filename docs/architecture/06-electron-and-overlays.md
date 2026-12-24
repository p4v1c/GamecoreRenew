# 6 — Electron shell & overlays

`electron/` is 447 lines total: `main.js` (390), `preload.js` (23),
`start-ui.sh`. It owns three windows and one subprocess.


## The bezel must outrank the emulator

`alwaysOnTop: true` on its own is Electron's "floating" level, and KWin puts a
window that asked for `_NET_WM_STATE_FULLSCREEN` above it — which is every
emulator launched with `-f`. The bezel then draws *under* the game and only
shows where the emulator happens not to paint.

Measured with Rosalie's Mupen GUI: two 1920x1080 RMG windows on top, and the
bezel visible only in the two vertical strips RMG left untouched — black
everywhere else, which reads as "the overlay is the wrong size" and is not.

`overlayWindow.setAlwaysOnTop(true, 'screen-saver')` is the fix. The same
window still must not use `fullscreen: true` itself, for the reason already
noted above it: a fullscreen window lands in a compositor layer that breaks
per-pixel transparency. Explicit geometry plus the top level gives both.


## Chromium switches, set before anything

```js
app.commandLine.appendSwitch('enable-transparent-visuals')          // X11 per-pixel alpha
app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required')
```

The second one is not cosmetic. Chromium keeps WebAudio suspended until a
"user gesture", and **gamepad buttons do not count** — only mouse and
keyboard. On a controller-only kiosk the UI sounds would stay silent forever.

## The three windows

| Window | Created by | Nature |
|---|---|---|
| main | `createWindow()` (L41) | kiosk, loads `BACKEND_URL` (or `DEV_URL` when `DEV`) |
| overlay | `createOverlayWindow()` (L75) | transparent, frameless, always-on-top, loads `/overlay` |
| HUD toast | `showHudToast()` (L142) | transparent, always-on-top, `data:` URL, auto-closes after `HUD_TOAST_MS` (10 s) |

All three use `nodeIntegration: false`, `contextIsolation: true`. The renderer
reaches Electron only through `preload.js`.

### What is on the screen while the box starts

`createWindow()` runs FIRST, before the backend is waited for, and its first
document is `electron/boot/boot.html` — from disk, with no backend, no network
and no bundle. The window is created `show: false` and presented on
`ready-to-show`, so its first visible frame is that document rather than white.

The interface is then loaded into the SAME window (`presentApp()`). Not a
second window: the frame between two documents is painted with the window's own
`backgroundColor`, which is the ground the boot screen uses, whereas two
windows would leave the compositor to decide which is on top and which has the
pad — neither of which is this code's decision.

The boot screen is deliberately still, and has no JavaScript. The theme's own
animation plays a few seconds later and holds its last frame until the
interface is ready; two animations back to back read as a stutter, not as a
start.

### The boot, and what ends it

`waitForBackend()` polls `GET /api/ready` and creates the window only once it
answers 200. There is deliberately no deadline that gives up and carries on:
carrying on means a dashboard built from nothing. `BACKEND_PATIENCE_MS` (20 s)
ends the silence, not the wait — the boot moves to `RECOVERING`, says so, and
slows its polling.

The renderer then sends `boot:ready` when the interface is worth looking at.
Both halves are facts; neither is a timer.

A renderer that dies or a main window that closes goes through `recover()`: the
boot screen again, then the interface, three times in ten seconds at most. It
listens to the window itself, not to `window-all-closed`: the launch cover's
hidden window outlives it, so that event never comes.

An error nobody caught goes to the journal (`uncaughtException`, here and in the
Browser's `main.js`). Electron's own answer is a modal box: no pad closes it, and
a stop waited for it until systemd killed the shell.

The old `splashHoldMs()` held the splash's first black frame for 4 s whenever
uptime was under 180 s, while X switched the mode and the TV re-synced HDMI. It
is gone: the splash holds its last frame instead, for exactly as long as the
interface behind it is not ready.

## The preload bridge — `preload.js`

The methods on `window.gamecore` (plus `appMode`, true when console mode is off, and the boot ones: `bootBackground`, `bootReady`, `setUiScale`, and `sessionScreen`):

```js
reboot()  shutdown()  quit()
overlayStart(system_id)  overlayStop(system_id)
coverShow(data)  coverHide()
batteryToast(data)  controllerToast(data)
onOverlayShow(cb)  onOverlayHide(cb)  onOverlayWaiting(cb)  onResume(cb)
onCoverGame(cb)  onCoverLeave(cb)  onCoverReset(cb)   (each returns its unsubscribe)
```

Typed for the UI in `frontend/src/gamecore.d.ts` (`GamecoreAPI`, `OverlayData`).
Every call is a one-way `ipcRenderer.send` except the four `on*` listeners.

## IPC handlers in `main.js`

| Channel | Handler |
|---|---|
| `system:reboot` | `exec('sudo systemctl reboot')` (`electron/power.js`) |
| `system:shutdown` | `exec('sudo systemctl poweroff')` (`electron/power.js`) |
| `system:quit` | `app.quit()` |
| `overlay:start` | `loadOverlayConfig()` → `startOverlayMonitor()` |
| `overlay:stop` | `stopOverlayMonitor()` + `destroyOverlayWindow()` |
| `notify:battery` | `showBatteryToast(data)` |
| `notify:controller` | `showHudToast(...)` |
| `cover:show` / `cover:hide` | the launch cover (`electron/cover.js`), below |

`powerMonitor` `resume` (`electron/power.js`, `watchResume`, registered with the IPC by `register()` and subscribed once the app is ready): unless a session
owns the screen, the main window is set fullscreen again, shown and focused,
then gets `power:resume` (the renderer covers itself in black, `onResume`) and a
full repaint (`webContents.invalidate()`): the frame kept from before the sleep
comes back with regions gone black.
Rest mode itself is the backend's (`POST /api/power/rest`), not an IPC.

`electron/app-mode.js` holds what differs as an application (`GAMECORE_CONSOLE_MODE=0`,
[§1](01-runtime-topology.md#console-mode-off-an-application)): the window closed by the
desktop quits instead of being rebuilt, and a second start brings it to the front,
unless a session owns the screen.

## HUD toasts and untrusted text

`showHudToast({icon, title, body, accent})` builds an HTML string for a
`data:` URL. Its inputs come from the renderer, which got them from WebSocket
broadcasts — including `POST /api/addons/notify` (reachable by any addon) and
**Bluetooth device names**. Two guards exist for that reason:

| Function | Guard |
|---|---|
| `escHtml(s)` (L131) | escapes anything interpolated into markup |
| `safeColor(c)` (L138) | the accent lands inside `style=""`, so it is only ever accepted as a plain colour token |

Never interpolate a broadcast string raw into that template.

## The launch cover

`electron/cover.js`, registered by `main.js` like `power.js`. A window over the
emulator from the spawn until the game really runs, so RPCS3's shader and SPU
cache screens, Ryujinx's PTC screen and the like never show.

| Who | What |
|---|---|
| `backend/services/launch_ready.py` | decides: `game:loading` before the spawn, `game:ready` on the pack's signal (`launch.ready`, [10](10-catalog-and-install.md#launchready--the-launch-cover)), then once the game's window fills the screen and draws its first frame, or with `handOver: black` goes black (`window_black.py`) |
| `frontend/src/hooks/useLaunchCover.ts` | relays both to `coverShow` / `coverHide` |
| `electron/cover.js` | owns ONE window, made hidden once the interface is up (`warm()`, on `boot:ready`: earlier, the backend is not there to serve its page) and reused (a window made at launch spent the first second loading the bundle, and the emulator could map first). A page that failed to load or died is made again at the next launch: `cover:game` hands it the game, `cover:reset` blanks it when it is hidden again. The bezel's recipe (transparent, frameless, `setAlwaysOnTop(true, 'screen-saver')`, explicit geometry from `overlayBounds()`), **not focusable** and shown with `showInactive()`, so the emulator keeps the keyboard and the pads; `moveTop()` over any window created after it (bezel, HUD) |
| `frontend/src/components/LaunchCover/` | the page at `/cover`: transparent until its art is decoded, then fades in once; on `cover:leave` the art goes to black, then the black opens on the game; `FADE_MS` later the window is hidden and reset |

Every launch raises it (a pack with no `ready` until its window fills the screen). It always comes down: on the signal (and its hand-over to black, then fullscreen); at the pack's `timeoutSec` ceiling (the
backend's `game:ready` `reason: timeout`); when the launch fails or the game
ends (`game:failed`, `game:finished`); when the interface takes the screen back
(`shell:session-screen` false, a suspend); when it finds the backend again
(`game:running`); and, if every message was lost, on
its own timer, the ceiling plus `SAFETY_MS`. The ceiling is a safety net, never
the mechanism: the owner rejects delays tuned on one machine.

Only the start is covered. A shader RPCS3 compiles mid-game still shows its
notice.

## The overlay monitor subprocess

```mermaid
sequenceDiagram
    participant el as main.js
    participant mon as overlay_monitor.py
    el->>el: loadOverlayConfig() ← config/overlays.json
    el->>mon: spawn(python, [script])
    el->>mon: stdin {"cmd":"watch","system_id":…,"config":{…}}
    loop until watch_timeout_s
        mon-->>el: {"event":"window:waiting"}
    end
    mon-->>el: {"event":"window:ready","rect":{x,y,w,h}}
    el->>el: handleMonitorEvent() → createOverlayWindow()
    mon-->>el: {"event":"window:closed"}
    el->>el: destroyOverlayWindow()
```

| Function | Role |
|---|---|
| `loadOverlayConfig()` (L212) | reads `config/overlays.json` |
| `startOverlayMonitor()` (L222) | `spawn(python, [script])`, wires stdout |
| `stopOverlayMonitor()` (L255) | sends `{"cmd":"stop"}` and reaps |
| `handleMonitorEvent(msg)` (L265) | dispatches `window:ready` / `waiting` / `closed` / `error` to the windows |

A subprocess rather than a module because the watcher blocks on X11 and must
not be able to wedge the Electron main thread. One JSON object per line, both
directions.

## The gamepad browser

`electron/browser/` is a second Electron app, run by the backend on the UI's own
Electron: the Browser tile, the Wi-Fi sign-in page and Discord. `main.js` opens
one fullscreen window holding `host.html`, which holds the page in a `<webview>`.
`host.js` turns the pad into a cursor, a scroll wheel, clicks and a virtual
keyboard (`clavier-ps5.js`); `guest-preload.js` runs in every page and reports
when a text field takes the focus. R3 asks it what the field holds before the
keyboard opens: a chat empties its box without an event once a message is sent.

`pointer.js` sends the cursor's moves and clicks through DevTools' `Input`
domain, opened on GameCore's own window. `<webview>.sendInputEvent` reaches the
page's process only, and a frame from another site (a captcha, a video) runs in
another one: the click was lost. The router behind `Input` looks at the position
alone, so `pointer.js` does the rest of what a mouse does: a drag stays with
whoever was pressed, and the page is told when the cursor goes into a frame. It
tells `host.js` where a press landed: a page often takes the focus back to its
own field after a captcha, and that must not bring the keyboard up over it.
What `host.html` draws over the page needs `pointer-events: none`, or it takes
the click. If DevTools cannot be opened, events go the old way.

The preload runs in the page's frames too, for one thing: it refuses the drag
that Chromium starts when a link, a picture, selected text or a `draggable`
element is pulled. That drag is the desktop's, and only a real mouse ends it:
until then the page gets no click, even reloaded. Refused, the press stays a
click, which it nearly always is with a stick that still drifts. It costs about
2 MB for each frame of a page. A frame with no address, as adverts are, gets no
preload: the page it belongs to refuses the drag there, once the cursor enters.

`permissions.js` answers every permission request, in every mode. Electron
grants them all when nobody does, the microphone and the camera included. A page
gets fullscreen, pointer lock, protected video, writing to the clipboard and
storage, and nothing else. It also keeps the pages of the internet off this box's
own services ([SECURITY](../SECURITY.md)).

`links.js` opens a link that asks for a new window in the same view, since a pad
cannot change windows. It has to follow a press, within 5 s, and one press opens
one page: anything else is an advert, and it would replace what is being read. A
form sent to a new window loses its data, and a sign-in that reports back to the
page that opened it does not complete. The `<webview>` needs `allowpopups`, or
Electron drops the request before `main.js` hears of it.

`dialogs.js` keeps a page from opening a dialog of the desktop, which a pad can
neither answer nor close. `alert()` and `confirm()` are asked in the browser's own
window (✕ accepts, ○ refuses): a hotel's sign-in page uses them. A download, a file
to send and `print()` have no answer there, so they are refused, the first two with
a message. DevTools holds the file pickers and runs `REFUSED` in every frame before
its first script, one without an address included, where no preload runs: nothing
prints, no page closes the view, and a video put in a small window over the console
is taken back. A page that asks to stay (`beforeunload`) is left all the same:
Electron asks nothing and stays, so Back and the address bar did nothing.

A list or a date opens in a window that the cursor cannot reach: the d-pad chooses
and ✕ accepts, and the browser says so. A page that cannot be reached is said until
one comes, with the buttons that try again.

### Discord mode

`--discord` keeps the same window on Discord, driven by
[`services/discord.py`](04-backend-services.md#discordpy--discord-over-the-game).
`discord.js` holds what differs:

- **Its own profile**, `~/.config/gamecore-discord`, where the sign-in lives.
  Two processes on one profile lose what the second one saves.
- **Hidden, never closed.** A closed window ends the call. Hidden, the page
  stops drawing and stops reading the pad, and the sound goes on. Shown again, it
  ignores a button that is already down: it was pressed for the game.
- **The call goes before the game.** `soundFirst()` gives the process that plays
  it real-time priority, on top of what Chromium asks for itself; see
  [who goes first](04-backend-services.md#the-call-goes-before-the-game).
- **It stays on Discord.** Another page in the view would end the call, so links
  out of it and new windows are refused with a message. Frames inside
  Discord (captchas, video embeds) may load other sites.
- **The microphone is allowed, for Discord's own pages only.** Never the camera.
- **The screen can be shared, the game included.** There is no picker, which no
  pad could answer: the page gets the whole screen the window is on. Only
  Discord's own page may ask, never a frame, within 5 s of a press on it, one
  share for one press. `permissions.js` checks all of that, because the older way
  to capture a screen (`chromeMediaSource`) asks nothing else. It goes on while
  Discord is hidden. Chromium encodes it on the processor: 720p took one and a
  half cores on a busy laptop.
- **Its sound is all that the console plays, except Discord.** Chromium could only
  take everything, and friends would hear themselves. `share-sound.js` adds one
  PipeWire input while a screen is shared, links every program to it once a
  second, Discord's own processes left out, and `guest-preload.js` adds it to
  what Discord captures. A suspended game is unlinked: one that speaks to PipeWire
  itself would hold up the others. The voice still goes through the microphone;
  a console that has none does not get this input instead. Without PipeWire, the
  screen goes without sound. If PipeWire restarts, the shared sound stops, and
  Chromium finds no sound device any more: Discord has to be started afresh.
- **○ is Escape, △ is Enter, □ is a right click** (a person's volume in a call
  is only in that menu). Finishing a message on the virtual keyboard sends it.
  The keyboard opens when the box itself was clicked: Discord moves the focus
  there on every channel opened.
- **It recovers by itself**, since no button reloads the page. Discord that cannot
  be reached is tried again every 5 s; a page that crashes ends the process, so
  the game comes back and the next opening starts afresh.

It leaves with `app.exit()` when stdin closes: Discord in a call answers a
polite quit with "are you sure?".

## Backend fallback

| Function | Role |
|---|---|
| `backendAlive()` (L328) | probes `BACKEND_URL` |
| `startBackend()` (L334) | spawns uvicorn **only if nothing answers** |

On a real box the systemd unit owns the backend and this never fires. It
exists so `npx electron .` works on a dev machine with nothing else running.

## `start-ui.sh`

Run by `gamecore-ui.service` before Electron. It:

1. exports `XDG_RUNTIME_DIR` — without it Chromium has **no audio at all**
   under a systemd service (emulators are unaffected, Flatpak sets it);
2. probes `:1`, `:0`, `:2` with `xdpyinfo` to find the live X display;
3. locates the matching `XAUTHORITY` cookie under `/run/user/<uid>/xauth_*`,
   falling back to `~/.Xauthority`;
4. sets the console's screen mode (`gamecore-xsetup`), except as an application.

## Overlay geometry

`config/overlays.json` per system — `wm_class` (the match list),
`window_rect`, `overlay_asset`, `hole`, `watch_timeout_s`. Full schema in
[7](07-config-and-data.md#configoverlaysjson). Recipes for cutting the hole
are in the main `README.md`.

The JSON `hole` is no longer what gets drawn. It is the fallback for a system
whose PNG is missing, and nothing else — see below.

## Which bezel, and where its hole is

`services/bezels.py` resolves a cascade, Batocera-style:

| level | source |
|---|---|
| `game` | `<DATA>/assets/overlays/<system_id>/<rom>.png` |
| `console` | `<DATA>/assets/overlays/<system_id>.<console_id>.png` |
| `system` | `<DATA>/assets/overlays/<system_id>.png` |
| `declared` | the `hole` of `config/overlays.json`, no artwork |
| `none` | nothing is drawn — **not** a frame |

`chosen` and `off` sit in front of all of it: the player's own answer, set from
the library with Options (≡) and stored in `<DATA>/config/bezel-choices.json`.

### The console bezels this repository ships

Three, for mGBA: `mgba.gb.png` and `mgba.gbc.png` at 10:9, `mgba.gba.png` at
3:2. Drawn by `scripts/make-console-bezel.py` rather than downloaded —
community packs are other people's box art and logos, which GameCore does not
host, ship in the ISO, or fetch unasked, the same posture it takes with BIOS
files and keys. They are a gradient and a bevel, deliberately plain enough that
replacing them is obviously an improvement.

They reach a **fresh install** and only a fresh install: `assets/overlays/` is
excluded from the OTA rsync *and* from `arch.sh`'s tar, and the `for _keep`
loop copies the directory only when it is absent at the destination. So a
player who already has bezels can never be overwritten by a release — at whole
-directory granularity, which is why there is no per-file conflict to resolve.
The other side of that coin is that an existing box gets them by hand or
through ROM Manager, never automatically.

`scripts/make-console-bezel.py` is stdlib-only for the same reason
`_alpha_bbox` is: no install script puts an imaging library on a box or on a
contributor's machine.

### The console level, and why it is not the system level

One emulator is sometimes several machines. `mgba` runs Game Boy and Game Boy
Color in 10:9 and Game Boy Advance in 3:2 behind one system id; `dolphin` runs
GameCube and Wii. Everything keyed on the system id answered all of them at
once — one PNG, one hole, one ratio, therefore **one drift-correction key**. The
first console played taught the box a rectangle, `for_launch` then set
`"measure": false` because the answer was known, and the other consoles
inherited it permanently. Measured on the reference box: a single `mgba@1:1`
entry of `1234x1080+343+0`, learned from a Game Boy, cutting 193 px off each
side of every GBA game.

Which console a ROM is comes from `services/consoles.py`, reading
`roms.consoles` out of `config/systems.json`. **Declared, never derived**, and
not `scraper.libretro` either — that is libretro's database, which lists two
entries for melonDS's one machine and would rename under us. `.zip` says nothing
about its contents, `.iso` serves GameCube and Wii, and `.rvz` is Dolphin's own
container holding either; `gamemedia/registry.py` carries the scar of guessing.
An extension no console claims resolves to `None` and the cascade stays at the
system level, which is exactly the old behaviour.

`scripts/check-catalog.py` fails the build on a console claiming an extension
`roms.extensions` does not list, or on two consoles claiming the same one.

`config/` is excluded from the OTA rsync, so `roms.consoles` reaches an existing
box only through the `merge_file()` call `update/linux.sh` already makes — same
conservative rule as `libretroSystems`: filled in when the box has none, never
overwritten.

Matching a ROM to a pack filename goes through `bezels.rom_key`, which is
`parse_rom` + `normalize` from `services/gamemedia/parser.py` — the scraper's
vocabulary, not a second regex. `Final Fantasy VII (USA) (Disc 1).chd` has to
reach `Final Fantasy VII (USA).png`, and roughly a third of a real library does
not without it. `backend/tests/test_overlay_naming.py` holds 50 real filenames.

### The hole is measured, not read

Out of the PNG's own alpha channel, by a decoder in `bezels._alpha_bbox`.

`config/` **and** `assets/overlays/` are both excluded from the OTA rsync, so a
wrong `hole` in the shipped JSON can never be corrected on an existing box —
the release carries the fix and the rsync drops it. There was one: `gopher64`
declared `1407x888+258+90` against a PNG transparent over `1440x1080+240+0`.
The PNG is the copy that is actually on the box, so it is the one believed.

Not ImageMagick, though the README's recipe is the right thing to type at a
shell: no install script puts it on a box. All five PNG row filters reference
bytes exactly one pixel away and therefore never cross a channel, so only the
alpha byte is unfiltered — 1.6 s → 0.4 s for a 1920x1080 bezel, cached in
`<DATA>/config/bezel-holes.json` by mtime and size.

### When the emulator disagrees with the hole

`services/bezel_capture.py`. A frame is captured a second into the game, the
drawn region measured out of it, and the hole corrected if the two disagree —
cached per system, console and announced ratio in
`<DATA>/config/bezel-corrections.json`, so a box looks once per console and
then stops. **And it only looks at all when the answer can be seen**: with a
PNG resolved the artwork is drawn edge to edge and the hole only decides the
fallback bars shown when there is no image, so `for_launch` keeps
`measure: false` while an asset exists — the capture is for the declared
frame, the one thing a correction visibly moves. Delete the PNG and measuring
resumes on its own.

The key is `<system>@<ratio>` for a pack that declares no console — eleven of
the thirteen, and every correction on every box that exists, so that string had
to stay byte-identical — and `<system>/<console>@<ratio>` for one that does,
with `-` where the extension did not say which. A pack that gains consoles
therefore leaves its old console-blind entries unreachable rather than deleting
them: reverting the change has to bring a box back exactly as it was.

Most of that module is about refusing to believe the measurement, because a
false correction moves a hole that was right. Two samples 1.5 s apart must
agree; the result must look like letterboxing (centred, even bars); a drift
under 6 px is not written down. **A measurement filling the whole window is
refused even though a stretched emulator really does draw that way** — a bright
splash screen is indistinguishable from one, and believing it would retire a
good bezel permanently.

The X11 capture itself is not covered by any test and cannot be without a
screen and a running emulator.

### Wiring

```
game:started (game_key = the ROM filename)
  → App.tsx → overlayStart(system_id, game_key)
  → main.js  GET /api/overlays/resolve/<system_id>?rom=<game_key>   ← awaited
  → monitor  {"cmd":"watch", config:{…, hole, measure, announced}}
  → monitor  {"event":"window:ready", rect: hole}
  → monitor  {"event":"window:measured", …}  (only when measure)
  → main.js  POST /api/overlays/measured/<system_id>
```

The resolve call is **awaited before the monitor starts**: `window:ready`
arrives as soon as the emulator's window does, and a choice landing after that
draws the previous game's bezel.

Electron asks the backend rather than deciding for itself because the hole
comes out of a PNG's alpha channel — a second decoder in JavaScript would be a
second set of numbers to keep in agreement.

### Packs

`POST /api/overlays/packs/<system_id>` files a downloaded pack into the bezel
directory. The **download is an addon's job** (`p4v1c/gamecore-addons`), never
core's: a Bezel Project pack is gigabytes of other people's box art, and
GameCore does not host it, ship it in the ISO, or fetch it unasked — the same
posture as BIOS files and keys. The source must resolve inside `<DATA>/addons/`,
only `.png` files are copied, and symlinks are skipped rather than followed.

`POST /api/overlays/<system_id>/consoles/<console_id>` deposits a bezel for one
console of a multi-console pack. **A core route rather than a widening of the
addon contract**: ROM Manager is the natural place to offer this — the player is
already looking at their Game Boy games — but `api: 1` says an addon writes
inside its own data directory and nowhere else, and overlays belong to the core.
Opening `assets/overlays/` to addons for one feature would open it to all of
them. So the addon POSTs and the core decides the name and the destination; the
console must be one `roms.consoles` declares, or it is a 404.

`GET /api/overlays/<system_id>/slots` answers what a manager UI needs and
`choices` cannot: every bezel a system *can* have, filled or not, with the
measured hole and its reduced ratio. `choices` is about one game and lists only
what exists, so a console with no bezel is simply absent from it — and from a
browser, an upload that silently failed looks exactly the same.
`DELETE /api/overlays/<system_id>/consoles/<console_id>` is its counterpart:
without it a bezel dropped on the wrong console could be replaced but never
removed, and the cascade would keep resolving it ahead of the system bezel.

Both upload routes now refuse an image with **no transparent area**. It was the
one gap left: magic bytes right, size right, upload completes — and the result
is a rectangle painted over the whole game, with nothing on screen to say so.
`_HOLE_MAX_COVERAGE` catches the opposite end, an image that is all hole, which
is also the shape a truncated download leaves. Note this guards the *route*, not
the filesystem: a PNG copied in by hand is not validated.

Coverage is uneven and worth checking per repository before promising anything:
strong on PSX, N64, GBA and arcade, weak to absent on PS2, GameCube and 3DS.
The five 16:9 systems (PS3, PS4, Switch, Wii U, Xbox 360) have no black bars
and want no overlay at all.
