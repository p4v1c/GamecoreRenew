/**
 * The way back to a suspended game, and why the host owns it.
 *
 * Suspending is reached through a gesture the core reserves — double Home, in
 * RESERVED_EVENTS precisely so no theme can take the one binding that gets a
 * player out of a game. The way back has to be owned the same way. A theme that
 * simply forgot to draw a session bar would otherwise leave a frozen emulator
 * holding several gigabytes of memory with nothing on screen able to resume or
 * close it, and the player's only remaining move would be the power button.
 *
 * So the host always mounts a bar, and a theme exporting `sessionBar` replaces
 * the picture rather than the guarantee.
 */
import { render, screen, act, cleanup, fireEvent } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import SessionBar, { type SessionBarProps } from './SessionBar'
import { useStore, type BackgroundSession } from '../store'
import { api } from '../api'
import { ThemeProvider } from './ThemeSurface'

// The backend's evdev monitor reports PS ×2 over the socket, on pads where
// Chromium never sees the guide button at all.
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

const SUSPENDED: BackgroundSession = {
  gameKey: 'Zelda_(USA).iso', systemId: 'dolphin', session: 1, kind: 'game' }
const APP: BackgroundSession = {
  gameKey: 'stremio', systemId: 'stremio', session: 2, kind: 'app' }

const held = (...s: BackgroundSession[]) =>
  act(() => { useStore.setState({ backgroundSessions: s }) })

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.useRealTimers()
  useStore.setState({ sessionGameKey: null, sessionSystemId: null,
                      backgroundSessions: [], modalDepth: 0, transition: null })
  wsHandlers.clear()
})

const themeWithHold = {
  manifest: { launch: { ms: 100 } }, surfaces: {}, themeId: 'test', loading: false,
  safeMode: null, resetKey: 'test', reload: () => {}, select: async () => {},
  noteShellCrash: () => {},
} as any

const renderWithHold = () => {
  render(<ThemeProvider value={themeWithHold}><SessionBar /></ThemeProvider>)
  held(SUSPENDED)
}

describe('the host bar', () => {
  it('is not on screen when nothing is suspended', () => {
    render(<SessionBar />)
    expect(screen.queryByRole('region', { name: /suspended/i })).toBeNull()
  })

  it('appears as soon as something is', () => {
    render(<SessionBar />)
    held(SUSPENDED)
    expect(screen.getByRole('region', { name: /suspended/i })).toBeTruthy()
    // The ROM filename is not a title. `Zelda_(USA).iso` is what the box keys
    // the session by; what the player is shown is what they would recognise.
    expect(screen.getByText('Zelda')).toBeTruthy()
  })

  it('is above the theme decoration (400) and under the dialogs (500)', () => {
    render(<SessionBar />)
    held(SUSPENDED)
    const layer = Number(screen.getByRole('region', { name: /suspended/i }).parentElement!.style.zIndex)
    expect(layer).toBeGreaterThan(400)
    expect(layer).toBeLessThan(500)
  })

  it('names an application by its pack label, not its id', async () => {
    vi.spyOn(api.systems, 'list').mockResolvedValue([{ id: 'stremio', kind: 'app', label: 'Stremio' }] as never)
    render(<SessionBar />)
    held(APP)
    expect(await screen.findByText('Stremio')).toBeTruthy()
    expect(screen.queryByText('stremio')).toBeNull()
  })

  it('says application, not game, when that is what it is', () => {
    // Getting this wrong is the interface talking about a game the player
    // never started. A tile with no ROM launches with game_key === system_id.
    render(<SessionBar />)
    held(APP)
    expect(screen.getByText(/close application/i)).toBeTruthy()
    expect(screen.queryByText(/close game/i)).toBeNull()
  })

  it('resumes the run it is showing, by number', async () => {
    const resume = vi.spyOn(api.games, 'foreground').mockResolvedValue({} as never)
    render(<SessionBar />)
    held(SUSPENDED)
    await act(async () => {
      fireEvent.click(screen.getByText(/resume game/i))
    })
    expect(resume).toHaveBeenCalledWith(1)
  })

  it('asks before closing, rather than ending a session on one click', async () => {
    // This used to end the session outright. Ending one is the only action here
    // that cannot be undone — an emulator with unsaved progress is gone — and it
    // should not be one stray click away. The click now opens the same
    // confirmation the pad gets.
    const kill = vi.spyOn(api.games, 'kill').mockResolvedValue({} as never)
    render(<SessionBar />)
    held(SUSPENDED)
    await act(async () => { fireEvent.click(screen.getByText(/close game/i)) })
    expect(kill).not.toHaveBeenCalled()
    expect(screen.getByText(/anything it has not saved is lost/i)).toBeTruthy()

    // Two buttons say "Close game" now — the bar's, which asks, and the
    // confirmation's, which does it. The menu is rendered after the bar.
    await act(async () => {
      const buttons = screen.getAllByRole('button', { name: /close game/i })
      fireEvent.click(buttons[buttons.length - 1])
      await Promise.resolve()
    })
    // By number and not bare: a bare kill ends whatever is on the SCREEN, which
    // while an app is running is the app, not the game the player pointed at.
    expect(kill).toHaveBeenCalledWith(1)
  })
})

