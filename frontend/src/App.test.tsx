/**
 * What the interface itself does about Discord, whichever theme is on.
 */
import { act, cleanup, render } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import App from './App'
import { useStore } from './store'

beforeEach(async () => {
  vi.stubGlobal('WebSocket', class { close() {} })
  vi.stubGlobal('fetch', () => new Promise(() => {}))      // a backend that never answers
  await act(async () => { render(<App />) })
})
afterEach(() => { cleanup(); vi.unstubAllGlobals(); useStore.setState({ screen: 'home', discordOpen: false }) })

it.each([
  ['in the menu go home', false, 'home'],
  ['out of Discord leave the page it was opened from', true, 'library'],
])('two presses on PS %s', (_name, fromGame, screen) => {
  act(() => useStore.setState({ screen: 'library' }))
  act(() => { window.dispatchEvent(new CustomEvent('gp:guide', { detail: { fromGame } })) })
  expect(useStore.getState().screen).toBe(screen)
})

it('nothing moves under Discord, and all of it moves again after', () => {
  const svg = document.body.appendChild(document.createElementNS('http://www.w3.org/2000/svg', 'svg'))
  const calls: string[] = []
  Object.assign(svg, { pauseAnimations: () => calls.push('pause'), unpauseAnimations: () => calls.push('go on') })
  const still = () => document.documentElement.classList.contains('under-discord')

  act(() => useStore.setState({ discordOpen: true }))
  expect([still(), calls]).toEqual([true, ['pause']])
  act(() => useStore.setState({ discordOpen: false }))
  expect([still(), calls]).toEqual([false, ['pause', 'go on']])
  svg.remove()
})
