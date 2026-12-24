/**
 * electron/browser/discord.js: the browser's Discord mode.
 * Electron is a double; stdin and stdout are real streams.
 */
const assert = require('node:assert/strict')
const { EventEmitter } = require('node:events')
const { PassThrough } = require('node:stream')
const { test } = require('node:test')
const { isDiscord, account, drive, confine, shareScreen, soundFirst } = require('../browser/discord.js')

const settle = () => new Promise((done) => setImmediate(done))
const event = (more = {}) => ({ stopped: false, preventDefault() { this.stopped = true }, ...more })

function rig() {
  const calls = []
  const call = (name) => (...args) => { calls.push([name, ...args].join(' ')) }
  const app = Object.assign(new EventEmitter(), { exit: call('exit') })
  const win = Object.assign(new EventEmitter(), {
    show: call('show'), focus: call('focus'), hide: call('hide'),
    webContents: Object.assign(new EventEmitter(), {
      asked: [],
      executeJavaScript() { return new Promise((done) => this.asked.push(done)) },
    }),
  })
  const input = new PassThrough()
  const output = new PassThrough()
  const said = () => String(output.read() || '').split('\n').filter(Boolean)
  const tell = drive({ app, win, save: call('save'), input, output })
  return { app, win, input, calls, said, tell }
}

test('only Discord itself counts as Discord', () => {
  for (const url of ['https://discord.com/app', 'https://canary.discord.com/channels/@me']) assert.ok(isDiscord(url), url)
  for (const url of ['http://discord.com/app', 'https://discord.com.example.org/', 'https://notdiscord.com/',
    'https://example.org/?https://discord.com/', 'file:///etc/passwd', 'javascript:0', 'null', '', undefined]) assert.ok(!isDiscord(url), String(url))
})

test('the page it is on says whether an account is connected', () => {
  assert.equal(account('https://discord.com/channels/@me'), 'in')
  assert.equal(account('https://discord.com/login?redirect_to=%2Fchannels%2F%40me'), 'out')
  assert.equal(account('https://discord.com/register'), 'out')
  assert.equal(account('https://discord.com/app'), null, 'the loading page knows nothing yet')
  assert.equal(account('https://example.org/channels/1'), null)
})

test('it shows and hides on the backend\'s orders, and ignores anything else', async () => {
  const { input, calls, said } = rig()
  input.write('show\nhide\nconstructor\n\nexit\n')
  await settle()
  assert.deepEqual(calls, ['show', 'focus', 'hide'])
  assert.deepEqual(said(), ['gamecore-discord: shown'])
})

test('the backend going away ends it, after what Discord saved is on disk', async () => {
  const { input, calls } = rig()
  input.end()
  await settle()
  assert.deepEqual(calls, ['save', 'exit 0'])
})

test('closing the window only asks: a closed window would end the call', () => {
  const { app, win, said } = rig()
  const asked = event()
  win.emit('close', asked)
  assert.ok(asked.stopped)
  assert.deepEqual(said(), ['gamecore-discord: close'])

  app.emit('before-quit')
  const quitting = event()
  win.emit('close', quitting)
  assert.ok(!quitting.stopped, 'or the box could not shut down')
})

test('the pad gesture asks each time it is made', async () => {
  const { win, said } = rig()
  win.webContents.emit('did-finish-load')
  for (let i = 0; i < 2; i++) {
    win.webContents.asked[i]()
    await settle()
    assert.deepEqual(said(), ['gamecore-discord: close'])
  }
})

test('the view stays on Discord, but what is embedded in it may go anywhere', () => {
  const guest = Object.assign(new EventEmitter(), { setWindowOpenHandler(fn) { this.open = fn } })
  const told = []
  let refused = 0
  let crashed = 0
  confine(guest, { tell: (...words) => told.push(words.join(' ')), refused: () => { refused++ }, crashed: () => { crashed++ } })
  const go = (name, url, isMainFrame = true) => { const e = event({ isMainFrame }); guest.emit(name, e, url); return !e.stopped }

  assert.ok(go('will-navigate', 'https://discord.com/login'))
  assert.ok(!go('will-navigate', 'https://example.org/'))
  assert.ok(!go('will-redirect', 'https://example.org/'))
  assert.ok(go('will-redirect', 'https://newassets.hcaptcha.com/', false), 'a captcha in a frame')
  assert.equal(guest.open({ url: 'https://example.org/' }).action, 'deny')
  assert.equal(refused, 3)

  for (const page of ['/login', '/app', '/channels/@me', '/channels/1/2']) guest.emit('did-navigate-in-page', {}, `https://discord.com${page}`)
  assert.deepEqual(told, ['account out', 'account in', 'account in'], 'nothing from the loading page')

  guest.emit('render-process-gone', {}, { reason: 'oom' })
  assert.equal(crashed, 1, 'a dead page has no way back by itself')
})

test('sharing shows the whole screen the console plays on, without asking which', async () => {
  const session = { setDisplayMediaRequestHandler(fn) { this.asks = fn } }
  const win = { getBounds: () => 'the television' }
  const screen = { getDisplayMatching: (where) => ({ id: where === 'the television' ? 60 : 1 }) }
  let sounds = 0
  let screens = Promise.resolve([{ id: 'screen:1:0', display_id: '1' }, { id: 'screen:2:0', display_id: '60' }])
  shareScreen(session, { win, screen, desktopCapturer: { getSources: () => screens }, startSound: async () => { sounds++ } })
  const shared = (request = {}) => new Promise((done) => session.asks(request, done))

  assert.equal((await shared()).video.id, 'screen:2:0')
  assert.equal(sounds, 0, 'the sound is only prepared for a page that wants it')
  await shared({ audioRequested: true })
  assert.equal(sounds, 1)
  screens = Promise.resolve([{ id: 'screen:0:0', display_id: '' }])
  assert.equal((await shared()).video.id, 'screen:0:0', 'one that does not say which it is')
  for (const none of [Promise.resolve([]), Promise.reject(new Error('Failed to get sources.'))]) {
    screens = none
    assert.equal(await shared(), null, 'refused: an error here would open a dialog no pad can close')
  }
})

test('the process that plays the call goes before the game, each time it starts', async (t) => {
  t.mock.timers.enable({ apis: ['setInterval'] })
  const ran = []
  let processes = [{ pid: 7, type: 'Browser' }]
  const timer = soundFirst({ getAppMetrics: () => processes }, { run: (cmd, args) => ran.push([cmd, ...args].join(' ')), every: 10 })
  t.mock.timers.tick(10)
  assert.deepEqual(ran, [], 'nothing has played yet')
  const audio = (pid) => ({ pid, type: 'Utility', serviceName: 'audio.mojom.AudioService' })
  processes = [...processes, audio(8)]
  t.mock.timers.tick(30)
  assert.deepEqual(ran, ['chrt --rr --all-tasks --pid 8 8'], 'once')
  processes = [audio(9)]
  t.mock.timers.tick(10)
  assert.equal(ran[1], 'chrt --rr --all-tasks --pid 8 9')
  clearInterval(timer)
})
