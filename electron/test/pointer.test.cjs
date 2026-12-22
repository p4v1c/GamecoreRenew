/**
 * electron/browser/pointer.js: where the pad's pointer goes.
 * The page is 1920x1080 with a captcha from another site in FRAME.
 */
const assert = require('node:assert/strict')
const { EventEmitter } = require('node:events')
const { test } = require('node:test')
const { throughRouter } = require('../browser/pointer.js')

const FRAME = { left: 500, top: 300, right: 900, bottom: 700 }
const settle = () => new Promise((done) => setImmediate(done))

function rig({ refuses = false, zoom = 1.25 } = {}) {
  const page = []
  const frame = []
  let attached = false
  const guest = Object.assign(new EventEmitter(), {
    getZoomFactor: () => zoom,
    sendInputEvent(event) { page.push(event.type); this.emit('input-event', {}, event) },
    // In CSS pixels, as the page measures itself.
    executeJavaScriptInIsolatedWorld: async () => [FRAME.left, FRAME.top, FRAME.right, FRAME.bottom].map((v) => v / zoom),
  })
  const window = { debugger: {
    isAttached: () => attached,
    attach() { if (refuses) throw new Error('refused'); attached = true },
    // The router: whoever is under the position gets it.
    async sendCommand(method, e) {
      assert.equal(method, 'Input.dispatchMouseEvent')
      const { left, top, right, bottom } = FRAME
      if (e.x >= left && e.x < right && e.y >= top && e.y < bottom) return frame.push(e)
      page.push(e.type)
      guest.emit('input-event', {}, { type: { mousePressed: 'mouseDown', mouseReleased: 'mouseUp', mouseMoved: 'mouseMove' }[e.type] })
    },
  } }
  throughRouter(window, guest)
  const send = (type, x, y, more) => guest.sendInputEvent({ type, x, y, button: 'left', clickCount: 1, ...more })
  return { send, page, frame, cut: () => { attached = false } }
}
const HELD = { modifiers: ['leftButtonDown'] }

test('a click on a captcha reaches the frame it is in, and only that', () => {
  const { send, page, frame } = rig()
  for (const type of ['mouseMove', 'mouseDown', 'mouseUp']) send(type, 600, 400)
  assert.deepEqual(frame.map((e) => [e.type, e.x, e.y, e.button, e.buttons, e.clickCount]), [
    ['mouseMoved', 600, 400, 'none', 0, 0], ['mousePressed', 600, 400, 'left', 1, 1], ['mouseReleased', 600, 400, 'left', 0, 1]])
  assert.deepEqual(page, [])
})

test('a right click says so', () => {
  const { send, frame } = rig()
  send('mouseDown', 600, 400, { button: 'right' })
  assert.deepEqual([frame[0].button, frame[0].buttons], ['right', 2])
})

test('a piece dragged past the edge of its frame is still let go in it', async () => {
  const { send, page, frame } = rig()
  send('mouseDown', 600, 400)
  await settle()
  send('mouseMove', 1500, 400, HELD)
  send('mouseUp', 1500, 1000)
  assert.deepEqual(frame.map((e) => [e.type, e.x, e.y, e.buttons]), [
    ['mousePressed', 600, 400, 1], ['mouseMoved', 899, 400, 1], ['mouseReleased', 899, 699, 0]])
  assert.deepEqual(page, [], 'or the piece stays stuck to the cursor')
})

test('what the page is dragging stays the page\'s, over a frame too', async () => {
  const { send, page, frame } = rig()
  send('mouseDown', 100, 400)
  await settle()
  send('mouseMove', 600, 400, HELD)
  send('mouseUp', 600, 400)
  assert.deepEqual(page, ['mousePressed', 'mouseMove', 'mouseUp'])
  assert.deepEqual(frame, [])
  send('mouseDown', 600, 400)
  assert.equal(frame.length, 1, 'the next press is a new one')
})

test('no DevTools session: the page is still driven, as it was before', () => {
  const { send, page } = rig({ refuses: true })
  for (const type of ['mouseMove', 'mouseDown', 'mouseUp']) send(type, 100, 100)
  assert.deepEqual(page, ['mouseMove', 'mouseDown', 'mouseUp'])
})

test('a session that was cut is opened again', () => {
  const { send, frame, cut } = rig()
  send('mouseDown', 600, 400)
  cut()
  send('mouseUp', 600, 400)
  assert.equal(frame.length, 2, 'or the button stays down')
})
