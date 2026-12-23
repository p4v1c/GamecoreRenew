/**
 * backend/templates/login.html: after the password, a page of this host and no other.
 */
const assert = require('node:assert/strict')
const { readFileSync } = require('node:fs')
const path = require('node:path')
const { test } = require('node:test')

const HTML = readFileSync(path.join(__dirname, '../../backend/templates/login.html'), 'utf8')
const SCRIPT = HTML.match(/<script>([\s\S]*)<\/script>/)[1]
const ORIGIN = 'https://192.168.1.20:8443'

/** Where the page goes once the right password was sent. */
async function after(next) {
  let submit, went
  const field = { addEventListener: (_name, fn) => { submit = fn }, value: 'x', select() {} }
  const location = { origin: ORIGIN, search: `?next=${encodeURIComponent(next)}`, replace: (to) => { went = String(new URL(to, ORIGIN)) } }
  new Function('location', 'document', 'fetch', SCRIPT)(location, { getElementById: () => field },
    async () => ({ ok: true, json: async () => ({ ok: true }) }))
  await submit({ preventDefault() {} })
  return went
}

test('the page asked for is opened', async () => {
  assert.equal(await after('/roms/?a=1&b=é'), `${ORIGIN}/roms/?a=1&b=%C3%A9`)
})

test('an address of another site is not', async () => {
  for (const next of ['//evil.example', '/\\evil.example', '/\t/evil.example', '/\n\\evil.example',
    'https://evil.example/', 'javascript:alert(1)', 'https://[']) {
    assert.equal(await after(next), `${ORIGIN}/`, JSON.stringify(next))
  }
})
