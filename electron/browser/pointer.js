'use strict'
/**
 * The pad's pointer, sent the way a real mouse is.
 *
 * `<webview>.sendInputEvent` hands an event to the page's own process. A frame
 * from another site runs in another one and never hears of it: no captcha
 * could be ticked. DevTools' Input domain goes through Chromium's router,
 * which looks for the frame under the cursor.
 */
const TYPES = { mouseMove: 'mouseMoved', mouseDown: 'mousePressed', mouseUp: 'mouseReleased' }
const HELD = { none: 0, left: 1, right: 2 }
// The preload's world: nothing the page redefines is used there.
const WORLD = 999
// A frame that goes away, a captcha once solved, leaves its last move unanswered.
const LATE_MS = 250

/** The inside of what the page has at (x, y), in window pixels. */
async function boxAt(guest, { x, y }) {
  const zoom = guest.getZoomFactor()
  const box = await guest.executeJavaScriptInIsolatedWorld(WORLD, [{ code: `(() => {
    const el = document.elementFromPoint(${x / zoom}, ${y / zoom})
    const left = el.getBoundingClientRect().left + el.clientLeft, top = el.getBoundingClientRect().top + el.clientTop
    return [left, top, left + el.clientWidth, top + el.clientHeight]
  })()` }])
  return box.map((v) => v * zoom)
}

const within = (v, min, max) => Math.max(min, Math.min(v, max - 1))
const hold = (event, [left, top, right, bottom]) =>
  ({ ...event, x: within(event.x, left, right), y: within(event.y, top, bottom) })

/**
 * @param window the webContents the view fills: its pixels are the cursor's, whatever the page's zoom
 * @param now    clock in ms, replaced by the tests
 */
function throughRouter({ debugger: devtools }, guest, now = Date.now) {
  const direct = guest.sendInputEvent.bind(guest)
  const attached = () => {
    try {
      if (!devtools.isAttached()) devtools.attach('1.3')
      return true
    } catch { return false }
  }

  // The router only knows positions. A real mouse stays with whoever it was
  // pressed on until it is let go, so that part is ours.
  let press = null
  // Whether the page itself got the last move: over a frame, it does not.
  let heard = false
  let overPage = true
  guest.on('input-event', (_e, { type }) => {
    if (type === 'mouseMove') heard = true
    if (type === 'mouseDown' && press) press.byPage = true
  })

  const send = ({ type, x, y, button, clickCount, modifiers = [] }) => {
    const moves = type === 'mouseMove'
    if (moves && !modifiers.includes('leftButtonDown')) button = 'none'
    return devtools.sendCommand('Input.dispatchMouseEvent', {
      type: TYPES[type], x, y, button,
      buttons: type === 'mouseUp' ? 0 : HELD[button],
      clickCount: moves ? 0 : clickCount,
    }).catch(() => { /* the page it was meant for is gone */ })
  }

  // One move at a time, then the last of those asked for meanwhile: a page that
  // was busy would otherwise replay the cursor's whole way before a click.
  let movedAt = -Infinity
  let next = null
  async function move(event) {
    if (now() - movedAt < LATE_MS) { next = event; return }
    const mine = movedAt = now()
    heard = false
    await send(event)
    if (movedAt !== mine) return
    movedAt = -Infinity
    const left = overPage && !heard
    overPage = heard
    // Into a frame: the page has to see it go, or what it was over stays lit.
    if (left && !press) direct(event)
    flush(move)
  }
  function flush(how) {
    const event = next
    next = null
    if (event) how(event)
  }

  // The view's sendInputEvent (host.js) ends up on this method.
  guest.sendInputEvent = async (event) => {
    const { type } = event
    if (!TYPES[type] || !attached()) return direct(event)
    const held = type === 'mouseDown' ? null : press
    if (type !== 'mouseMove') press = null
    if (held?.byPage) return direct(event)
    if (held?.box) event = hold(event, held.box)
    if (type === 'mouseMove') return move(event)
    flush(send)
    if (type === 'mouseUp') return send(event)
    const mine = press = {}
    boxAt(guest, event).then((box) => { mine.box = box }, () => { /* nothing there to hold it to */ })
    await send(event)
    return mine.byPage ? 'page' : 'frame'
  }
}

module.exports = { throughRouter }
