/**
 * The toast that offers the mapping wizard.
 *
 * P1 made the give-up visible in the journal. That is not where the player is
 * standing: they have just plugged a pad in and it does not work. This toast
 * is, and before this it said "Controller 2 connected" in green for a
 * controller dead in every emulator that matches a device by name.
 *
 * Two things here are load-bearing and easy to lose in a refactor: the offer
 * must not go to the Electron HUD, which draws text and cannot carry a button;
 * and the toast must take pointer events back from a stack that is deliberately
 * click-through. Either one silently turns the offer into decoration.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, act, cleanup } from '@testing-library/react'
import Toasts from './Toasts'
import type { ToastsViewProps } from './toasts/types'
import { useStore } from '../../store'

/** The handlers Toasts registers, so a test can play a backend event. */
const handlers = new Map<string, (d: Record<string, unknown>) => void>()

vi.mock('../../hooks/useWebSocket', () => ({
  onWsEvent: (event: string, handler: (d: Record<string, unknown>) => void) => {
    handlers.set(event, handler)
    return () => handlers.delete(event)
  },
}))

function emit(event: string, data: Record<string, unknown>) {
  act(() => { handlers.get(event)?.(data) })
}

beforeEach(() => {
  handlers.clear()
  useStore.setState({ remapRequest: 0 })
  delete (window as { gamecore?: unknown }).gamecore
})

afterEach(() => {
  document.documentElement.removeAttribute('style')
  cleanup()
  vi.restoreAllMocks()
})

