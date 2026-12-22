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

/** @param window the webContents the view fills: its pixels are the cursor's, whatever the page's zoom */
function throughRouter({ debugger: devtools }, guest) {
  const direct = guest.sendInputEvent.bind(guest)
  const attached = () => {
    try {
      if (!devtools.isAttached()) devtools.attach('1.3')
      return true
    } catch { return false }
  }

  // A real mouse stays with whoever it was pressed on, until it is let go.
  // The router only knows positions, so that part is ours.
  let press = null
  guest.on('input-event', (_e, { type }) => { if (press && type === 'mouseDown') press.byPage = true })

  // The view's sendInputEvent (host.js) ends up on this method.
  guest.sendInputEvent = (event) => {
    const { type, modifiers = [] } = event
    if (!TYPES[type] || !attached()) return direct(event)
    const held = type === 'mouseDown' ? null : press
    if (type !== 'mouseMove') press = null
    if (held?.byPage) return direct(event)
    if (type === 'mouseDown') {
      const mine = press = {}
      boxAt(guest, event).then((box) => { mine.box = box }, () => { /* not held in: nothing to hold it to */ })
    }
    const [left, top, right, bottom] = held?.box || [-Infinity, -Infinity, Infinity, Infinity]
    const moving = type === 'mouseMove'
    const button = moving && !modifiers.includes('leftButtonDown') ? 'none' : event.button
    devtools.sendCommand('Input.dispatchMouseEvent', {
      type: TYPES[type], button,
      x: within(event.x, left, right), y: within(event.y, top, bottom),
      buttons: type === 'mouseUp' ? 0 : HELD[button],
      clickCount: moving ? 0 : event.clickCount,
    }).catch(() => { /* the page it was meant for is gone */ })
  }
}

module.exports = { throughRouter }
