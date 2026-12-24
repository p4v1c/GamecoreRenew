// GameCore Browser — a full-screen window; all that the pad does is in host.js.
const { app, BrowserWindow, desktopCapturer, dialog, screen, session } = require('electron')
const path = require('path')
const dialogs = require('./dialogs.js')
const links = require('./links.js')
const permissions = require('./permissions.js')
const pointer = require('./pointer.js')
const { shareSound } = require('./share-sound.js')

// Not in Electron's own error box: no pad closes it.
process.on('uncaughtException', (error) => console.error('[browser] uncaught:', error))

// `--discord`: the same window and pad control, kept on Discord and driven by the backend.
const discord = process.argv.includes('--discord') ? require('./discord.js') : null

if (discord) discord.prepare(app)
else app.setName('gamecore-browser')   // WM_CLASS ≠ firefox : gamepad-tv-bridge stays out of the way
// Without the "Electron/x" token, Google and others serve their normal desktop pages.
app.userAgentFallback = app.userAgentFallback.replace(/\s(Electron|gamecore-\w+)\/\S+/g, '')

const START = discord ? discord.START
  : process.argv.find(a => /^https?:\/\//.test(a)) || 'https://www.google.com/'
// Wi-Fi portal (hotel, train…): GameCore says where to ask whether the Internet is open.
const PORTAL_CHECK = (process.argv.find(a => a.startsWith('--portal-check=')) || '').slice('--portal-check='.length)

app.whenReady().then(() => {
  const web = session.fromPartition('persist:web')
  web.setUserAgent(app.userAgentFallback)
  // GameCore ends a session by killing it: a sign-in that is not on disk is lost.
  setInterval(() => { web.flushStorageData(); web.cookies.flushStore().catch(() => {}) }, 10000)
  let pressed = () => false     // in Discord, just now
  permissions.guard(web, discord?.isDiscord, (url) => !!discord?.isDiscord(url) && pressed())
  permissions.keepOffLoopback(web)
  const win = new BrowserWindow({
    fullscreen: !process.env.GCB_WINDOWED,
    width: 1920, height: 1080,
    show: !discord,
    backgroundColor: '#0b0d12',
    autoHideMenuBar: true,
    webPreferences: { webviewTag: true, contextIsolation: true },
  })
  if (process.env.GCB_DEBUG) win.webContents.on('console-message', (_e, _l, msg) => console.log('[host]', msg))
  const say = (text) => win.webContents.executeJavaScript(`toast(${JSON.stringify(text)}, 3000)`).catch(() => {})
  dialogs.forWindow({ dialog, web, window: win.webContents, say })
  const tell = discord?.drive({ app, win, save: () => web.flushStorageData() })
  discord?.soundFirst(app)
  discord?.shareScreen(web, { win, screen, desktopCapturer,
    startSound: shareSound(() => app.getAppMetrics().map((p) => p.pid)) })

  win.webContents.on('did-attach-webview', (_e, guest) => {
    pointer.throughRouter(win.webContents, guest)
    dialogs.forPage(guest, say)
    if (!discord) return links.openHere(guest)
    pressed = links.presses(guest)
    discord.confine(guest, {
      tell,
      refused: () => say('Link not opened: this window stays on Discord'),
      // The backend gives the game back, and the next opening starts afresh.
      crashed: () => app.exit(1),
    })
  })
  win.webContents.on('will-attach-webview', (_e, prefs, params) => {
    prefs.preload = path.join(__dirname, 'guest-preload.js')   // the only preload allowed in the page
    prefs.nodeIntegration = false
    prefs.nodeIntegrationInSubFrames = true   // no Node there either: it only runs the preload in frames
    prefs.contextIsolation = true
    prefs.spellcheck = false
    params.partition = 'persist:web'
  })

  win.loadFile('host.html', { query: { start: START, portal: PORTAL_CHECK ? '1' : '', discord: discord ? '1' : '' } })
  if (PORTAL_CHECK) watchPortal(win)
})
app.on('window-all-closed', () => app.quit())

// Once the backend sees no portal any more, it says so and closes, as a phone does.
function watchPortal(win) {
  const timer = setInterval(async () => {
    try {
      const r = await (await fetch(PORTAL_CHECK)).json()
      if (r.state !== 'online') return
    } catch { return }   // the backend did not answer this time: tried again
    clearInterval(timer)
    win.webContents.executeJavaScript("window.gcbConnected && window.gcbConnected()").catch(() => {})
    setTimeout(() => app.quit(), 2500)
  }, 3000)
}