describe('the unrecognised-controller toast', () => {
  it('offers the wizard when the backend says the pad is unmapped', () => {
    render(<Toasts />)
    emit('gp:connected', { player: 2, label: 'Generic USB Gamepad', unmapped: true })

    expect(screen.getByText('Controller 2 is not recognised')).toBeTruthy()
    const button = screen.getByText('Map it now')
    act(() => { (button as HTMLButtonElement).click() })

    expect(useStore.getState().remapRequest).toBe(1)
  })

  it('says nothing special for a pad the box can name', () => {
    // The flag has to mean something. If every connection carried the offer,
    // the first person to see it would learn to ignore it.
    render(<Toasts />)
    emit('gp:connected', { player: 1, label: 'PS4 Controller', unmapped: false })

    expect(screen.getByText('Controller 1 connected')).toBeTruthy()
    expect(screen.queryByText('Map it now')).toBeNull()
  })

  it('keeps the offer in-app even when the Electron HUD exists', () => {
    // Every other toast goes to the native always-on-top HUD when it is there.
    // That window draws text and cannot carry a button, so handing it this one
    // would replace a silence with an offer nobody can accept.
    const controllerToast = vi.fn()
    ;(window as { gamecore?: unknown }).gamecore = { controllerToast }

    render(<Toasts />)
    emit('gp:connected', { player: 1, label: 'Generic USB Gamepad', unmapped: true })

    expect(controllerToast).not.toHaveBeenCalled()
    expect(screen.getByText('Map it now')).toBeTruthy()
  })

  it('still hands an ordinary connection to the HUD', () => {
    // The other half: the exception must be narrow, or the HUD stops being the
    // one path for everything else.
    const controllerToast = vi.fn()
    ;(window as { gamecore?: unknown }).gamecore = { controllerToast }

    render(<Toasts />)
    emit('gp:connected', { player: 1, label: 'PS4 Controller', unmapped: false })

    expect(controllerToast).toHaveBeenCalledOnce()
    expect(screen.queryByText('Controller 1 connected')).toBeNull()
  })

  it('warns which systems a recognised pad was not set up for', () => {
    // The reference box's Xbox pad was recognised, so `unmapped` was false and
    // this took the green "connected" branch — while Ryujinx had been skipped
    // and the Switch kept running an old mapping. Nothing said so.
    render(<Toasts />)
    emit('gp:connected', {
      player: 1, label: 'Xbox Wireless Controller', unmapped: false,
      unconfigured: ['Nintendo Switch'],
    })

    expect(screen.queryByText('Controller 1 connected')).toBeNull()
    expect(screen.getByText(/Nintendo Switch/)).toBeTruthy()
  })

  it('sends that warning to the HUD, because it is where the game is', () => {
    // Unlike the "map it" offer this carries no button, so the HUD can draw
    // it — and it has to: a pad missing from one console out of thirteen is
    // only ever noticed while playing that console, which is exactly when the
    // React window is buried under the emulator.
    const controllerToast = vi.fn()
    ;(window as { gamecore?: unknown }).gamecore = { controllerToast }

    render(<Toasts />)
    emit('gp:connected', {
      player: 1, label: 'Xbox Wireless Controller', unmapped: false,
      unconfigured: ['Nintendo Switch'],
    })

    expect(controllerToast).toHaveBeenCalledOnce()
    expect(controllerToast.mock.calls[0][0]).toMatchObject({
      unconfigured: ['Nintendo Switch'],
    })
  })

  it('says when a pad got nothing because autoconfig is off', () => {
    // The trap this feature had to be designed around: someone turns autoconfig
    // off to fiddle, forgets, plugs a pad in three weeks later and nothing
    // happens — no error, no log they will read. This toast is the one moment
    // the symptom and the cause are in the same place.
    render(<Toasts />)
    emit('gp:connected', {
      player: 2, label: 'PS4 Controller', unmapped: false,
      unconfigured: [], autoconfigOff: ['PlayStation 3', 'GameCube / Wii'],
    })

    expect(screen.queryByText('Controller 2 connected')).toBeNull()
    expect(screen.getByText('Controller 2 was not configured')).toBeTruthy()
    // The cause, and where to undo it. Naming the nine systems instead would
    // read as nine faults rather than one switch.
    expect(screen.getByText(/Settings → Controllers/)).toBeTruthy()
    expect(screen.queryByText(/PlayStation 3/)).toBeNull()
  })

  it('does not hand the HUD a system list it would report as a fault', () => {
    // The HUD branches on `unconfigured` first and would draw "is not set up
    // for PlayStation 3, GameCube / Wii, …" — three of nine systems, phrased as
    // a defect, for a box doing exactly what it was told.
    const controllerToast = vi.fn()
    ;(window as { gamecore?: unknown }).gamecore = { controllerToast }

    render(<Toasts />)
    emit('gp:connected', {
      player: 1, label: 'PS4 Controller', unmapped: false,
      autoconfigOff: ['PlayStation 3'],
    })

    expect(controllerToast).toHaveBeenCalledOnce()
    const sent = controllerToast.mock.calls[0][0] as Record<string, unknown>
    expect(sent.autoconfigOff).toEqual(['PlayStation 3'])
    expect(sent.unconfigured).toBeUndefined()
  })

  it('still offers the wizard for an unknown pad while autoconfig is off', () => {
    // The wizard writes the user's SDL mapping database, not an emulator's
    // config, and that database is what makes the manual mode workable at all.
    // Suppressing the offer here would take away the tool somebody needs
    // precisely because GameCore has stopped configuring for them.
    render(<Toasts />)
    emit('gp:connected', {
      player: 1, label: 'Generic USB Gamepad', unmapped: true,
      autoconfigOff: ['PlayStation 3'],
    })

    expect(screen.getByText('Map it now')).toBeTruthy()
  })

  it('takes pointer events back so the button can actually be pressed', () => {
    // The stack is click-through so a toast never steals a press from the
    // screen behind it. A toast that OFFERS something has to take that back,
    // or its button is decorative — and nothing else here would notice.
    render(<Toasts />)
    emit('gp:connected', { player: 1, label: 'Generic USB Gamepad', unmapped: true })

    const card = screen.getByText('Map it now')
      .parentElement!.parentElement as HTMLElement
    expect(card.style.pointerEvents).toBe('auto')
  })

  it('an ordinary toast stays click-through', () => {
    render(<Toasts />)
    emit('gp:connected', { player: 1, label: 'PS4 Controller', unmapped: false })

    const card = screen.getByText('Controller 1 connected')
      .parentElement!.parentElement as HTMLElement
    expect(card.style.pointerEvents).toBe('none')
  })
})

