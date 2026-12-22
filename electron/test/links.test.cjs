/**
 * electron/browser: a link that asks for a new window opens in the same view.
 */
const assert = require('node:assert/strict')
const { EventEmitter } = require('node:events')
const { readFileSync } = require('node:fs')
const path = require('node:path')
const { test } = require('node:test')
const { openHere } = require('../browser/links.js')

const LINK = 'https://example.org/next'

function rig() {
  const loaded = []
  let now = 0
  const guest = Object.assign(new EventEmitter(), {
    setWindowOpenHandler(fn) { this.open = fn },
    loadURL(url) { loaded.push(url); return Promise.reject(new Error('aborted')) },
  })
  openHere(guest, () => now)
  return {
    loaded,
    press: (type = 'mouseDown') => guest.emit('input-event', {}, { type }),
    wait: (ms) => { now += ms },
    ask: (url) => assert.equal(guest.open({ url }).action, 'deny', 'never a second window'),
  }
}

test('the view lets a page ask, or the link is dropped before anyone hears of it', () => {
  const page = readFileSync(path.join(__dirname, '../browser/host.html'), 'utf8')
  assert.match(page, /<webview id="wv" allowpopups>/)
})

test('one press opens one page', () => {
  const { loaded, press, wait, ask } = rig()
  press()
  ask(LINK)
  wait(300)
  ask('https://ads.example/')
  assert.deepEqual(loaded, [LINK], 'or an advert takes the place of the page asked for')
})

test('a link the player pressed opens in the same view', () => {
  for (const type of ['mouseDown', 'rawKeyDown']) {
    const { loaded, press, wait, ask } = rig()
    press(type)
    wait(1500)
    ask(LINK)
    assert.deepEqual(loaded, [LINK], type)
  }
})

test('a page cannot replace itself with an advert the player did not ask for', () => {
  const { loaded, press, wait, ask } = rig()
  ask(LINK)
  press('mouseMove')
  ask(LINK)
  press()
  wait(5000)
  ask(LINK)
  assert.deepEqual(loaded, [])
})

test('an empty window, or another kind of address, leaves the page where it is', () => {
  const { loaded, press, ask } = rig()
  press()
  for (const url of ['about:blank', 'file:///etc/passwd', 'data:text/html,x', 'mailto:a@example.org', '']) ask(url)
  assert.deepEqual(loaded, [])
})
