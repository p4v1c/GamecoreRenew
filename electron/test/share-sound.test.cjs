'use strict'
// Which programs are heard in a shared screen. The real thing needs PipeWire;
// this checks what is decided from its list. Run with `npm test` from electron/.
const test = require('node:test')
const assert = require('node:assert/strict')
const { spawn } = require('node:child_process')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const vm = require('node:vm')

const { SOURCE, plan, shareSound } = require('../browser/share-sound.js')

const object = (type, id, props, info = {}) => ({ id, type: `PipeWire:Interface:${type}`, info: { ...info, props } })
const node = (id, props) => object('Node', id, props)
const port = (id, on, direction, channel) => object('Port', id, { 'node.id': on, 'audio.channel': channel }, { direction })
const link = (from, to, fromNode) => object('Link', 900 + from, {}, { 'output-port-id': from, 'input-port-id': to, 'output-node-id': fromNode })
const playing = (id, client) => node(id, { 'media.class': 'Stream/Output/Audio', 'client.id': client })

const TAP = [
  node(1, { 'node.name': 'gamecore-share-takes', 'media.class': 'Stream/Input/Audio' }), port(11, 1, 'input', 'FL'), port(12, 1, 'input', 'FR'),
  node(2, { 'node.name': 'gamecore-share', 'media.class': 'Audio/Source' }), port(21, 2, 'output', 'FL'),
]
const DISCORD = new Set([500, 501])

test('every program that plays is heard, except Discord itself', () => {
  const objects = [...TAP,
    object('Client', 70, { 'application.process.id': 40 }), playing(3, 70), port(31, 3, 'output', 'FL'), port(32, 3, 'output', 'FR'),
    object('Client', 71, { 'application.process.id': '501' }), playing(4, 71), port(41, 4, 'output', 'FL'), port(42, 4, 'output', 'FR'),
    node(5, { 'media.class': 'Audio/Source' }), port(51, 5, 'output', 'FL')]
  assert.deepEqual(plan(objects, DISCORD).links, [[31, 11], [32, 12]], 'neither the call nor a microphone')
  const linked = [...objects, link(31, 11, 3)]
  assert.deepEqual(plan(linked, DISCORD).links, [[32, 12]], 'what is linked already is left alone')
})

test('one channel goes to both sides, and surround keeps its sides', () => {
  const mono = [...TAP, playing(3, 70), port(31, 3, 'output', 'MONO')]
  assert.deepEqual(plan(mono, DISCORD).links, [[31, 11], [31, 12]])
  const surround = [...TAP, playing(3, 70), port(33, 3, 'output', 'FC'), port(34, 3, 'output', 'RL'), port(35, 3, 'output', 'SR'), port(36, 3, 'output', 'LFE')]
  assert.deepEqual(plan(surround, DISCORD).links, [[33, 11], [33, 12], [34, 11], [35, 12]], 'a mix to two channels has no bass channel')
})

test('a stereo game that PipeWire spreads over six speakers is taken once', () => {
  const game = playing(3, 70)
  game.info.params = { Format: [{ channels: 2 }] }
  const speakers = ['FL', 'FR', 'FC', 'LFE', 'RL', 'RR'].map((channel, i) => port(31 + i, 3, 'output', channel))
  assert.deepEqual(plan([...TAP, game, ...speakers], DISCORD).links, [[31, 11], [32, 12]], 'all six added up are too loud')
  const mono = [...TAP, game, port(31, 3, 'output', 'MONO')]
  assert.deepEqual(plan(mono, DISCORD).links, [[31, 11], [31, 12]])
})

test('a suspended game is let go: the others would wait for it and go silent', () => {
  const objects = [...TAP,
    object('Client', 70, { 'pipewire.sec.pid': 40 }), playing(3, 70), port(31, 3, 'output', 'FL'), port(32, 3, 'output', 'FR'),
    object('Client', 71, { 'pipewire.sec.pid': 41 }), playing(4, 71), port(41, 4, 'output', 'FL')]
  objects.push({ ...link(31, 11, 3), info: { ...link(31, 11, 3).info, 'input-node-id': 1 } },
    { ...link(32, 99, 3), info: { ...link(32, 99, 3).info, 'input-node-id': 8 } })
  const now = plan(objects, DISCORD, (pid) => pid === 40)
  assert.deepEqual(now.links, [[41, 11]])
  assert.deepEqual(now.unlinks, [[31, 11]], 'its own way to the television is not ours')
  assert.deepEqual(plan(objects, DISCORD).unlinks, [])
})

