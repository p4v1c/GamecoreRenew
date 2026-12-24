'use strict'
/**
 * The browser's Discord mode (`--discord`): one window that the backend shows
 * and hides (backend/services/discord.py), so a call outlives the trip back to
 * the game. Orders are lines on stdin; its end means the backend is gone.
 *
 * Dependencies are handed in, so the tests can load this without Electron.
 */
const { execFile } = require('child_process')
const path = require('path')
const readline = require('readline')

// Discord sends a box that is not signed in from here to its login page.
const START = 'https://discord.com/app'
// Must match PREFIX in backend/services/discord.py.
const PREFIX = 'gamecore-discord:'
// What Chromium asks for its own audio threads.
const SOUND_PRIORITY = '8'
const SOUND_CHECK_MS = 2000

function isDiscord(url) {
  try {
    const { protocol, hostname } = new URL(url)
    return protocol === 'https:' && (hostname === 'discord.com' || hostname.endsWith('.discord.com'))
  } catch { return false }
}

/** 'in' or 'out', from the page Discord is on; null when it does not say. */
function account(url) {
  if (!isDiscord(url)) return null
  const { pathname } = new URL(url)
  if (pathname.startsWith('/channels')) return 'in'
  return /^\/(login|register)\b/.test(pathname) ? 'out' : null
}

/** Its own profile: two processes on one lose what the second one saves. */
function prepare(app) {
  app.setName('gamecore-discord')
  app.setPath('userData', path.join(app.getPath('appData'), 'gamecore-discord'))
  // A call must ring before anything was clicked.
  app.commandLine.appendSwitch('autoplay-policy', 'no-user-gesture-required')
}

function drive({ app, win, save, input = process.stdin, output = process.stdout }) {
  let quitting = false
  const tell = (...words) => output.write(`${PREFIX} ${words.join(' ')}\n`)

  app.on('before-quit', () => { quitting = true })
  // Hidden, never closed: closing would end the call. The backend does the
  // hiding, because it is the one that knows about the game underneath.
  win.on('close', (e) => {
    if (quitting) return
    e.preventDefault()
    tell('close')
  })
  // Options + Share, held: the page resolves this promise (host.js, leave()).
  const awaitLeave = () => win.webContents
    .executeJavaScript('new Promise((done) => { window.gcbLeave = done })')
    .then(() => { tell('close'); awaitLeave() })
    .catch(() => { /* the page is gone; the next load asks again */ })
  win.webContents.on('did-finish-load', awaitLeave)
  readline.createInterface({ input })
    .on('line', (order) => {
      if (order === 'show') { win.show(); win.focus(); tell('shown') }
      else if (order === 'hide') win.hide()
    })
    .on('close', () => {
      // `exit`, not `quit`: Discord in a call answers a quit with "are you sure?".
      quitting = true
      save()
      app.exit(0)
    })
  return tell
}

/** Keep the view on Discord: any other page in it would end the call. */
function confine(guest, { tell, refused, crashed }) {
  const moved = (_e, url) => { const now = account(url); if (now) tell('account', now) }
  guest.on('did-navigate', moved)
  guest.on('did-navigate-in-page', moved)
  // Frames are left alone: captchas and video embeds live on other sites.
  const stay = (e, url) => {
    if (e.isMainFrame === false || isDiscord(url)) return
    e.preventDefault()
    refused()
  }
  guest.on('will-navigate', stay)
  guest.on('will-redirect', stay)
  guest.setWindowOpenHandler(() => { refused(); return { action: 'deny' } })
  guest.on('render-process-gone', crashed)
}

/**
 * Chromium asks for real time for the thread that decodes the call, not for the
 * one that hands it to PulseAudio: the voices broke up behind a busy game. Its
 * later threads inherit it. Without the right (backend/services/discord.py),
 * chrt fails and nothing changes.
 */
function soundFirst(app, { run = execFile, every = SOUND_CHECK_MS } = {}) {
  let raised = 0
  const look = () => {
    // It starts with the first sound, and again after a crash.
    const pid = app.getAppMetrics().find((p) => p.serviceName === 'audio.mojom.AudioService')?.pid
    if (!pid || pid === raised) return
    raised = pid
    run('chrt', ['--rr', '--all-tasks', '--pid', SOUND_PRIORITY, String(pid)], () => {})
  }
  return setInterval(look, every)
}

/**
 * What a page that may share the screen gets (permissions.js): all of it, so
 * the game is seen. No pad could answer a picker.
 *
 * The sound comes another way (share-sound.js); here it only has to be ready.
 */
function shareScreen(session, { win, screen, desktopCapturer, startSound }) {
  session.setDisplayMediaRequestHandler(async (request, answer) => {
    if (request.audioRequested) await startSound()
    const { id } = screen.getDisplayMatching(win.getBounds())
    const screens = await desktopCapturer.getSources({ types: ['screen'], thumbnailSize: { width: 0, height: 0 } }).catch(() => [])
    const video = screens.find((s) => s.display_id === String(id)) || screens[0]
    answer(video ? { video } : null)
  })
}

module.exports = { START, isDiscord, account, prepare, drive, confine, shareScreen, soundFirst }
