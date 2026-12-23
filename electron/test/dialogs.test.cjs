/**
 * electron/browser/dialogs.js: nothing a page does may open a desktop dialog,
 * which nobody could answer or close with a pad.
 */
const assert = require('node:assert/strict')
const { EventEmitter } = require('node:events')
const { test } = require('node:test')
const vm = require('node:vm')
const { forWindow, forPage } = require('../browser/dialogs.js')

test('alert() and confirm() are asked in the window, with the text as data', async () => {
  const asked = []
  const dialog = {}
  const window = { executeJavaScript: async (code) => { asked.push(code); return code.includes('Sure') } }
  forWindow({ dialog, web: new EventEmitter(), window, say() {} })

  const ok = await dialog.showMessageBox({}, { message: 'Sure?")+alert(1', buttons: ['OK', 'Cancel'] })
  assert.equal(ok.response, 0)
  assert.equal(asked[0], 'gcbAsk("Sure?\\")+alert(1", true)')
  assert.equal((await dialog.showMessageBox({ message: 'Hello', buttons: ['OK'] })).response, 1)
  assert.equal(asked[1], 'gcbAsk("Hello", false)')
})

test('a download is refused before the desktop asks where to put it, and said', () => {
  const web = new EventEmitter(), said = []
  let refused = false
  forWindow({ dialog: {}, web, window: {}, say: (text) => said.push(text) })
  web.emit('will-download', { preventDefault: () => { refused = true } })
  assert.ok(refused && said.length === 1)
})

/** A page with its DevTools; `sent` is what was asked of them: [method, params, frame]. */
function page() {
  const sent = []
  const devtools = Object.assign(new EventEmitter(), { attach() {}, sendCommand: async (...command) => { sent.push(command) } })
  return { guest: Object.assign(new EventEmitter(), { debugger: devtools }), devtools, sent }
}

test('a file picker is held back, and said', () => {
  const said = [], { guest, devtools, sent } = page()
  forPage(guest, (text) => said.push(text))
  assert.ok(sent.some(([method, params]) => method === 'Page.setInterceptFileChooserDialog' && params.enabled))
  devtools.emit('message', {}, 'Page.frameNavigated')
  assert.equal(said.length, 0)
  devtools.emit('message', {}, 'Page.fileChooserOpened')
  assert.equal(said.length, 1)
})

test('no page prints, closes the view or leaves a video over the console, nor does a frame, of another site or without an address', () => {
  const { guest, devtools, sent } = page()
  forPage(guest, () => {})
  devtools.emit('message', {}, 'Target.attachedToTarget', { sessionId: 'other-site' })
  const asked = (frame) => sent.filter((c) => c[2] === frame).map(([method]) => method)
  assert.deepEqual(asked('other-site'), asked(undefined), 'a frame of another site gets all that the page gets')
  assert.ok(sent.every((c) => c[1]), 'Electron drops the frame after missing parameters')

  const ran = []
  class Document { execCommand(...args) { ran.push(args[0]); return true } }
  const window = { print: () => ran.push('window.print'), close: () => ran.push('window.close') }
  const { source } = sent.find(([method]) => method === 'Page.addScriptToEvaluateOnNewDocument')[1]
  window.documentPictureInPicture = {}
  let entered
  vm.runInNewContext(source, { window, Document, addEventListener: (_name, fn) => { entered = fn },
    document: { exitPictureInPicture: async () => { ran.push('video taken back') } } })
  entered()
  assert.deepEqual(Object.keys(window), ['print', 'close'])
  window.print()
  window.close()
  for (const way of ['print', 'PRINT', { toString: () => 'Print' }]) assert.equal(new Document().execCommand(way), false)
  assert.equal(new Document().execCommand('copy'), true)
  assert.deepEqual(ran, ['video taken back', 'copy'])
})

test('a page that asks to stay is left all the same', () => {
  const { guest } = page()
  forPage(guest, () => {})
  let left = false
  guest.emit('will-prevent-unload', { preventDefault: () => { left = true } })
  assert.ok(left, 'Back and the address bar would do nothing, and nobody would know why')
})
