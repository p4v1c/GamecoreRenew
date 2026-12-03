/**
 * The captive-portal prompt: shown when the backend says `wifi:portal` or when
 * the interface starts behind one; ✕ opens the Browser, ○ dismisses, and it
 * holds the modal depth so the shell's own pad handlers stay quiet.
 */
import { render, waitFor, act, cleanup } from '@testing-library/react'
import { it, expect, vi, beforeEach, afterEach } from 'vitest'
import PortalPrompt from './PortalPrompt'
import { useStore } from '../store'

const wsHandlers = new Map<string, Set<(d: Record<string, unknown>) => void>>()
vi.mock('../hooks/useWebSocket', async (orig) => ({
  ...await orig<Record<string, unknown>>(),
  onWsEvent: (event: string, handler: (d: Record<string, unknown>) => void) => {
    if (!wsHandlers.has(event)) wsHandlers.set(event, new Set())
    wsHandlers.get(event)!.add(handler)
    return () => { wsHandlers.get(event)?.delete(handler) }
  },
}))
const ws = (event: string, data: Record<string, unknown>) =>
  act(() => { wsHandlers.get(event)?.forEach(h => h(data)) })
const press = (gp: string) => act(() => { window.dispatchEvent(new CustomEvent(gp)) })

let calls: [string, string][] = []
const serve = (state: string, open: Record<string, unknown> = { ok: true, state: 'portal' }) =>
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: { method?: string }) => {
    calls.push([init?.method ?? 'GET', String(url)])
    const body = String(url).endsWith('/portal/open') ? open : { state, url: '' }
    return { ok: true, status: 200, statusText: 'OK', json: async () => body }
  }))

afterEach(cleanup)
beforeEach(() => { calls = [] })

it('stays hidden on a network with internet', async () => {
  serve('online')
  const { container } = render(<PortalPrompt ready />)
  await waitFor(() => expect(calls).toContainEqual(['GET', '/api/settings/wifi/portal']))
  expect(container.textContent).toBe('')
  expect(useStore.getState().modalDepth).toBe(0)
})

it('asks at start when the box woke up behind a portal', async () => {
  serve('portal')
  const { findByText } = render(<PortalPrompt ready />)
  expect(await findByText('This network needs you to sign in')).toBeTruthy()
})

it('opens on wifi:portal, and ✕ opens the Browser on the sign-in page', async () => {
  serve('online')
  const { findByText, container } = render(<PortalPrompt ready />)
  ws('wifi:portal', { ssid: 'Hotel Lobby', url: 'http://x' })
  expect(await findByText('“Hotel Lobby” needs you to sign in')).toBeTruthy()
  expect(useStore.getState().modalDepth).toBe(1)
  press('gp:confirm')
  await waitFor(() => expect(calls).toContainEqual(['POST', '/api/settings/wifi/portal/open']))
  await waitFor(() => expect(container.textContent).toBe(''))
  expect(useStore.getState().modalDepth).toBe(0)
})

it('○ dismisses without opening anything', async () => {
  serve('online')
  const { findByText, container } = render(<PortalPrompt ready />)
  ws('wifi:portal', { ssid: 'TGV', url: 'http://x' })
  await findByText('“TGV” needs you to sign in')
  press('gp:back')
  await waitFor(() => expect(container.textContent).toBe(''))
  expect(calls.filter(([m]) => m === 'POST')).toHaveLength(0)
})
