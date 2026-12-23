/**
 * electron/app-mode.js: GameCore as a window of somebody's desktop.
 * The watched folder is real; the window is a double.
 */
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const { test } = require('node:test')
const { setTimeout: sleep } = require('node:timers/promises')
const { SHOW_FILE, leaveOnClose, watchShow } = require('../app-mode.js')

function fakeWindow() {
  const calls = []
  const on = {}
  return { calls, on: (ev, fn) => { on[ev] = fn }, emit: (ev) => on[ev]?.(),
    isMinimized: () => true, restore: () => calls.push('restore'), show: () => calls.push('show'), focus: () => calls.push('focus') }
}

async function touch(t, file, playing = false) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'gc-app-'))
  const win = fakeWindow()
  const watcher = watchShow({ dir, getWindow: () => win, sessionOwnsScreen: () => playing })
  t.after(() => { watcher.close(); fs.rmSync(dir, { recursive: true }) })
  fs.writeFileSync(path.join(dir, file), '')
  for (let i = 0; i < 20 && !win.calls.length; i++) await sleep(10)
  return win.calls
}

test('a second start brings the window to the front', async (t) => {
  assert.deepEqual((await touch(t, SHOW_FILE)).slice(0, 3), ['restore', 'show', 'focus'])
})

test('a second start does not cover the game being played', async (t) => {
  assert.deepEqual(await touch(t, SHOW_FILE, true), [])
})

test('the other files of that folder do nothing', async (t) => {
  assert.deepEqual(await touch(t, 'session.env'), [])
})

test('a folder that cannot be watched does not stop GameCore', () => {
  assert.equal(watchShow({ dir: '/nonexistent/gamecore', getWindow: () => null, sessionOwnsScreen: () => false }), null)
})

test('closing the window leaves', () => {
  const win = fakeWindow()
  let left = 0
  leaveOnClose(win, () => { left += 1 })
  win.emit('close')
  assert.equal(left, 1)
})
