'use strict'
/**
 * A link that asks for a new window opens in the same view: a pad has no way
 * to go from one window to another.
 */

// How long after a press a page may still open one: Chromium's own limit.
const PRESS_MS = 5000

/** @param now clock in ms, replaced by the tests */
function openHere(guest, now = Date.now) {
  let pressedAt = -Infinity
  guest.on('input-event', (_e, { type }) => { if (type.endsWith('Down')) pressedAt = now() })
  guest.setWindowOpenHandler(({ url }) => {
    // Without a press it is an advert, and it would replace the page.
    const asked = now() - pressedAt < PRESS_MS
    if (asked && /^https?:/.test(url)) {
      pressedAt = -Infinity     // one press, one page: a second is an advert too
      guest.loadURL(url).catch(() => { /* shown by the host page (did-fail-load) */ })
    }
    return { action: 'deny' }
  })
}

module.exports = { openHere }
