/** Settings → System and Audio say what really happened, not what was asked. */
import { act, cleanup, render, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { buildSdk } from '../lib/themeSdk'
import { createAudioPage } from '../settings/audio'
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

it('a refused output is not shown as chosen, and one that is taken brings its own volume', async () => {
  let chosen = 'tv', refuse = true
  const volumes: Record<string, number> = { tv: 80, speakers: 25 }
  const page = open(createAudioPage, (url, post) => {
    if (post && url.endsWith('/audio/sink')) { if (!refuse) chosen = 'speakers'; return { ok: !refuse } }
    if (url.endsWith('/audio/sinks')) return ['tv', 'speakers'].map(id => ({ id, name: `the ${id}`, default: id === chosen }))
    if (url.endsWith('/audio')) return { volume: volumes[chosen], muted: false }
  })
  await waitFor(() => expect(page.textContent).toContain('the tv'))
  await press('dpad-right')
  await waitFor(() => expect(page.textContent).toContain('Could not change the output.'))
  await waitFor(() => expect(page.textContent).toContain('the tv'))
  refuse = false
  await press('dpad-right')
  await waitFor(() => expect(page.textContent).toContain('25'))
  expect(page.textContent).toContain('the speakers')
})
