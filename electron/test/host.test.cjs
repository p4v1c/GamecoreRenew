/**
 * electron/browser/host.js: what a button does, and what the keyboard opens on.
 */
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const { join } = require('node:path')
const { test } = require('node:test')
const rig = require('./host-rig.cjs')

const CROSS = 0
const CIRCLE = 1
const TRIANGLE = 3
const R3 = 11

test('a button held since before the window came back clicks nothing', () => {
  const { sent, frame, up, down, hiddenWhile } = rig('?discord=1')
  frame()
  hiddenWhile(CROSS)                    // the game's accelerator, still down
  assert.deepEqual(sent, [], 'the cursor may be on a call button')
  up(CROSS)
  down(CROSS)
  assert.deepEqual(sent, ['mouseDown'], 'the next press is for this window')
})

test('the very first press counts: it is what makes Chromium show the pad', () => {
  const { sent, down } = rig()
  down(CROSS)
  assert.deepEqual(sent, ['mouseDown'])
})

test('every pad in the room is obeyed: Windows gives them all one timestamp', () => {
  const browser = rig()
  const second = browser.plug()
  second.axes[0] = 1
  browser.frame()
  assert.deepEqual(browser.sent, ['mouseMove'])
  second.axes[0] = 0
  second.buttons[CROSS].pressed = true
  browser.frame()
  assert.deepEqual(browser.sent, ['mouseMove', 'mouseDown'])
})

test('R3 opens the keyboard on what the field holds now', () => {
  for (const mode of ['', '?discord=1']) {
    const { kb, field, page, down } = rig(mode)
    field.value = 'on my way'
    page.emit('click')
    field.value = ''                    // sent: the page empties it, with no event
    down(R3)
    assert.equal(kb.shown?.value, '', 'or the same message is sent twice')
  }
})

test('a search starts from an empty line, not behind the address of the page', () => {
  const { kb, view, down } = rig()
  view.getURL = () => 'https://www.google.com/'
  down(TRIANGLE)
  assert.ok(kb.shown && !kb.shown.value, 'or "mario" opens google.com/mario')
})

