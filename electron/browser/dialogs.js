'use strict'
/**
 * What a page can make the desktop open and a pad can neither answer nor close.
 * alert() and confirm() are asked in the browser's own window (host.js);
 * save dialogs and file pickers have no answer there, so they are refused.
 * What only the page's own world can give up is taken from it first (REFUSED).
 */
// Run in every page before its own scripts, which can replace all of this: what
// is needed is kept from the start.
const REFUSED = `(() => {
  // Both ways to print.
  const { apply } = Reflect, lower = String.prototype.toLowerCase, run = Document.prototype.execCommand
  window.print = () => {}
  // There is one window: closed by its page, it stayed there and no button worked.
  window.close = () => {}
  Document.prototype.execCommand = function (command, ui, value) {
    command = \`\${command}\`
    return apply(lower, command, []) === 'print' ? false : apply(run, this, [command, ui, value])
  }
  // A page or a video in a small window of its own, over the console for good. A
  // video has several ways to it, its own menu included: it is taken back.
  delete window.documentPictureInPicture
  const back = document.exitPictureInPicture
  addEventListener('enterpictureinpicture', () => apply(back, document, []).catch(() => {}), true)
})()`

function forWindow({ dialog, web, window, say }) {
  // Electron itself calls this for a page's alert() and confirm().
  dialog.showMessageBox = async (...args) => {
    const { message, buttons } = args.at(-1)
    const ok = await window.executeJavaScript(`gcbAsk(${JSON.stringify(message)}, ${buttons.length > 1})`)
    return { response: ok ? 0 : 1, checkboxChecked: false }
  }
  web.on('will-download', (e) => { e.preventDefault(); say('Téléchargement impossible sur la console') })
}

function forPage(guest, say) {
  // "Leave this page?" is never asked: Electron stays, and no button left it.
  guest.on('will-prevent-unload', (e) => e.preventDefault())
  const devtools = guest.debugger
  // In the page and, as `frame`, in each frame of another site. A preload would not
  // do: it never runs in a frame without an address, which could print.
  const watch = (frame) => {
    // `{}`: without its parameters, Electron does not see the frame that comes after.
    const send = (method, params = {}) => devtools.sendCommand(method, params, frame).catch(() => { /* gone already */ })
    send('Page.enable')
    send('Page.setInterceptFileChooserDialog', { enabled: true })
    send('Page.addScriptToEvaluateOnNewDocument', { source: REFUSED })
    // Told to wait for us, such a frame never started.
    send('Target.setAutoAttach', { autoAttach: true, waitForDebuggerOnStart: false, flatten: true, filter: [{ type: 'iframe' }] })
  }
  devtools.attach('1.3')
  devtools.on('message', (_e, method, params) => {
    if (method === 'Page.fileChooserOpened') say('Envoi de fichier impossible sur la console')
    if (method === 'Target.attachedToTarget') watch(params.sessionId)
  })
  watch()
}

module.exports = { forWindow, forPage }