/**
 * A themed stack.
 *
 * `Toasts` was rendered by `DefaultShell` and was not one of the parts, so a
 * theme that wrote its own tree lost every notification there is — the ROM that
 * finished uploading, the pad that went flat, the offer to map a controller
 * that does not work. Silently, and only on the machine of whoever was standing
 * in front of the TV.
 */
describe('a theme that draws its own toasts', () => {
  /** Renders the same data as text, so the assertions do not depend on a look. */
  const ThemedView = ({ toasts, onDismiss }: ToastsViewProps) => (
    <div>
      {toasts.map(t => (
        <div key={t.id}>
          <span>themed: {t.title}</span>
          {t.action && (
            <button onClick={() => { t.action!.run(); onDismiss(t.id) }}>{t.action.label}</button>
          )}
        </div>
      ))}
    </div>
  )

  it('receives the same events the default stack does', () => {
    render(<Toasts view={ThemedView} />)
    emit('game:failed', { detail: 'RPCS3 exited immediately' })

    expect(screen.getByText('themed: Could not start the game')).toBeTruthy()
  })

  it('shows what happened before a game started', () => {
    render(<Toasts view={ThemedView} />)
    emit('game:notice', { detail: 'PS3 · God of War: 2 validated patch(es) on' })

    expect(screen.getByText('themed: Before the game starts')).toBeTruthy()
  })

  it('replaces the markup and nothing else', () => {
    // The point of the seam: the theme draws, the host still decides what a
    // toast IS. A themed stack cannot quietly drop the one that carries a
    // button, because it never chose which ones exist.
    render(<Toasts view={ThemedView} />)
    emit('gp:connected', { player: 2, label: 'Generic USB Gamepad', unmapped: true })

    expect(screen.getByText('themed: Controller 2 is not recognised')).toBeTruthy()
    expect(screen.queryByText('Controller 2 is not recognised')).toBeNull()

    act(() => { (screen.getByText('Map it now') as HTMLButtonElement).click() })
    expect(useStore.getState().remapRequest).toBe(1)
  })

  it('still hands the HUD what the HUD owns', () => {
    // The handover is the host's call, not the view's. A theme cannot claim a
    // toast the native always-on-top window is supposed to draw over a
    // fullscreen emulator.
    const controllerToast = vi.fn()
    ;(window as { gamecore?: unknown }).gamecore = { controllerToast }

    render(<Toasts view={ThemedView} />)
    emit('gp:connected', { player: 1, label: 'PS4 Controller', unmapped: false })

    expect(controllerToast).toHaveBeenCalledOnce()
    expect(screen.queryByText(/^themed:/)).toBeNull()
  })
})


