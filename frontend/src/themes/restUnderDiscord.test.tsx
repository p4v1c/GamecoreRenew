/**
 * What a theme draws by script, or plays, rests under Discord as it does under a
 * game. The game is suspended there, so `sessionGameKey` alone says nobody is busy.
 */
import { act, cleanup, render } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { createElement } from 'react'
import { buildSdk } from '../lib/themeSdk'
import { useStore } from '../store'

const THEMES = '../../../config/themes'
const sdk = buildSdk('summer', { selectTheme: vi.fn(async () => {}) })

afterEach(() => { cleanup(); useStore.setState({ discordOpen: false }) })

it('Summer stops the sea and its sound', async () => {
  const { createUseIdle } = await import(/* @vite-ignore */ `${THEMES}/summer/lib/idle.js`)
  const useIdle = createUseIdle(sdk)
  const { container } = render(createElement(() => String(useIdle())))
  expect(container.textContent).toBe('false')
  act(() => useStore.setState({ discordOpen: true }))
  expect(container.textContent).toBe('true')
})
