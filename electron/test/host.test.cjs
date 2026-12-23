/**
 * electron/browser/host.js: what a button does, and what the keyboard opens on.
 */
const assert = require('node:assert/strict')
const { test } = require('node:test')
const rig = require('./host-rig.cjs')

const CROSS = 0
const CIRCLE = 1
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
