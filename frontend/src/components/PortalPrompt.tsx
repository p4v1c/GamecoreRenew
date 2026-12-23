/**
 * "This Wi-Fi needs you to sign in" — a hotel, train or Wifirst portal.
 *
 * Host-owned and drawn over whichever shell is up, like WhoIsPlaying: a theme
 * that forgot it would leave the box joined to a network that never reaches
 * the internet, with nothing saying why. Detection is the backend's
 * (services/captive_portal.py); it says `wifi:portal` after a join, and this
 * also asks once when the interface is ready — the box may have woken up on a
 * saved hotel network with nobody joining anything.
 *
 * X opens the gamepad Browser on the sign-in page, which closes itself once
 * the network lets us through. O dismisses.
 *
 * It comes up by itself, over whatever is open, and takes every button before
 * the page under it: that page is Settings > Wi-Fi more often than not, where
 * the same X disconnected the network it had just joined.
 */
import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import { useStore } from '../store'
import { onWsEvent } from '../hooks/useWebSocket'
import { Overlay } from './ui'

/** Every button but Guide, which is the host's (App.tsx). */
const BUTTONS = ['dpad-up', 'dpad-down', 'dpad-left', 'dpad-right', 'confirm', 'back', 'x', 'y',
  'menu', 'power', 'l1', 'r1', 'l2', 'r2'].map(b => `gp:${b}`)

export default function PortalPrompt({ ready }: { ready: boolean }) {
  const [portal, setPortal] = useState<{ ssid: string } | null>(null)
  const [msg, setMsg] = useState('')
  // The backend first asks the network again, for up to 5 s.
  const [opening, setOpening] = useState(false)
  const openingRef = useRef(false)
  const playing = useStore(s => s.sessionGameKey !== null)

  useEffect(() => onWsEvent('wifi:portal', (d) => {
    setMsg('')
    setPortal({ ssid: String((d as { ssid?: string })?.ssid || '') })
  }), [])

  useEffect(() => {
    if (!ready) return
    api.wifi.portal()
      .then(r => { if (r.state === 'portal') setPortal(p => p ?? { ssid: '' }) })
      .catch(() => { /* an older backend, or no network stack: nothing to say */ })
  }, [ready])

  const open = !!portal && ready && !playing
  useEffect(() => {
    if (!open) return
    useStore.getState().openModal()
    return () => useStore.getState().closeModal()
  }, [open])

  const signIn = () => {
    if (openingRef.current) return
    openingRef.current = true
    setOpening(true); setMsg('')
    api.wifi.openPortal()
      .then(r => { if (r.ok || r.state === 'online') setPortal(null); else setMsg('No sign-in page found — try again in a moment.') })
      .catch(e => setMsg(String(e?.message || 'Could not open the browser.')))
      .finally(() => { openingRef.current = false; setOpening(false) })
  }
  useEffect(() => {
    if (!open) return
    const take = (e: Event) => {
      e.stopImmediatePropagation()
      if (e.type === 'gp:confirm') signIn()
      else if (e.type === 'gp:back') setPortal(null)
    }
    // Capture: before the listeners of the page under it, whenever they came.
    BUTTONS.forEach(b => window.addEventListener(b, take, true))
    return () => BUTTONS.forEach(b => window.removeEventListener(b, take, true))
  }, [open]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!open) return null
  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 950 }}>
      <Overlay onClose={() => setPortal(null)} width={560}>
        <div role="alertdialog" aria-labelledby="portal-title" aria-describedby="portal-description">
          <div style={{ fontSize: 14, opacity: 0.55, marginBottom: 16 }}>WI-FI SIGN-IN</div>
          <h2 id="portal-title" style={{ fontSize: 28, margin: '0 0 14px' }}>
            {portal.ssid ? <>“{portal.ssid}” needs you to sign in</> : 'This network needs you to sign in'}
          </h2>
          <p id="portal-description" style={{ lineHeight: 1.65, opacity: 0.72, margin: 0 }}>
            The box is connected, but the internet stays closed until you accept
            the network’s sign-in page — like in a hotel or on a train.
          </p>
          {msg && <p style={{ color: '#ff8a8a', margin: '16px 0 0' }}>{msg}</p>}
          <div style={{ display: 'flex', gap: 12, marginTop: 26 }}>
            <button autoFocus onClick={signIn} style={btn(true)}>
              {opening ? 'Opening…' : '✕ Sign in'}
            </button>
            <button onClick={() => setPortal(null)} style={btn(false)}>○ Later</button>
          </div>
        </div>
      </Overlay>
    </div>
  )
}

const btn = (primary: boolean) => ({
  flex: primary ? 2 : 1, padding: '14px 18px', cursor: 'pointer', font: 'inherit', color: '#fff',
  border: '1px solid var(--gc-overlay-border, rgba(255,255,255,.15))',
  borderRadius: 'var(--gc-overlay-radius, 16px)',
  background: primary ? 'var(--gc-accent, rgba(255,255,255,.18))' : 'rgba(255,255,255,.06)',
})
