/**
 * Owns the active theme: loads it, hands its surfaces out, and gets out of the
 * way the moment it misbehaves.
 *
 * Three recovery layers, in the order the user meets them:
 *   1. a surface throws  → that surface falls back to the default (ErrorBoundary
 *      in ThemeSurface does this, and calls noteSurfaceCrash below);
 *   2. CRASH_LIMIT crashes → the theme is refused at load and safe mode is set;
 *   3. L1+R1 held         → the default theme is forced from anywhere, even if
 *      nothing renders at all.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  clearThemeStyles, fetchThemeIndex, loadTheme, setActiveTheme,
  type SurfaceMap, type ThemeManifest,
} from '../lib/themeLoader'
import {
  clearCrashes, clearFetchReloads, clearSafeMode, getSafeMode, isBlocked,
  isFetchFailure, recordCrash, reloadAfterFetchFailure, setSafeMode, type SafeModeInfo,
} from '../lib/themeSafety'
import { clearThemeSounds } from '../lib/sounds'
import { clearThemeRumble } from '../lib/rumble'
import { onGamepadFrame, GP_BTN } from './useGamepad'
import { onWsEvent } from './useWebSocket'
import { useStore, isPlaying } from '../store'
import { markBootStep } from '../lib/boot'

/** How long L1+R1 must be held to force the default theme. */
const RESCUE_HOLD_MS = 2000

/**
 * A theme that has rendered this long without a surface crashing is considered
 * stable, and its crash history is forgotten.
 *
 * Loading the module successfully is NOT that signal: surfaces crash after the
 * module loads, so clearing the counter at load time meant a theme that broke
 * on every boot never reached the limit and looped forever.
 */
const STABLE_AFTER_MS = 20000

export interface ThemeState {
  /** The theme's shell, or undefined to use the default frontend. */
  shell?: SurfaceMap['shell']
  /** Its boot animation. Present whenever `shell` is — themes are all-or-nothing. */
  splash?: SurfaceMap['splash']
  /**
   * Its session bar, if it drew one. Optional in a way `shell` and `splash`
   * are not: the host has a working one behind this, so a theme omitting it
   * loses its own styling and nothing else. See themeLoader's
   * OPTIONAL_SURFACES for why it may not be lost entirely.
   */
  sessionBar?: SurfaceMap['sessionBar']
  /** Its session menu — the L2 panel. Optional for the same reason. */
  sessionMenu?: SurfaceMap['sessionMenu']
  /** Its launch/resume/suspend handover, placed in a host-owned overlay. */
  ceremony?: SurfaceMap['ceremony']
  /** Its dress for "Who's using this controller?"; the host's when absent. */
  whoIsPlaying?: SurfaceMap['whoIsPlaying']
  /** Kept for the settings page: what the loader actually resolved. */
  surfaces: SurfaceMap
  /** Active theme id, or null for the built-in default. */
  themeId: string | null
  manifest: ThemeManifest | null
  loading: boolean
  /** Set when a theme was refused; the settings page shows it. */
  safeMode: SafeModeInfo | null
  /** Remounts boundaries when the theme changes. */
  resetKey: string
  reload: () => void
  select: (id: string | null) => Promise<void>
  noteShellCrash: () => void
}

