'use strict'
/**
 * The sound of a shared screen: all that the console plays, except Discord.
 *
 * Chromium can only take everything at once, the call included, and friends
 * would hear themselves. So PipeWire gets one more input, SOURCE, and every
 * program that plays is linked to it beside its usual output, Discord's own
 * processes left out. guest-preload.js adds that input to the shared screen.
 *
 * It lives as long as somebody listens to it. Without PipeWire the screen is
 * shared without sound.
 */
const { execFile, spawn } = require('child_process')

// Must match SOUND in guest-preload.js, which finds the input by this name.
const SOURCE = 'GameCore share'
const TAKES_NODE = 'gamecore-share-takes'
const SOURCE_NODE = 'gamecore-share'
const POLL_MS = 1000
const READY_TRIES = 20
// Rounds without a listener before it goes. The first one takes a moment to come.
const IDLE_ROUNDS = 15

const props = (o) => o.info?.props || {}

/** What to link, and whether somebody listens. `objects` is what pw-dump prints. */
function plan(objects, ownPids) {
  const of = (type) => objects.filter((o) => o.type === `PipeWire:Interface:${type}`)
  const nodes = of('Node')
  const sink = nodes.find((n) => props(n)['node.name'] === TAKES_NODE)
  const source = nodes.find((n) => props(n)['node.name'] === SOURCE_NODE)
  if (!sink || !source) return { ready: false, heard: false, links: [] }

  const clients = new Map(of('Client').map((c) => [c.id, props(c)]))
  const own = (node) => {
    const pid = props(node)['application.process.id'] ?? clients.get(props(node)['client.id'])?.['application.process.id']
    return ownPids.has(Number(pid))
  }
  const ports = (node, direction) => of('Port').filter((p) => props(p)['node.id'] === node.id && p.info.direction === direction)
  const existing = of('Link').map((l) => l.info)
  const linked = new Set(existing.map((l) => `${l['output-port-id']}:${l['input-port-id']}`))
  const inputs = ports(sink, 'input')

  const links = nodes
    .filter((n) => props(n)['media.class'] === 'Stream/Output/Audio' && !own(n))
    .flatMap((n) => ports(n, 'output'))
    .flatMap((out) => {
      // Left goes left and right goes right; a centre or a single channel goes to both.
      const channel = props(out)['audio.channel'] || ''
      const sides = inputs.filter((i) => (/^.L/.test(channel) ? 'FL' : /^.R/.test(channel) ? 'FR' : props(i)['audio.channel']) === props(i)['audio.channel'])
      return sides.map((i) => [out.id, i.id])
    })
    .filter(([from, to]) => !linked.has(`${from}:${to}`))
  return { ready: inputs.length === 2, heard: existing.some((l) => l['output-node-id'] === source.id), links }
}

const run = (cmd, args) => new Promise((done) => {
  execFile(cmd, args, { maxBuffer: 64 << 20, timeout: 5000 }, (error, out) => done(error ? '' : out))
})

/** @param ownPids () => the ids of every process of this Discord */
function shareSound(ownPids) {
  let tap = null

  const round = async () => {
    let objects
    try { objects = JSON.parse(await run('pw-dump', [])) } catch { return null }
    const now = plan(objects, new Set(ownPids()))
    await Promise.all(now.links.map(([from, to]) => run('pw-link', [String(from), String(to)])))
    return now
  }
  const wait = (ms) => new Promise((done) => setTimeout(done, ms))

  async function follow(mine) {
    for (let idle = 0; tap === mine && idle < IDLE_ROUNDS;) {
      await wait(POLL_MS)
      const now = await round()
      idle = now?.heard ? 0 : idle + 1
    }
    if (tap === mine) tap = null    // now: a new share must not wait for the exit
    mine.kill()
  }

  /** Resolves once the input can be opened, or at once when there cannot be one. */
  return async function start() {
    if (tap) return
    const common = { 'node.description': SOURCE, 'audio.position': ['FL', 'FR'] }
    const mine = tap = spawn('pw-loopback', [
      // A stream and not an output: a new output can become the default one, and
      // the television would go silent. Unlinked, or it would take the microphone.
      '--capture-props', JSON.stringify({ ...common, 'node.name': TAKES_NODE, 'node.autoconnect': false }),
      // Lowest of all: a real microphone stays the default one.
      '--playback-props', JSON.stringify({ ...common, 'node.name': SOURCE_NODE, 'media.class': 'Audio/Source', 'priority.session': 0 }),
    ], { stdio: 'ignore' })
    const end = () => mine.kill()
    const over = () => { process.off('exit', end); if (tap === mine) tap = null }
    mine.on('error', over)      // no PipeWire here
    mine.on('exit', over)
    process.once('exit', end)
    for (let i = 0; tap === mine && i < READY_TRIES; i++) {
      if ((await round())?.ready) break
      await wait(100)
    }
    if (tap === mine) follow(mine)
  }
}

module.exports = { SOURCE, plan, shareSound }