describe('the resume handover', () => {
  it('waits for the theme ceremony before foregrounding the session', async () => {
    vi.useFakeTimers()
    const foreground = vi.spyOn(api.games, 'foreground').mockResolvedValue({} as never)
    renderWithHold()

    fireEvent.click(screen.getByText(/resume game/i))
    expect(useStore.getState().transition).toBe('resume')
    expect(foreground).not.toHaveBeenCalled()
    await act(async () => { await vi.advanceTimersByTimeAsync(99) })
    expect(foreground).not.toHaveBeenCalled()
    await act(async () => { await vi.advanceTimersByTimeAsync(1) })
    expect(foreground).toHaveBeenCalledWith(1)
    expect(useStore.getState().transition).toBeNull()
  })

  it('closes the session menu before running the same held resume', async () => {
    vi.useFakeTimers()
    const foreground = vi.spyOn(api.games, 'foreground').mockResolvedValue({} as never)
    renderWithHold()
    act(() => { window.dispatchEvent(new CustomEvent('gp:guide')) })
    expect(screen.getByText(/suspended session/i)).toBeTruthy()

    const resumeButtons = screen.getAllByText(/resume game/i)
    fireEvent.click(resumeButtons[resumeButtons.length - 1])
    expect(useStore.getState().transition).toBeNull()
    await act(async () => { await vi.advanceTimersByTimeAsync(150) })
    expect(useStore.getState().transition).toBe('resume')
    expect(foreground).not.toHaveBeenCalled()
    await act(async () => { await vi.advanceTimersByTimeAsync(100) })
    expect(foreground).toHaveBeenCalledWith(1)
    expect(useStore.getState().transition).toBeNull()
  })

  it('clears the ceremony after a failed resume', async () => {
    vi.useFakeTimers()
    vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.spyOn(api.games, 'foreground').mockRejectedValue(new Error('resume failed'))
    renderWithHold()
    fireEvent.click(screen.getByText(/resume game/i))
    await act(async () => { await vi.advanceTimersByTimeAsync(100) })
    expect(useStore.getState().transition).toBeNull()
  })
})

describe('a theme that draws its own', () => {
  it('replaces the picture', () => {
    const Themed = ({ sessions }: SessionBarProps) =>
      <div data-testid="themed">{sessions.length} on the ledge</div>
    render(<SessionBar view={Themed} />)
    held(SUSPENDED)
    expect(screen.getByTestId('themed').textContent).toBe('1 on the ledge')
  })

  it('cannot remove the bar by omitting it', () => {
    // The whole guarantee, in one assertion: no `view`, and the bar is still
    // there with a way out of the suspended session.
    render(<SessionBar view={undefined} />)
    held(SUSPENDED)
    expect(screen.getByRole('region', { name: /suspended/i })).toBeTruthy()
    expect(screen.getByText(/close game/i)).toBeTruthy()
  })
})

describe('who owns the pad', () => {
  it('does not claim it while a game is on the screen', () => {
    // A resumed game owns the pad. If the bar still answered ✕ here, one press
    // would both act on the bar and reach the game behind it.
    render(<SessionBar />)
    act(() => {
      useStore.setState({ backgroundSessions: [SUSPENDED], sessionGameKey: 'stremio' })
    })
    expect(screen.getByRole('region', { name: /suspended/i })
      .querySelector('[data-testid]')).toBeNull()
    // `active` is what a theme draws its cursor from; false means "not mine".
    expect(screen.getByText(/resume game/i).getAttribute('disabled')).toBeNull()
  })

  it('does not claim it while a modal is open', () => {
    const Themed = ({ active }: SessionBarProps) =>
      <div data-testid="active">{String(active)}</div>
    render(<SessionBar view={Themed} />)
    act(() => {
      useStore.setState({ backgroundSessions: [SUSPENDED], modalDepth: 1 })
    })
    expect(screen.getByTestId('active').textContent).toBe('false')
  })

  it('claims it when the screen is clear', () => {
    const Themed = ({ active }: SessionBarProps) =>
      <div data-testid="active">{String(active)}</div>
    render(<SessionBar view={Themed} />)
    held(SUSPENDED)
    expect(screen.getByTestId('active').textContent).toBe('true')
  })
})

describe('a theme whose bar throws', () => {
  it('does not take the way back to the suspended game with it', () => {
    // The guarantee, tested at its weakest point. A theme cannot remove the bar
    // by OMITTING it — that was already covered — but it could remove it by
    // CRASHING, which is the same outcome by a route nobody had checked: a
    // frozen emulator holding gigabytes with nothing on screen able to reach it,
    // and the player's only remaining move the power button.
    const Exploding = () => { throw new Error('theme bar blew up') }
    vi.spyOn(console, 'error').mockImplementation(() => {})
    render(<SessionBar view={Exploding} />)
    held(SUSPENDED)
    expect(screen.getByRole('region', { name: /suspended/i })).toBeTruthy()
    expect(screen.getByText(/close game/i)).toBeTruthy()
  })
})