export function useTheme(): ThemeState {
  const [surfaces, setSurfaces] = useState<SurfaceMap>({})
  const [themeId, setThemeId] = useState<string | null>(null)
  const [manifest, setManifest] = useState<ThemeManifest | null>(null)
  const [loading, setLoading] = useState(true)
  const [safeMode, setSafe] = useState<SafeModeInfo | null>(() => getSafeMode())
  const [nonce, setNonce] = useState(0)

  const activeIdRef = useRef<string | null>(null)
  const selectRef = useRef<(id: string | null) => Promise<void>>(async () => {})
  const stableTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  const apply = useCallback(async () => {
    setLoading(true)
    // Cleared here, at the top, rather than on each way out.
    //
    // Below this line are five paths that end with the default UI on screen —
    // no theme selected, theme not installed, incompatible, blocked, threw —
    // and clearThemeStyles is only on two of them. Sounds are worse than a
    // stale stylesheet when that happens: you cannot see them, so a rescued box
    // still answering every press in the voice of the theme you just escaped
    // reads as the rescue having failed. loadTheme reinstalls the set a few
    // lines later on the one path that keeps a theme.
    clearThemeSounds()
    clearThemeRumble()
    let reloading = false
    try {
      const index = await fetchThemeIndex()
      const id = index.active
      activeIdRef.current = id

      if (!id) {
        clearThemeStyles()
        setSurfaces({}); setThemeId(null); setManifest(null)
        return
      }

      const m = index.themes.find(t => t.id === id) || null
      if (!m) {
        console.warn(`[gamecore] active theme "${id}" is not installed — using default`)
        setSurfaces({}); setThemeId(null); setManifest(null)
        return
      }
      if (!m.compatible) {
        setSafeMode(id, `needs SDK v${m.api}, this build speaks v${index.sdk_version}`)
        setSafe(getSafeMode())
        setSurfaces({}); setThemeId(null); setManifest(m)
        return
      }
      if (isBlocked(id)) {
        setSafeMode(id, 'it crashed repeatedly, so loading was refused')
        setSafe(getSafeMode())
        setSurfaces({}); setThemeId(null); setManifest(m)
        return
      }

      const loaded = await loadTheme(m, { selectTheme: (id) => selectRef.current(id) })
      setSurfaces(loaded); setThemeId(id); setManifest(m)
      clearFetchReloads()
      // Forget older failures only once it has actually stayed up (see above).
      if (stableTimer.current) clearTimeout(stableTimer.current)
      stableTimer.current = setTimeout(() => clearCrashes(id), STABLE_AFTER_MS)
    } catch (e) {
      // Stay on the boot screen until the reload; the default UI would flash.
      if (isFetchFailure(e) && reloadAfterFetchFailure()) { reloading = true; return }
      const id = activeIdRef.current
      const reason = e instanceof Error ? e.message : String(e)
      console.error('[gamecore] theme load failed:', e)
      if (id) {
        recordCrash(id)
        setSafeMode(id, reason)
        setSafe(getSafeMode())
      }
      clearThemeStyles()
      setSurfaces({}); setThemeId(null)
    } finally {
      if (!reloading) setLoading(false)
    }
  }, [])

  useEffect(() => { apply() }, [apply, nonce])

  useEffect(() => () => { if (stableTimer.current) clearTimeout(stableTimer.current) }, [])

  /**
   * A theme swap replaces the whole frontend, so it starts from the top.
   *
   * Focus and page live in the store and survive the swap, which left the
   * player looking at page 3 of a dashboard they had never seen — and often at
   * a tile that no longer exists in the same place. Keyed on the *mounted*
   * theme, so it also fires when a broken theme falls back to the default.
   */
  const mountedThemeRef = useRef<string | null | undefined>(undefined)
  useEffect(() => {
    if (loading) return
    // The first of the three facts the boot waits on. "Resolved" includes a
    // theme that failed and fell back to the default: either is an answer, and
    // only "still asking" is not. See lib/boot.ts.
    markBootStep('theme')
    if (mountedThemeRef.current === undefined) { mountedThemeRef.current = themeId; return }
    if (mountedThemeRef.current === themeId) return
    mountedThemeRef.current = themeId
    // A new theme lays the grid out differently: start it from the top.
    useStore.setState({ gridPage: 0, gridFocusIdx: 0 })
    useStore.getState().goHome()
  }, [themeId, loading])

  // Another client (or the settings page) changed the selection.
  useEffect(() => onWsEvent('theme:changed', () => setNonce(n => n + 1)), [])

  // ── Rescue: hold L1+R1 ──────────────────────────────────────────────────────
  useEffect(() => {
    let since = 0
    return onGamepadFrame(gp => {
      // Never while a game is running. L1+R1 held for two seconds is ordinary
      // play input — Dolphin's triggers, PS3 and PSP shoulders — and the UI is
      // still polling the pad behind any emulator whose system has no bezel
      // (a bezel hides mainWindow, which suspends rAF; without one the window
      // merely sits behind the game). So the theme reset itself mid-game, which
      // is what "the box changes theme on its own" was.
      //
      // onGamepadFrame is outside useGamepad's own `playing` guard by design,
      // so acting on a frame means checking here. Quitting the game (double PS)
      // costs nothing and the rescue is available again immediately.
      if (isPlaying()) { since = 0; return }
      const held = !!gp?.buttons?.[GP_BTN.L1]?.pressed && !!gp?.buttons?.[GP_BTN.R1]?.pressed
      if (!held) { since = 0; return }
      const now = performance.now()
      if (!since) { since = now; return }
      if (now - since < RESCUE_HOLD_MS) return
      since = 0
      const id = activeIdRef.current
      if (!id) return   // already on the default theme, nothing to rescue from
      console.warn('[gamecore] rescue combo held — forcing the default theme')
      setSafeMode(id, 'the rescue combo (L1+R1) was held')
      setSafe(getSafeMode())
      setActiveTheme(null).catch(() => {})
      setSurfaces({}); setThemeId(null)
      activeIdRef.current = null
    })
  }, [])

  const noteShellCrash = useCallback(() => {
    const id = activeIdRef.current
    if (!id) return
    // It is not stable after all — cancel the amnesty.
    if (stableTimer.current) { clearTimeout(stableTimer.current); stableTimer.current = null }
    const n = recordCrash(id)
    console.error(`[gamecore] theme ${id}: shell crashed (${n})`)
  }, [])

  const select = useCallback(async (id: string | null) => {
    // A deliberate pick clears both the block and the safe-mode notice.
    clearSafeMode(); setSafe(null)
    if (id) clearCrashes(id)
    await setActiveTheme(id)
    setNonce(n => n + 1)
  }, [])

  // The SDK hands themes a `select`, but a theme is built during apply(), which
  // runs before this callback exists. The ref closes that ordering gap without
  // making the loader depend on render order.
  useEffect(() => { selectRef.current = select }, [select])

  return {
    shell: surfaces.shell, splash: surfaces.splash, sessionBar: surfaces.sessionBar,
    sessionMenu: surfaces.sessionMenu, ceremony: surfaces.ceremony,
    whoIsPlaying: surfaces.whoIsPlaying,
    surfaces, themeId, manifest, loading, safeMode,
    resetKey: `${themeId ?? 'default'}:${nonce}`,
    reload: () => setNonce(n => n + 1),
    select, noteShellCrash,
  }
}