test('the button hints say how to leave, on the web as on Discord', () => {
  const hints = readFileSync(join(__dirname, '../browser/host.html'), 'utf8').match(/<span[^>]*><b>PS.*?<\/span>/g)
  assert.deepEqual(hints.map((h) => h.match(/class="([^"]+)"/)[1]).sort(), ['only-discord', 'web'])
})

test('a page that asks something is answered with the pad, and the press goes no further', async () => {
  const { ask, asked, sent, down, up } = rig()
  for (const [button, answer] of [[CROSS, true], [CIRCLE, false]]) {
    const answered = ask('Accept the terms?', true)
    assert.equal(asked(), 'Accept the terms?')
    down(button)
    assert.equal(await answered, answer)
    up(button)
    assert.ok(!asked(), 'off the screen again')
  }
  assert.ok(!sent.includes('mouseDown'), 'the page would take it for a click')
})

test('a page and a frame of another site that ask at once are both answered', async () => {
  const { ask, asked, down, up } = rig()
  const first = ask('From the page', false), second = ask('From the frame', true)
  assert.equal(asked(), 'From the page')
  down(CROSS)
  assert.equal(await first, true, 'never answered, a page stands still for good')
  up(CROSS)
  assert.equal(asked(), 'From the frame')
  down(CIRCLE)
  assert.equal(await second, false)
  assert.ok(!asked())
})

test('a press in a captcha does not bring the keyboard, wherever the page puts the focus next', async () => {
  for (const mode of ['', '?discord=1']) {
    const { kb, page, field, down, up, landOn, later } = rig(mode)
    page.emit('mousedown', { target: field })       // the password was the last thing clicked in the page
    landOn('frame')
    down(CROSS)
    page.emit('focusin', { target: field })         // the captcha is done: the page takes the focus back
    await later()
    assert.ok(!kb.isOpen, 'it would cover the captcha, or what follows it')

    up(CROSS)
    landOn('page')
    down(CROSS)
    page.emit('focusin', { target: field })
    await later()
    assert.ok(kb.isOpen, 'a press on the field itself still does')
  }
})

test('in Discord, a press on the name of a field opens the keyboard like one on the field', async () => {
  const { kb, page, field, down, landOn, later } = rig('?discord=1')
  field.contains = (el) => el === field
  landOn('page')
  page.emit('mousedown', { target: { closest: (what) => (what === 'label' ? { control: field } : null) } })
  down(CROSS)
  page.emit('focusin', { target: field })
  await later()
  assert.ok(kb.isOpen, 'Discord\'s sign-in form puts the cursor in the field, and nothing could be typed')
})

test('without a network the screen says so until a page comes, and an advert that fails says nothing', () => {
  const { view, said } = rig()
  view.emit('did-fail-load', { errorCode: -106, isMainFrame: false })
  assert.ok(!said(), 'the page itself is there')
  view.emit('did-fail-load', { errorCode: -3, isMainFrame: true })
  assert.ok(!said(), 'replaced by the next page, not a failure')
  view.emit('did-fail-load', { errorCode: -106, isMainFrame: true })
  assert.match(said(), /□.*△/, 'a black screen, with nothing to say what to press')
  view.emit('did-navigate')
  assert.ok(!said())
})

test('a list says how it is answered: its lines are out of the cursor\'s reach', () => {
  const { page, said } = rig()
  page.emit('mousedown', { target: { matches: () => false } })
  assert.ok(!said())
  page.emit('mousedown', { target: { matches: (what) => what.startsWith('select') } })
  assert.match(said(), /D-pad/)
})

const PAGE_ABOVE = {}

test('a press that pulls a link or a picture along starts no system drag, in a frame either', () => {
  for (const top of [undefined, PAGE_ABOVE]) {
    const { page } = rig('', { top })
    const done = []
    page.emit('dragstart', { preventDefault: () => done.push('refused'), stopImmediatePropagation: () => done.push('kept from the page') })
    assert.deepEqual(done, ['refused', 'kept from the page'], 'only a real mouse could end it')
  }
})

test('nor in an advert: frames with no address of their own, one in another', () => {
  const { page } = rig()
  const [advert, inside] = [rig.target(), rig.target()]
  const enter = (w, element) => w.emit('mouseover', { composedPath: () => [element] })
  enter(page, {})
  enter(page, { get contentWindow() { throw new Error('another site') } })
  enter(page, { contentWindow: advert })
  enter(advert, { contentWindow: inside })
  for (const frame of [advert, inside]) {
    let refused = 0
    frame.emit('dragstart', { preventDefault: () => refused++, stopImmediatePropagation() {} })
    assert.equal(refused, 1)
  }
})

test('a frame says nothing to the window: only the page is followed', async () => {
  const { kb, field, page, down, later } = rig('', { top: PAGE_ABOVE })
  page.emit('mousedown', { target: field })
  down(CROSS)
  page.emit('focusin', { target: field })
  await later()
  assert.ok(!kb.isOpen, 'its field is not where the text would go')
})

test('Discord says it is opening until its page has drawn something', async () => {
  const { view, said } = rig('?discord=1')
  assert.match(said(), /Opening Discord/)
  let drawn
  Object.assign(view, { insertCSS() {}, setZoomFactor() {}, executeJavaScript: () => new Promise((done) => { drawn = done }) })
  view.emit('did-fail-load', { errorCode: -106, isMainFrame: true })
  view.emit('dom-ready')
  assert.match(said(), /cannot be reached/, 'the page of an error is not Discord')
  view.emit('did-navigate')
  view.emit('dom-ready')
  assert.match(said(), /Opening Discord/, 'the page is there, and still empty')
  drawn()
  await new Promise(setImmediate)
  assert.equal(said(), false)
  assert.equal(rig().said(), undefined, 'the Browser says nothing')
})
