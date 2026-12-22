/**
 * Settings → Discord: the switch, and the window to sign in from.
 *
 * Signing in happens on Discord's own page, so no password passes through
 * GameCore. `discord:state` is how this page learns the account changed.
 */
export const createDiscordPage = (sdk, Rows) => {
  const { html, useState, useEffect } = sdk.ui

  return ({ active, onLeave, onLeft, seed }) => {
    const [state, setState] = useState(() => seed || null)
    const [opening, setOpening] = useState(false)
    const [msg, setMsg] = useState('')

    useEffect(() => {
      sdk.api.discord.get().then(setState).catch(() => setMsg('Could not reach the backend.'))
      return sdk.system.onWsEvent('discord:state', setState)
    }, [])

    const on = !!state && state.enabled
    const signedIn = on && state.signed_in

    const rows = state ? [
      {
        id: 'on', type: 'toggle', value: on,
        label: 'Discord', desc: 'Hold Guide / PS to open or close it, in a game or in the menu',
      },
      ...(on ? [{
        id: 'open', type: 'action', busy: opening && 'Opening…',
        label: signedIn ? 'Open Discord' : 'Connect my account', label2: 'Open',
        desc: signedIn
          ? 'Your account is connected on this box'
          : 'Scan the code with the Discord app on your phone, or type your password',
      }] : []),
    ] : []

    const onSet = (_id, enabled) => {
      setMsg('')
      sdk.api.discord.setConfig(enabled).then(setState).catch(() => setMsg('Could not change the setting.'))
    }

    const onAct = () => {
      if (opening) return
      setMsg(''); setOpening(true)
      sdk.api.discord.open().then(setState).catch((e) => setMsg(e.message)).finally(() => setOpening(false))
    }

    return html`
      <${Rows} rows=${rows} active=${active} onLeave=${onLeave} onLeft=${onLeft}
        onSet=${onSet} onAct=${onAct}
        title="Discord"
        state=${on ? 'ON' : ''}
        sub="The game pauses while Discord is on the screen. A call goes on when you return to the game, and ends when you turn Discord off."
        aside=${msg ? html`<div class="gcs-wifi-msg" role="status">${msg}</div>` : null} />`
  }
}
