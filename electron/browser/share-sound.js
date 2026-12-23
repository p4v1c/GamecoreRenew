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
const { readFileSync } = require('fs')

// Must match SOUND in guest-preload.js, which finds the input by this name.
const SOURCE = 'GameCore share'
const TAKES_NODE = 'gamecore-share-takes'
const SOURCE_NODE = 'gamecore-share'
const POLL_MS = 1000
const READY_TRIES = 20
// Rounds without a listener before it goes. The first one takes a moment to come.
const IDLE_ROUNDS = 15

const props = (o) => o.info?.props || {}

/** Suspended by GameCore (SIGSTOP), as a game is when it leaves the screen. */
function isFrozen(pid) {
  try { return /\) T /.test(readFileSync(`/proc/${pid}/stat`, 'utf8')) } catch { return false }
}

/** What to link and unlink, and whether somebody listens. `objects` is what pw-dump prints. */
function plan(objects, ownPids, frozen = isFrozen) {
  const of = (type) => objects.filter((o) => o.type === `PipeWire:Interface:${type}`)
  const nodes = of('Node')
  const sink = nodes.find((n) => props(n)['node.name'] === TAKES_NODE)
  const source = nodes.find((n) => props(n)['node.name'] === SOURCE_NODE)
  if (!sink || !source) return { ready: false, heard: false, links: [], unlinks: [] }

  const clients = new Map(of('Client').map((c) => [c.id, props(c)]))
  const own = (node) => {
    const pid = props(node)['application.process.id'] ?? clients.get(props(node)['client.id'])?.['application.process.id']
    return ownPids.has(Number(pid))
  }
  // A frozen program that speaks to PipeWire itself holds up all that waits for
  // it: linked, it would silence the others in the share. That pid is the real one.
  const stuck = (node) => frozen(clients.get(props(node)['client.id'])?.['pipewire.sec.pid'])
  const ports = (node, direction) => of('Port').filter((p) => props(p)['node.id'] === node.id && p.info.direction === direction)
  const existing = of('Link').map((l) => l.info)
  const linked = new Set(existing.map((l) => `${l['output-port-id']}:${l['input-port-id']}`))
  const inputs = ports(sink, 'input')

  // PipeWire spreads a stereo game over all the speakers there are: added up, it
  // would be heard several times. Its first two carry all of it.
  const played = (node) => {
    const all = ports(node, 'output'), front = all.filter((p) => /^F[LR]$/.test(props(p)['audio.channel']))
    return front.length && node.info.params?.Format?.[0]?.channels <= 2 ? front : all
  }
  const links = nodes
    .filter((n) => props(n)['media.class'] === 'Stream/Output/Audio' && !own(n) && !stuck(n))
    .flatMap(played)
    .flatMap((out) => {
      // Left goes left and right goes right; a centre or a single channel goes to
      // both. The bass channel is left out, as in any mix to two.
      const channel = props(out)['audio.channel'] || ''
      if (channel === 'LFE') return []
      const sides = inputs.filter((i) => (/^.L/.test(channel) ? 'FL' : /^.R/.test(channel) ? 'FR' : props(i)['audio.channel']) === props(i)['audio.channel'])
      return sides.map((i) => [out.id, i.id])
    })
    .filter(([from, to]) => !linked.has(`${from}:${to}`))
  const unlinks = existing
    .filter((l) => l['input-node-id'] === sink.id && nodes.some((n) => n.id === l['output-node-id'] && stuck(n)))
    .map((l) => [l['output-port-id'], l['input-port-id']])
  return { ready: inputs.length === 2, heard: existing.some((l) => l['output-node-id'] === source.id), links, unlinks }
}

const run = (cmd, args) => new Promise((done) => {
  execFile(cmd, args, { maxBuffer: 64 << 20, timeout: 5000 }, (error, out) => done(error ? '' : out))
})

/** @param ownPids () => the ids of every process of this Discord */
function shareSound(ownPids, poll = POLL_MS) {
  let tap = null, idle = 0

  const round = async () => {
    let objects
    try { objects = JSON.parse(await run('pw-dump', [])) } catch { return null }
    const now = plan(objects, new Set(ownPids()))
    await Promise.all([
      ...now.links.map(([from, to]) => run('pw-link', [String(from), String(to)])),
      ...now.unlinks.map(([from, to]) => run('pw-link', ['-d', String(from), String(to)])),
    ])
    return now
  }
  const wait = (ms) => new Promise((done) => setTimeout(done, ms))

  async function follow(mine) {
    for (idle = 0; tap === mine && idle < IDLE_ROUNDS;) {
      await wait(poll)
      const now = await round()
      idle = now?.heard ? 0 : idle + 1
    }
    if (tap === mine) tap = null    // now: a new share must not wait for the exit
    mine.kill()
  }

  /** Resolves once the input can be opened, or at once when there cannot be one. */
  return async function start() {
    if (tap) { idle = 0; return }    // about to go, it must wait for the new listener
    const common = { 'node.description': SOURCE, 'audio.position': ['FL', 'FR'] }
    // Ended with this process even when it is killed: nobody else would.
    const mine = tap = spawn('setpriv', ['--pdeathsig', 'TERM', 'pw-loopback',
      // A stream and not an output: a new output can become the default one, and
      // the television would go silent. Unlinked, or it would take the microphone.
      '--capture-props', JSON.stringify({ ...common, 'node.name': TAKES_NODE, 'node.autoconnect': false }),
      // Lowest of all: a microphone stays the default one. Below 0, because a virtual
      // one (noise removal) may have no priority, and 0 went before it.
      '--playback-props', JSON.stringify({ ...common, 'node.name': SOURCE_NODE, 'media.class': 'Audio/Source', 'priority.session': -1000 }),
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
