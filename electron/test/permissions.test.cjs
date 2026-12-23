/**
 * electron/browser/permissions.js: what a page may use without being asked.
 */
const assert = require('node:assert/strict')
const os = require('node:os')
const { test } = require('node:test')
const { isDiscord } = require('../browser/discord.js')
const { guard, keepOffLoopback } = require('../browser/permissions.js')

const DISCORD = 'https://discord.com/channels/@me'
const OTHER = 'https://example.org/'

function rig(mayListen, mayShare) {
  const session = {
    setPermissionRequestHandler(fn) { this.request = fn },
    setPermissionCheckHandler(fn) { this.check = fn },
  }
  guard(session, mayListen, mayShare)
  return {
    asks: (permission, requestingUrl = OTHER, mediaTypes, isMainFrame = true) => {
      let granted
      session.request(null, permission, (answer) => { granted = answer }, { requestingUrl, mediaTypes, isMainFrame })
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

test('Discord may listen, but not film', () => {
  const { asks, has } = rig(isDiscord)
  assert.ok(asks('media', DISCORD, ['audio']) && has('media', DISCORD, 'audio'))
  assert.ok(!asks('media', OTHER, ['audio']), 'a page embedded in Discord')
  for (const types of [['video'], ['audio', 'video']]) assert.ok(!asks('media', DISCORD, types), String(types))
  assert.ok(!has('media', DISCORD, 'video'))
  assert.ok(!asks('openExternal', DISCORD))
})

test('the screen is captured by Discord itself, when the player has just asked', () => {
  // Nothing named is a screen capture, the only sign of the older way to get one.
  for (const nothing of [[], undefined]) {
    let pressed = true
    const { asks } = rig(isDiscord, (url) => isDiscord(url) && pressed)
    assert.ok(asks('media', DISCORD, nothing))
    assert.ok(!asks('media', DISCORD, nothing, false), 'a frame, even one of its own')
    assert.ok(!asks('media', OTHER, nothing))
    pressed = false
    assert.ok(!asks('media', DISCORD, nothing), 'nobody pressed anything')
    assert.ok(!rig(isDiscord).asks('media', DISCORD, nothing), 'Discord open in the Browser')
  }
})

test('a page of the internet does not reach the services of this box, their own pages do', async () => {
  const names = { 'evil.test': '203.0.113.7', '127.evil.test': '203.0.113.7', 'points-here.test': '127.0.0.1', localhost: '::1', 'shop.test': '203.0.113.8' }
  let ask
  keepOffLoopback({
    resolveHost: async (name) => ({ endpoints: [{ address: names[name] || name }] }),
    webRequest: { onBeforeRequest: (_filter, fn) => { ask = fn } },
  })
  const cancelled = (page, method, url, resourceType = 'xhr') =>
    new Promise((done) => ask({ url, method, resourceType, frame: { top: { url: page } } }, ({ cancel }) => done(!!cancel)))
  const EVIL = 'http://evil.test/', ROMS = 'http://127.0.0.1:8770/api/roms/gba/upload'
  for (const url of [ROMS, 'http://localhost:8770/', 'http://[::1]:8770/', 'http://0.0.0.0:8770/', 'http://2130706433:8770/',
    'http://points-here.test:8770/', 'ws://127.0.0.1:8765/ws']) {
    for (const method of ['GET', 'POST']) assert.ok(await cancelled(EVIL, method, url), `${method} ${url}`)
  }
  assert.ok(await cancelled(EVIL, 'POST', ROMS, 'mainFrame'), 'a form that sends itself')
  assert.ok(await cancelled('http://points-here.test:8770/', 'POST', 'http://points-here.test:8770/x'), 'a name is not this box')
  assert.ok(!await cancelled(EVIL, 'GET', 'http://127.0.0.1:8770/', 'mainFrame'), 'an address the player typed')
  assert.ok(!await cancelled('http://127.0.0.1:8770/', 'POST', ROMS), 'the page of the ROM manager itself')
  assert.ok(!await cancelled(EVIL, 'POST', 'http://shop.test/buy'), 'the rest of the web')

  // Typed by the player: the box by its name, which /etc/hosts points to 127.0.1.1, and 0.0.0.0.
  const box = os.hostname().toLowerCase()
  names[box] = '127.0.1.1'
  for (const host of [box, '0.0.0.0', '[::1]']) assert.ok(!await cancelled(`http://${host}:8770/`, 'POST', `http://${host}:8770/x`), host)
  assert.ok(await cancelled('http://127.evil.test/', 'POST', ROMS), 'a name that looks like an address')
  const fromWorker = (referrer) => new Promise((done) =>
    ask({ url: ROMS, method: 'GET', resourceType: 'script', frame: null, referrer }, ({ cancel }) => done(!!cancel)))
  assert.ok(!await fromWorker('http://127.0.0.1:8770/page'))
  for (const referrer of ['', EVIL]) assert.ok(await fromWorker(referrer), 'a worker of the internet')
})
