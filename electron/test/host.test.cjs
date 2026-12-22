/**
 * electron/browser/host.js: what a button does, and what the keyboard opens on.
 */
const assert = require('node:assert/strict')
const { test } = require('node:test')
const rig = require('./host-rig.cjs')

const CROSS = 0
const R3 = 11

test('the very first press counts: it is what makes Chromium show the pad', () => {
  const { sent, down } = rig()
  down(CROSS)
  assert.deepEqual(sent, ['mouseDown'])
})

test('R3 opens the keyboard on what the field holds now', () => {
  const { kb, field, page, down } = rig()
  field.value = 'on my way'
  page.emit('click')
  field.value = ''                      // sent: the page empties it, with no event
  down(R3)
  assert.equal(kb.shown?.value, '', 'or the same message is sent twice')
})
