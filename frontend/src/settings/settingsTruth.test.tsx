/** Settings → System and Audio say what really happened, not what was asked. */
import { act, cleanup, render, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AudioPage } from '../components/modals/settings/AudioPage'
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

function open(create: typeof createSystemPage, answer: (url: string, post: boolean, body?: unknown) => unknown) {
  Element.prototype.scrollIntoView = () => {}
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: { method?: string; body?: string }) => ({
    ok: true, status: 200, statusText: 'OK', json: async () => answer(String(url), init?.method === 'POST', init?.body && JSON.parse(init.body)) ?? {},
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

describe('the applications that are playing', () => {
  type App = { id: string; name: string; kind: string; volume: number; muted: boolean; paused: boolean }
  const app = (id: string, more: Partial<App> = {}): App =>
    ({ id, name: id, kind: 'app', volume: 50, muted: false, paused: false, ...more })
  let apps: App[] | Error
  let sent: unknown[]
  const show = () => {
    sent = []
    const page = open(createAudioPage, (url, post, body) => {
      if (post && url.endsWith('/audio/app')) { sent.push(body); return { ok: true } }
      if (url.endsWith('/audio/apps')) { if (apps instanceof Error) throw apps; return apps }
      if (url.endsWith('/audio/sinks')) return [{ id: '1', name: 'TV', default: true }]
      if (url.endsWith('/audio')) return { volume: 60, muted: false }
    })
    return { page, focused: () => page.querySelector('[data-on="1"]')?.textContent ?? '' }
  }
  const nextPoll = () => act(async () => { await new Promise((r) => setTimeout(r, 1600)) })

  it('are listed under their names, and the pad turns one down and mutes it', async () => {
    apps = [app('snes', { kind: 'game', name: "Kirby's Dream Land" }), app('discord', { name: '<b>Discord</b>' })]
    const { page, focused } = show()
    await waitFor(() => expect(page.textContent).toContain("Kirby's Dream Land"))
    expect(page.textContent).toContain('<b>Discord</b>')
    for (let i = 0; i < 3; i++) await press('dpad-down')
    expect(focused()).toContain('Discord')
    await press('dpad-left')
    await press('dpad-left')
    expect(focused()).toContain('40%')
    await press('confirm')
    expect(focused()).toContain('Muted')
    await press('dpad-right')
    expect(focused()).toContain('45%')
    expect(sent).toEqual([{ app: 'discord', volume: 45 }, { app: 'discord', volume: 40 },
      { app: 'discord', muted: true }, { app: 'discord', volume: 45 }])
  })

  it('the cursor stays on its application when another one starts or ends above it', async () => {
    apps = [app('discord')]
    const { page, focused } = show()
    await waitFor(() => expect(page.textContent).toContain('discord'))
    await press('dpad-down')
    await press('dpad-down')
    expect(focused()).toContain('discord')
    apps = [app('a game', { kind: 'game' }), app('discord')]
    await nextPoll()
    expect(page.textContent).toContain('a game')
    expect(focused()).toContain('discord')
    apps = [app('discord')]
    await nextPoll()
    expect(focused()).toContain('discord')
  })

  it.each([[[], 'No application is playing'], [new Error('down'), 'Applications unavailable']])(
    'nothing to list is said in words, and the rest of the page works', async (answer, said) => {
      apps = answer as App[] | Error
      const { page } = show()
      await waitFor(() => expect(page.textContent).toContain(said))
      expect(page.textContent).toContain('60%')
    })

  it('the built-in page has them too', async () => {
    apps = [app('discord', { name: 'Discord' })]
    show()
    cleanup()
    const page = render(<AudioPage onClose={() => {}} onBack={() => {}} />).container
    await waitFor(() => expect(page.textContent).toContain('Discord'))
    for (let i = 0; i < 9; i++) await press('dpad-down')
    await press('dpad-left')
    await press('confirm')
    expect(sent).toEqual([{ app: 'discord', volume: 45 }, { app: 'discord', muted: true }])
    expect(page.textContent).toContain('Muted')
  })
})
