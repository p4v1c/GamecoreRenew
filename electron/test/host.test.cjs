/**
 * electron/browser/host.js: what a button does, and what the keyboard opens on.
 */
const assert = require('node:assert/strict')
const { test } = require('node:test')
const rig = require('./host-rig.cjs')

const CROSS = 0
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