describe('HUD appearance and battery severity', () => {
  it('reads current root tokens for every IPC event, including a theme switch', () => {
    const controllerToast = vi.fn(), batteryToast = vi.fn()
    ;(window as { gamecore?: unknown }).gamecore = { controllerToast, batteryToast }
    render(<Toasts />)
    document.documentElement.style.setProperty('--gc-hud-panel', '#fffdf7')
    emit('gp:connected', { player: 1 })
    expect(controllerToast.mock.calls[0][0].theme.panel).toBe('#fffdf7')
    document.documentElement.style.setProperty('--gc-hud-panel', '#18263b')
    emit('gp:battery', { player: 1, level: 10, threshold: 10 })
    expect(batteryToast.mock.calls[0][0].theme.panel).toBe('#18263b')
    document.documentElement.style.removeProperty('--gc-hud-panel')
    emit('gp:disconnected', { player: 1 })
    expect(controllerToast.mock.calls[1][0].theme).toEqual({})
  })

  it('uses four distinct severity messages and theme colors in the browser', () => {
    document.documentElement.style.setProperty('--gc-hud-panel', '#fffdf7')
    document.documentElement.style.setProperty('--gc-hud-battery-5', '#ae2834')
    render(<Toasts />)
    for (const level of [25, 15, 10, 5]) emit('gp:battery', { player: 1, level })
    expect(screen.getAllByRole('status')).toHaveLength(4)
    expect(screen.getByText('Keep a charger nearby.')).toBeTruthy()
    expect(screen.getByText('Battery is running low.')).toBeTruthy()
    expect(screen.getByText('Battery very low — connect a charger.')).toBeTruthy()
    expect(screen.getByText('Battery critical — charge it now.')).toBeTruthy()
    expect(screen.getByText('Controller 1 battery at 5%').style.color).toBe('rgb(174, 40, 52)')
  })

  it('rejects hostile tokens and keeps the mapping offer in-app for 30 seconds', () => {
    vi.useFakeTimers()
    try {
      const controllerToast = vi.fn()
      ;(window as { gamecore?: unknown }).gamecore = { controllerToast }
      document.documentElement.style.setProperty('--gc-hud-panel', 'red;}</style><script>')
      document.documentElement.style.setProperty('--gc-hud-font', '"Outfit"')
      document.documentElement.style.setProperty('--gc-hud-text', 'url(javascript:alert(1))')
      render(<Toasts />)
      emit('gp:connected', { unmapped: true })
      expect(controllerToast).not.toHaveBeenCalled()
      const card = screen.getByRole('status')
      expect(card.style.background).toBe('rgba(18, 18, 26, 0.92)')
      expect(card.style.fontFamily).toBe('')
      act(() => vi.advanceTimersByTime(10000))
      expect(screen.getByText('Map it now')).toBeTruthy()
      act(() => { screen.getByText('Map it now').click() })
      expect(useStore.getState().remapRequest).toBe(1)
    } finally { vi.useRealTimers() }
  })
})


it('keeps game errors readable when the shared toast panel is light', () => {
  document.documentElement.style.setProperty('--gc-hud-panel', '#fffdf7')
  render(<Toasts />)
  emit('game:failed', { detail: 'Emulator unavailable' })
  expect(screen.getByText('Could not start the game').style.color).toBe('rgb(165, 40, 57)')
})

describe('the controller named after its profile', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    useStore.getState().setActiveProfile('', ''); useStore.getState().setPads([], {})
  })

  it('names an arriving linked pad after its profile, not the active one', async () => {
    const DS4 = '84:30:95:07:c8:1c'
    vi.stubGlobal('fetch', vi.fn(async (url: string) => ({
      ok: true, status: 200, statusText: 'OK',
      json: async () => (String(url).endsWith('/controllers/pads')
        ? { pads: [{ id: DS4, player: 1 }] }
        : { active: 'a', palette: [], profiles: [
            { id: 'a', name: 'louis', primary: true },
            { id: 'b', name: 'jimmy', primary: false, controllers: [{ id: DS4, name: 'PS4 Controller' }] }] }),
    })))
    useStore.getState().setActiveProfile('louis', '')
    render(<Toasts />)
    emit('gp:connected', { player: 1, label: 'PS4 Controller', unmapped: false })
    expect(await screen.findByText('jimmy’s controller connected')).toBeTruthy()

    // Leaving: the label it had, before the roster drops it.
    emit('gp:disconnected', { player: 1, label: 'PS4 Controller' })
    expect(screen.getByText('jimmy’s controller disconnected')).toBeTruthy()
  })
})

describe('the bios folder toast', () => {
  it('names what was filed, says what needs a look, and stays quiet otherwise', () => {
    render(<Toasts />)
    emit('bios:filed', { filed: [], attention: 0 })
    expect(screen.queryByRole('status')).toBeNull()
    emit('bios:filed', { filed: [{ label: 'Switch console keys', system: 'Nintendo Switch' }], attention: 1 })
    expect(screen.getByText('BIOS files in place')).toBeTruthy()
    expect(screen.getByText('Switch console keys for Nintendo Switch. 1 file needs a look: Settings, BIOS.')).toBeTruthy()
  })
})
