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
  context.top ??= context
  vm.runInContext(readFileSync(path.join(__dirname, '../browser', file), 'utf8'), context)
}

module.exports = function rig(search = '', { top } = {}) {
  const pad = () => ({ timestamp: 0, axes: [0, 0, 0, 0], buttons: Array.from({ length: 17 }, () => ({ pressed: false })) })
  const pads = [pad()]
  const { buttons } = pads[0]
  const sent = []
  const orders = target()
  const timers = []
  let next, now = 0, landsOn

  const field = {
    tagName: 'TEXTAREA', value: '', getAttribute: () => null, contains: () => true,
    getBoundingClientRect: () => ({ left: 0, top: 0, bottom: 0 }),
  }
  const question = {}
  const elements = {
    ask: element({ querySelector: () => question, showPopover() { this.shown = true }, hidePopover() { this.shown = false } }),
    kb: element({ isOpen: false, open(shown) { this.isOpen = true; this.shown = shown } }),
    wv: element({ sendInputEvent: async ({ type }) => { sent.push(type); return landsOn }, send: (channel) => orders.emit(channel) }),
  }
  const document = target({ body: element(), getElementById: (id) => (elements[id] ??= element()) })
  const host = {
    document, URLSearchParams, location: { search }, innerWidth: 1920, innerHeight: 1080, console,
    performance: { now: () => now }, setTimeout: (fn) => timers.push(fn), clearTimeout() {}, addEventListener() {},
    navigator: { getGamepads: () => pads },
    requestAnimationFrame: (fn) => { next = fn },
  }
  run('host.js', host)

  const page = target({ document: { activeElement: field }, location: { hostname: 'example.org' }, setTimeout() {} })
  run('guest-preload.js', {
    ...page, top,
    require: () => ({ ipcRenderer: {
      on: (channel, fn) => orders.addEventListener(channel, fn),
      sendToHost: (channel, ...args) => elements.wv.emit('ipc-message', { channel, args }),
    } }),
  })

  const frame = () => next(now += 16)
  return {
    kb: elements.kb, field, page, sent, frame,
    // What main.js calls for a page's alert() or confirm(), and what is shown for it.
    ask: (...args) => host.gcbAsk(...args), view: elements.wv, said: () => !elements.toast.hidden && elements.toast.textContent, asked: () => elements.ask.shown && question.textContent,
    // Where the next presses land, as pointer.js answers: 'page' or 'frame'.
    landOn: (where) => { landsOn = where },
    // Let what was put off happen, answers to a press included.
    later: async () => { await new Promise(setImmediate); for (const fn of timers.splice(0)) fn() },
    down: (button) => { buttons[button].pressed = true; frame() },
    up: (button) => { buttons[button].pressed = false; frame() },
    // Another player's pad.
    plug: () => { pads.push(pad()); return pads.at(-1) },
    // The page stops drawing in between, so no frame sees what the pad did.
    hiddenWhile: (button) => {
      document.emit('visibilitychange')
      buttons[button].pressed = true
      document.emit('visibilitychange')
      frame()
    },
  }
}
module.exports.target = target
