/** Shelf: what is read on the wallpaper sits on a paper plate; bare, a stroke of the pattern leaves it at 1.8:1. */
import { expect, it } from 'vitest'

// Read from the disk: vitest empties an imported stylesheet. Named by a variable: the project has no Node types.
const fs = 'node:fs'
const { readFileSync } = await import(/* @vite-ignore */ fs)

const css = ['base', 'library-detail', 'settings']
  .map(name => readFileSync(`../config/themes/shelf/css/${name}.css`, 'utf8')).join('\n').replace(/\/\*[\s\S]*?\*\//g, '')

it.each(['.cz-foot > .cz-count', '.cz-keys', '.cz-empty-body', '.gcs-set-crumb', '.gcs-set-foot .gcs-set-hints'])('%s', selector => {
  const rules = [...css.matchAll(/([^{}]+)\{([^{}]*)\}/g)]
    .filter(([, names]) => names.split(',').some(name => name.trim() === selector))
  expect(rules.map(([, , body]) => body).join()).toContain('background: var(--paper)')
})
