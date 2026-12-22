// GameCore Browser — fenêtre plein écran ; toute la logique manette vit dans host.js.
const { app, BrowserWindow, session } = require('electron')
const path = require('path')
const permissions = require('./permissions.js')

app.setName('gamecore-browser')   // WM_CLASS ≠ firefox : gamepad-tv-bridge reste en passthrough
// Sans le jeton "Electron/x", Google & co servent la version desktop normale.
app.userAgentFallback = app.userAgentFallback.replace(/\s(Electron|gamecore-browser)\/\S+/g, '')

const START = process.argv.find(a => /^https?:\/\//.test(a)) || 'https://www.google.com/'
// Mode portail Wi-Fi (hôtel, train…) : GameCore passe où demander si Internet est ouvert.
const PORTAL_CHECK = (process.argv.find(a => a.startsWith('--portal-check=')) || '').slice('--portal-check='.length)

app.whenReady().then(() => {
  const web = session.fromPartition('persist:web')
  web.setUserAgent(app.userAgentFallback)
  permissions.guard(web)
  const win = new BrowserWindow({
    fullscreen: !process.env.GCB_WINDOWED,
    width: 1920, height: 1080,
    backgroundColor: '#0b0d12',
    autoHideMenuBar: true,
    webPreferences: { webviewTag: true, contextIsolation: true },
  })
  if (process.env.GCB_DEBUG) win.webContents.on('console-message', (_e, _l, msg) => console.log('[host]', msg))
  win.loadFile('host.html', { query: { start: START, portal: PORTAL_CHECK ? '1' : '' } })
  if (PORTAL_CHECK) watchPortal(win)

  win.webContents.on('did-attach-webview', (_e, guest) => {
    // Pas de nouvelles fenêtres sur une console : target=_blank s'ouvre dans la même vue.
    guest.setWindowOpenHandler(({ url }) => { guest.loadURL(url); return { action: 'deny' } })
  })
  win.webContents.on('will-attach-webview', (_e, prefs, params) => {
    prefs.preload = path.join(__dirname, 'guest-preload.js')   // seul preload autorisé dans la page
    prefs.nodeIntegration = false
    prefs.contextIsolation = true
    prefs.spellcheck = false
    params.partition = 'persist:web'
  })
})
app.on('window-all-closed', () => app.quit())

// Dès que le backend ne voit plus de portail, on le dit et on se ferme : comme un téléphone.
function watchPortal(win) {
  const timer = setInterval(async () => {
    try {
      const r = await (await fetch(PORTAL_CHECK)).json()
      if (r.state !== 'online') return
    } catch { return }   // backend injoignable un instant : on réessaie
    clearInterval(timer)
    win.webContents.executeJavaScript("window.gcbConnected && window.gcbConnected()").catch(() => {})
    setTimeout(() => app.quit(), 2500)
  }, 3000)
}
