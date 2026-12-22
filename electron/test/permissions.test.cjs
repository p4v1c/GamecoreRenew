/**
 * electron/browser/permissions.js: what a page may use without being asked.
 */
const assert = require('node:assert/strict')
const { test } = require('node:test')
const { isDiscord } = require('../browser/discord.js')
const { guard } = require('../browser/permissions.js')

const DISCORD = 'https://discord.com/channels/@me'
const OTHER = 'https://example.org/'

function rig(mayListen) {
  const session = {
    setPermissionRequestHandler(fn) { this.request = fn },
    setPermissionCheckHandler(fn) { this.check = fn },
  }
  guard(session, mayListen)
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

test('Discord may listen, but not film or capture the screen', () => {
  const { asks, has } = rig(isDiscord)
  assert.ok(asks('media', DISCORD, ['audio']) && has('media', DISCORD, 'audio'))
  assert.ok(!asks('media', OTHER, ['audio']), 'a page embedded in Discord')
  // An empty list is a screen capture.
  for (const types of [['video'], ['audio', 'video'], [], undefined]) assert.ok(!asks('media', DISCORD, types), String(types))
  assert.ok(!has('media', DISCORD, 'video'))
  assert.ok(!asks('openExternal', DISCORD))
})
