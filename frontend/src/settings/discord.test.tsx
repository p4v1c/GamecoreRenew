/**
 * Settings → Discord: the switch, the account, and what the backend refuses.
 */
import { act, fireEvent, render, waitFor } from '@testing-library/react'
import { it, expect, vi } from 'vitest'
import { buildSdk } from '../lib/themeSdk'
import { createDiscordPage } from '../settings/discord'
import { createRows } from '../settings/rows'

it('connects an account once switched on, and says why Discord did not open', async () => {
  const posts: [string, unknown][] = []
  const box = { enabled: false, signed_in: false, open: false }
  let refusal = ''
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: { method?: string; body?: string }) => {
    if (init?.method === 'POST') {
      posts.push([url, init.body && JSON.parse(init.body)])
      if (url.endsWith('/config')) Object.assign(box, JSON.parse(init.body!))
    }
    const ok = !(refusal && url.endsWith('/open'))
    return { ok, status: ok ? 200 : 409, statusText: 'Conflict', json: async () => ok ? { ...box } : { detail: refusal } }
  }))
  const sdk = buildSdk('shelf', { selectTheme: vi.fn(async () => {}) })
  let announce: (state: Record<string, unknown>) => void = () => {}
  const system = { ...sdk.system, onWsEvent: (_e: string, h: typeof announce) => { announce = h; return () => {} } }
  const Page = createDiscordPage({ ...sdk, system }, createRows(sdk)) as React.ComponentType<{ active: boolean; onLeave: () => void }>
  const { container, findByRole, getByRole, queryByRole } = render(<Page active onLeave={() => {}} />)

  const toggle = await findByRole('switch', { name: 'Discord' })
  expect(toggle.getAttribute('aria-checked')).toBe('false')
  expect(queryByRole('button', { name: /Discord|account/ })).toBeNull()

  fireEvent.click(toggle)
  const connect = await findByRole('button', { name: 'Connect my account' })
  expect(posts).toEqual([['/api/discord/config', { enabled: true }]])

  refusal = 'A game is starting'
  fireEvent.click(connect)
  await waitFor(() => expect(container.textContent).toContain('A game is starting'))
  expect(posts[1][0]).toBe('/api/discord/open')

  act(() => announce({ enabled: true, signed_in: true, open: false }))
  expect(getByRole('button', { name: 'Open Discord' })).toBeTruthy()
})