describe('using it with a controller', () => {
  const gp = (name: string) => act(() => { window.dispatchEvent(new CustomEvent(name)) })

  it('does not take ✕ from the screen it is drawn over', () => {
    // The bar sits on top of a live dashboard, and `HomeScreen` binds ✕ too.
    // Taking it here meant one press resumed the session AND opened whatever
    // tile the cursor was on.
    const resume = vi.spyOn(api.games, 'foreground').mockResolvedValue({} as never)
    render(<SessionBar />)
    held(SUSPENDED)
    gp('gp:confirm')
    expect(resume).not.toHaveBeenCalled()
  })

  it('opens on PS ×2, the button that suspended the game', () => {
    render(<SessionBar />)
    held(SUSPENDED)
    gp('gp:guide')
    expect(screen.getByText(/close game…/i)).toBeTruthy()
  })

  it('opens on PS ×2 seen by the backend, when Chromium hides the button', () => {
    render(<SessionBar />)
    held(SUSPENDED)
    ws('gp:guide', { action: 'home', gesture: 'guide' })
    expect(screen.getByText(/close game…/i)).toBeTruthy()
  })

  it('stays shut on the PS ×2 that suspended the game', () => {
    // The backend announces that suspend as `backgrounded`; the player asked
    // to leave the game, not for a menu about it.
    render(<SessionBar />)
    held(SUSPENDED)
    ws('gp:guide', { action: 'backgrounded', gesture: 'guide' })
    expect(screen.queryByText(/close game…/i)).toBeNull()
  })

  it('stays shut when the browser reports that same PS ×2 after the suspend', () => {
    // Chromium sees the presses a frame or two after evdev. By then the store
    // already holds the game in the background, and the menu opened or not
    // depending on which report won.
    render(<SessionBar />)
    held(SUSPENDED)
    act(() => {
      window.dispatchEvent(new CustomEvent('gp:guide', { detail: { fromGame: true } }))
    })
    expect(screen.queryByText(/close game…/i)).toBeNull()
  })

  it('leaves L2 to the theme, even with a session suspended', () => {
    // Shelf flips its box on L2. The menu used to open on the same press.
    render(<SessionBar />)
    held(SUSPENDED)
    gp('gp:l2')
    expect(screen.queryByText(/close game…/i)).toBeNull()
    expect(useStore.getState().modalDepth).toBe(0)
  })

  it('stays shut on PS ×2 when there is nothing suspended', () => {
    render(<SessionBar />)
    gp('gp:guide')
    expect(screen.queryByText(/keep it running|close game…/i)).toBeNull()
  })

  it('opens from the power menu once that menu has closed', () => {
    // The power menu asks while its own modal is still counted.
    render(<SessionBar />)
    held(SUSPENDED)
    act(() => { useStore.setState({ modalDepth: 1 }); useStore.getState().requestSessionMenu() })
    expect(screen.queryByText(/close game…/i)).toBeNull()
    act(() => { useStore.setState({ modalDepth: 0 }) })
    expect(screen.getByText(/close game…/i)).toBeTruthy()
  })

  it('reaches Close with the pad, which a pointer-only button never did', async () => {
    const kill = vi.spyOn(api.games, 'kill').mockResolvedValue({} as never)
    render(<SessionBar />)
    held(SUSPENDED)
    gp('gp:guide')
    gp('gp:dpad-down')          // Resume → Close…
    gp('gp:confirm')            // asks first
    expect(screen.getByText(/anything it has not saved is lost/i)).toBeTruthy()
    gp('gp:dpad-down')          // Keep → Close
    await act(async () => { gp('gp:confirm'); await Promise.resolve() })
    expect(kill).toHaveBeenCalledWith(1)
  })

  it('takes the pad away from everything underneath while it is up', () => {
    render(<SessionBar />)
    held(SUSPENDED)
    expect(useStore.getState().modalDepth).toBe(0)
    gp('gp:guide')
    expect(useStore.getState().modalDepth).toBe(1)
    gp('gp:back')
    expect(useStore.getState().modalDepth).toBe(0)
  })

  it('backs out of the confirmation without ending anything', () => {
    const kill = vi.spyOn(api.games, 'kill').mockResolvedValue({} as never)
    render(<SessionBar />)
    held(SUSPENDED)
    gp('gp:guide'); gp('gp:dpad-down'); gp('gp:confirm')
    gp('gp:back')
    expect(screen.queryByText(/anything it has not saved is lost/i)).toBeNull()
    expect(kill).not.toHaveBeenCalled()
  })
})
