'use strict'
/**
 * A link that asks for a new window opens in the same view: a pad has no way
 * to go from one window to another.
 */

// How long after a press a page may still act on it: Chromium's own limit.
const PRESS_MS = 5000

/**
 * @param now clock in ms, replaced by the tests
 * @returns () => whether the player has just pressed something on the page itself.
 *   A press answers for one thing only: what comes next was not asked for.
 */
function presses(guest, now = Date.now) {
  let pressedAt = -Infinity
  guest.on('input-event', (_e, { type }) => { if (type.endsWith('Down')) pressedAt = now() })
  return () => {
    const asked = now() - pressedAt < PRESS_MS
    pressedAt = -Infinity
    return asked
  }
}

function openHere(guest, now) {
  const pressed = presses(guest, now)
  guest.setWindowOpenHandler(({ url }) => {
    // Without a press it is an advert, and it would replace the page.
    if (/^https?:/.test(url) && pressed()) {
      guest.loadURL(url).catch(() => { /* shown by the host page (did-fail-load) */ })
    }
    return { action: 'deny' }
  })
}

module.exports = { openHere, presses }
