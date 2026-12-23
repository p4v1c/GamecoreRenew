'use strict'
const { contextBridge, ipcRenderer, webFrame } = require('electron')

/**
 * The colour the box is booting to — the active theme's, decided by main.js
 * from the manifest on disk and handed over as a window argument.
 *
 * An argument rather than an IPC round trip: the interface's own cover is
 * drawn on its first render, and a value that arrives a round trip later
 * arrives after the frame it was needed for.
 */
const BOOT_BG = (process.argv.find(a => a.startsWith('--gamecore-boot-bg=')) || '')
  .slice('--gamecore-boot-bg='.length) || null

/** `ipcRenderer.on` that hands back its own unsubscribe. */
function listen(channel, fn) {
  ipcRenderer.on(channel, fn)
  return () => ipcRenderer.removeListener(channel, fn)
}

contextBridge.exposeInMainWorld('gamecore', {
  /** `null` outside Electron and on an older shell: callers fall back. */
  bootBackground: BOOT_BG,

  /** True when GameCore is an application on a desktop, not the PC's console. */
  appMode: process.argv.includes('--gamecore-app'),

  // The host, once it has something worth looking at. One signal, sent once,
  // decided in frontend/src/lib/boot.ts — never by a theme and never by a
  // timer. See the `boot:ready` handler in main.js.
  bootReady: (payload) => ipcRenderer.send('boot:ready', payload || {}),
  // Settings → Display → Scale: interface size on this screen. A page zoom,
  // so every theme reflows instead of being cropped. Bounded here too — a
  // factor from nowhere must not make the interface unusable.
  setUiScale: (factor) => {
    const n = Number(factor)
    if (n >= 0.5 && n <= 2) webFrame.setZoomFactor(n)
  },
  reboot:   () => ipcRenderer.send('system:reboot'),
  shutdown: () => ipcRenderer.send('system:shutdown'),
  quit:     () => ipcRenderer.send('system:quit'),

  // Overlay control. `game_key` is the ROM filename the launcher recorded —
  // it is what picks the per-game bezel out of a pack, and omitting it is a
  // launch that silently gets the system bezel instead.
  overlayStart: (system_id, game_key) =>
    ipcRenderer.send('overlay:start', { system_id, game_key }),
  overlayStop:  (system_id) => ipcRenderer.send('overlay:stop',  { system_id }),

  /**
   * Whether a session owns the screen. Told from the same value the input
   * guard reads, so the window and the pad can never disagree.
   *
   * Not part of the overlay: a system with no bezel gets no overlay at all,
   * and that is exactly the case where a resumed game stayed behind the
   * interface — nothing had hidden it.
   */
  sessionScreen: (owned) => ipcRenderer.send('shell:session-screen', { owned: !!owned }),

  // Alert HUD — shown over fullscreen games where the UI is hidden
  batteryToast:    (data) => ipcRenderer.send('notify:battery', data),
  controllerToast: (data) => ipcRenderer.send('notify:controller', data),

  // Overlay events (main → renderer)
  onOverlayShow:    (cb) => ipcRenderer.on('overlay:show',    (_, d) => cb(d)),
  onOverlayHide:    (cb) => ipcRenderer.on('overlay:hide',    (_, d) => cb(d)),
  onOverlayWaiting: (cb) => ipcRenderer.on('overlay:waiting', (_, d) => cb(d)),

  // The launch cover (electron/cover.js): up on `game:loading`, down on
  // `game:ready`, both relayed from the websocket by the interface.
  coverShow: (data) => ipcRenderer.send('cover:show', data || {}),
  coverHide: () => ipcRenderer.send('cover:hide'),
  // The cover's window is reused across launches: each returns its unsubscribe.
  onCoverGame:  (cb) => listen('cover:game',  (_, d) => cb(d || {})),
  onCoverLeave: (cb) => listen('cover:leave', () => cb()),
  onCoverReset: (cb) => listen('cover:reset', () => cb()),

  // The machine woke from sleep (electron/power.js)
  onResume: (cb) => ipcRenderer.on('power:resume', () => cb()),
})
