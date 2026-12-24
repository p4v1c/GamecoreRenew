/**
 * The applications that are playing, and how to turn one up, down or off.
 * Shared by the two Audio pages (audio.js and AudioPage.tsx).
 */
const POLL_MS = 1500

/** `hooks` is React's, `audio` is `api.audio`. The hook returns `{ apps, failed, setVolume, toggleMute }`. */
export const createUseAppVolumes = ({ useState, useEffect, useRef }, audio) => () => {
  // null until the first answer.
  const [apps, setApps] = useState(null)
  const [failed, setFailed] = useState(false)
  // Read by the presses: two of them may come before the next drawing.
  const now = useRef([])
  // Every order counts. A list read before the last one shows the old level.
  const orders = useRef({ sent: 0, waiting: 0 })
  const alive = useRef(true)

  const show = (list) => { now.current = list; setApps(list) }
  const read = () => {
    const before = orders.current.sent
    return audio.apps().then((list) => {
      if (!alive.current) return
      setFailed(false)
      if (!orders.current.waiting && orders.current.sent === before) show(Array.isArray(list) ? list : [])
    }).catch(() => { if (alive.current) { setFailed(true); show([]) } })
  }

  useEffect(() => {
    alive.current = true
    let timer
    // After the answer, not on a clock: a slow box is not asked twice at once.
    const loop = () => read().then(() => { if (alive.current) timer = setTimeout(loop, POLL_MS) })
    loop()
    return () => { alive.current = false; clearTimeout(timer) }
  }, [])

  const order = (id, change, shown) => {
    show(now.current.map((a) => (a.id === id ? { ...a, ...shown } : a)))
    orders.current.sent += 1
    orders.current.waiting += 1
    // A refusal needs no message: the next reading shows the level as it is.
    audio.setApp(id, change).catch(() => {}).finally(() => { orders.current.waiting -= 1 })
  }

  return {
    apps, failed,
    setVolume: (id, volume) => {
      const app = now.current.find((a) => a.id === id)
      if (app) order(id, { volume }, { volume, muted: volume > 0 ? false : app.muted })
    },
    toggleMute: (id) => {
      const app = now.current.find((a) => a.id === id)
      if (app) order(id, { muted: !app.muted }, { muted: !app.muted })
    },
  }
}

/** The sentence shown when there is no application to list, or null. */
export const appsNote = ({ apps, failed }) => {
  if (failed) return ['Applications unavailable', 'The sound system did not answer. Trying again.']
  if (!apps) return ['Looking for applications', 'One moment.']
  if (!apps.length) return ['No application is playing', 'A game, Discord or YouTube appears here once it plays sound.']
  return null
}

/** Under an application's name. */
export const appNote = (a) =>
  `${a.paused ? 'Paused. ' : ''}${a.muted ? 'Press ✕ to hear it again.' : 'Press ✕ to mute.'}`