test('it is ready once both ends exist, and heard while something listens', () => {
  assert.equal(plan([], DISCORD).ready, false)
  assert.equal(plan(TAP, DISCORD).ready, true)
  assert.equal(plan(TAP, DISCORD).heard, false)
  assert.equal(plan([...TAP, link(21, 99, 2)], DISCORD).heard, true)
})

test('the page looks for the input by the name it is given', () => {
  const preload = fs.readFileSync(path.join(__dirname, '../browser/guest-preload.js'), 'utf8')
  assert.ok(preload.includes(`'${SOURCE}'`))
})

/** PipeWire's tools, replaced: the input exists, nobody listens, and every look at it leaves a line. */
function fakeTools(t) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'share-sound-'))
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }))
  const tool = (name, does) => fs.writeFileSync(path.join(dir, name), `#!/bin/sh\n${does}\n`, { mode: 0o755 })
  fs.writeFileSync(path.join(dir, 'objects'), JSON.stringify(TAP))
  tool('pw-dump', `echo >> ${dir}/looks; cat ${dir}/objects`)
  tool('pw-loopback', `echo "$@" > ${dir}/asked; echo $$ > ${dir}/pid; exec sleep 30`)
  const read = (name) => { try { return fs.readFileSync(path.join(dir, name), 'utf8') } catch { return '' } }
  return { PATH: `${dir}:${process.env.PATH}`, looks: () => read('looks').length, asked: () => read('asked'),
    alive: () => { try { return fs.readFileSync(`/proc/${read('pid').trim()}/comm`, 'utf8') === 'sleep\n' } catch { return false } } }
}
const until = async (what) => { while (!what()) await new Promise((done) => setTimeout(done, 5)) }

test('sharing again just before the input goes keeps it', { timeout: 20000 }, async (t) => {
  const { PATH, looks, asked, alive } = fakeTools(t)
  const before = process.env.PATH
  process.env.PATH = PATH
  t.after(() => { process.env.PATH = before })
  const start = shareSound(() => [], 5)
  await start()
  await until(() => alive() && looks() >= 13)
  assert.match(asked(), /"priority.session":-\d/, 'a microphone without a priority must stay the default one')
  await start()
  const at = looks()
  await until(() => !alive())
  assert.ok(looks() - at >= 14, `it went ${looks() - at} rounds later, before the page could open it`)
})

test('the input does not outlive a Discord that was killed', { timeout: 20000 }, async (t) => {
  const { PATH, alive } = fakeTools(t)
  const code = `require(${JSON.stringify(path.join(__dirname, '../browser/share-sound.js'))}).shareSound(() => [])()`
  const discord = spawn(process.execPath, ['-e', code], { env: { ...process.env, PATH }, stdio: 'ignore' })
  await until(alive)
  discord.kill('SIGKILL')
  await until(() => !alive())
})

test('on a console without a microphone, the shared sound does not become one', async () => {
  let inPage
  const context = vm.createContext({ location: { hostname: 'discord.com' }, document: {}, setTimeout, addEventListener() {},
    require: () => ({ ipcRenderer: { on() {} }, webFrame: { executeJavaScript: (code) => { inPage = code } } }) })
  context.window = context.top = context
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../browser/guest-preload.js'), 'utf8'), context)

  const input = (deviceId, label) => ({ kind: 'audioinput', deviceId, label })
  let devices = [input('default', 'Default'), input('a1', SOURCE)]
  const mediaDevices = { getDisplayMedia: async () => {}, enumerateDevices: async () => devices, getUserMedia: async () => 'opened' }
  vm.runInNewContext(inPage, { navigator: { mediaDevices }, setTimeout, DOMException, console })
  assert.equal((await mediaDevices.enumerateDevices()).length, 0, '"Default" is that same input')
  await assert.rejects(mediaDevices.getUserMedia({ audio: true }), { name: 'NotFoundError' })

  devices = [...devices, input('b2', 'Headset')]
  assert.deepEqual((await mediaDevices.enumerateDevices()).map((d) => d.label), ['Default', 'Headset'])
  assert.equal(await mediaDevices.getUserMedia({ audio: true }), 'opened')
})
