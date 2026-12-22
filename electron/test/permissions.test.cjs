/**
 * electron/browser/permissions.js: what a page may use without being asked.
 */
const assert = require('node:assert/strict')
const { test } = require('node:test')
const { guard } = require('../browser/permissions.js')

const OTHER = 'https://example.org/'

function rig() {
  const session = {
    setPermissionRequestHandler(fn) { this.request = fn },
    setPermissionCheckHandler(fn) { this.check = fn },
  }
  guard(session)
  return {
    asks: (permission, requestingUrl = OTHER, mediaTypes) => {
      let granted
      session.request(null, permission, (answer) => { granted = answer }, { requestingUrl, mediaTypes })
      return granted
    },
    has: (permission, origin = OTHER, mediaType) => session.check(null, permission, origin, { mediaType }),
  }
}

test('a web page gets what a video needs, and nothing that listens, films or locates', () => {
  const { asks, has } = rig()
  for (const permission of ['fullscreen', 'mediaKeySystem']) assert.ok(asks(permission) && has(permission), permission)
  for (const permission of ['media', 'geolocation', 'notifications', 'openExternal', 'display-capture', 'hid', 'anything-new']) {
    assert.ok(!asks(permission, OTHER, ['audio']) && !has(permission, OTHER, 'audio'), permission)
  }
})
