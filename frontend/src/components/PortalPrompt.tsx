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
 */
import { useEffect, useState } from 'react'
import { api } from '../api'
import { useStore } from '../store'
import { onGp } from '../hooks/useGamepad'
import { onWsEvent } from '../hooks/useWebSocket'
import { Overlay } from './ui'

export default function PortalPrompt({ ready }: { ready: boolean }) {
  const [portal, setPortal] = useState<{ ssid: string } | null>(null)
  const [msg, setMsg] = useState('')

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

  const open = !!portal && ready
  useEffect(() => {
    if (!open) return
    useStore.getState().openModal()
    return () => useStore.getState().closeModal()
  }, [open])

  const signIn = () => {
    setMsg('')
    api.wifi.openPortal()
      .then(r => { if (r.ok || r.state === 'online') setPortal(null); else setMsg('No sign-in page found — try again in a moment.') })
      .catch(e => setMsg(String(e?.message || 'Could not open the browser.')))
  }
  useEffect(() => {
    if (!open) return
    const offs = [onGp('gp:confirm', signIn), onGp('gp:back', () => setPortal(null))]
    return () => offs.forEach(off => off())
  }, [open]) // eslint-disable-line react-hooks/exhaustive-deps

  if (!open) return null
  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 940 }}>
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
              ✕ Sign in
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
