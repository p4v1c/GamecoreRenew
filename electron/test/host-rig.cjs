// Run the browser's own scripts, the window's (host.js) and the page's
// (guest-preload.js), without Electron or a display: the pad, the frames and
// the text field are the test's.
const { readFileSync } = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')

function target(extra) {
  const heard = new Map()
  return {
    addEventListener: (name, fn) => heard.set(name, [...(heard.get(name) || []), fn]),
    emit: (name, event = {}) => { for (const fn of heard.get(name) || []) fn(event) },
    ...extra,
  }
}

const element = (extra) => target({
  style: {}, classList: { add() {}, remove() {}, toggle() {} },
  setAttribute() {}, matches: () => false, showPopover() {}, hidePopover() {}, ...extra,
})

const run = (file, globals) => {
  const context = vm.createContext(globals)
  context.window = context
  vm.runInContext(readFileSync(path.join(__dirname, '../browser', file), 'utf8'), context)
}

module.exports = function rig(search = '') {
  const buttons = Array.from({ length: 17 }, () => ({ pressed: false }))
  const sent = []
  const orders = target()
  let next, now = 0

  const field = {
    tagName: 'TEXTAREA', value: '', getAttribute: () => null, contains: () => true,
    getBoundingClientRect: () => ({ left: 0, top: 0, bottom: 0 }),
  }
  const elements = {
    kb: element({ isOpen: false, open(shown) { this.isOpen = true; this.shown = shown } }),
    wv: element({ sendInputEvent: ({ type }) => sent.push(type), send: (channel) => orders.emit(channel) }),
  }
  const document = target({ body: element(), getElementById: (id) => (elements[id] ??= element()) })
  run('host.js', {
    document, URLSearchParams, location: { search }, innerWidth: 1920, innerHeight: 1080, console,
    performance: { now: () => now }, setTimeout() {}, clearTimeout() {}, addEventListener() {},
    navigator: { getGamepads: () => [{ timestamp: 0, axes: [], buttons }] },
    requestAnimationFrame: (fn) => { next = fn },
  })

  const page = target({ document: { activeElement: field }, location: { hostname: 'example.org' }, setTimeout() {} })
  run('guest-preload.js', {
    ...page,
    require: () => ({ ipcRenderer: {
      on: (channel, fn) => orders.addEventListener(channel, fn),
      sendToHost: (channel, ...args) => elements.wv.emit('ipc-message', { channel, args }),
    } }),
  })

  const frame = () => next(now += 16)
  return {
    kb: elements.kb, field, page, sent, frame,
    down: (button) => { buttons[button].pressed = true; frame() },
    up: (button) => { buttons[button].pressed = false; frame() },
    // The page stops drawing in between, so no frame sees what the pad did.
    hiddenWhile: (button) => {
      document.emit('visibilitychange')
      buttons[button].pressed = true
      document.emit('visibilitychange')
      frame()
    },
  }
}
