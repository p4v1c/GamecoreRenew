/** Settings → System says what really happened, not what was asked. */
import { act, cleanup, render, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { buildSdk } from '../lib/themeSdk'
import { createRows } from '../settings/rows'
import { createSystemPage } from '../settings/system'

const listeners = vi.hoisted(() => new Map<string, (data: unknown) => void>())
vi.mock('../hooks/useWebSocket', () => ({
  onWsEvent: (name: string, fn: (d: unknown) => void) => { listeners.set(name, fn); return () => {} },
}))
const emit = (name: string, data: unknown) => act(async () => { listeners.get(name)?.(data) })
const press = (name: string) => act(async () => { window.dispatchEvent(new CustomEvent(`gp:${name}`)) })
type Page = React.ComponentType<{ active: boolean; onLeave: () => void }>

function open(create: typeof createSystemPage, answer: (url: string, post: boolean) => unknown) {
  Element.prototype.scrollIntoView = () => {}
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: { method?: string }) => ({
    ok: true, status: 200, statusText: 'OK', json: async () => answer(String(url), init?.method === 'POST') ?? {},
  })))
  const sdk = buildSdk('', { selectTheme: vi.fn(async () => {}) })
  const Shown = create(sdk, createRows(sdk)) as Page
  return render(<Shown active onLeave={() => {}} />).container
}
afterEach(() => { cleanup(); listeners.clear(); vi.unstubAllGlobals() })

it.each([
  [false, ['[update] ERROR: download failed', '[update] Previous code restored; the update will be offered again.'],
    'The update failed. download failed'],
  [false, ['[ERROR] Update timed out after 600s — aborted.'], 'The update failed. Update timed out after 600s — aborted.'],
  [true, ['[update] Then restart manually:  sudo systemctl restart gamecore-backend gamecore-ui'],
    'Then restart manually:'],
])('the end of an update (success: %s) frees the button and says what happened', async (success, lines, said) => {
  const page = open(createSystemPage, (url) => (url.endsWith('/update/status') ? { running: true } : undefined))
  await waitFor(() => expect(page.textContent).toContain('Working…'))
  for (const line of lines) await emit('update:log', { line })
  await emit('update:done', { success, code: success ? 0 : 1 })
  expect(page.textContent).not.toContain('Working…')
  expect(page.textContent).toContain(said)
})
