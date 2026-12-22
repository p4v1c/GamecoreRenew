/**
 * Uninstalling GameCore must not leave a signed-in browser profile behind.
 * Electron names the folder after the app: ~/.config/<name>.
 */
const assert = require('node:assert/strict')
const { readdirSync, readFileSync } = require('node:fs')
const path = require('node:path')
const { test } = require('node:test')

const root = path.join(__dirname, '../..')

test('the uninstaller removes every browser profile', () => {
  const folder = path.join(root, 'electron/browser')
  const code = readdirSync(folder).filter((file) => file.endsWith('.js'))
    .map((file) => readFileSync(path.join(folder, file), 'utf8')).join('\n')
  const names = [...code.matchAll(/setName\('([\w-]+)'\)/g)].map((match) => match[1])
  assert.ok(names.includes('gamecore-browser'))

  const script = readFileSync(path.join(root, 'install/uninstall.sh'), 'utf8')
  const [, removed] = script.match(/^ *safe_rm "\$GC_HOME"\/\.config\/\{(.+)\}$/m)
  for (const name of names) assert.ok(removed.split(',').includes(name), name)
})
