// GameCore Browser — what the pad does: cursor, scrolling, clicks, virtual keyboard.
'use strict'
const wv = document.getElementById('wv')
const kb = document.getElementById('kb')
const cursorEl = document.getElementById('cursor')
const help = document.getElementById('help')
const progress = document.getElementById('progress')
const toastEl = document.getElementById('toast')
const askEl = document.getElementById('ask')

const params = new URLSearchParams(location.search)
const START = params.get('start') || 'https://www.google.com/'
// Opened by GameCore on the sign-in page of a Wi-Fi network (hotel, train…).
const PORTAL = params.get('portal') === '1'
// Kept on Discord by the backend (discord.js): no address bar, no home page.
const DISCORD = params.get('discord') === '1'
document.body.classList.toggle('discord', DISCORD)
wv.setAttribute('partition', 'persist:web')
wv.src = START

// Buttons in the "standard" mapping (DualSense/DS4/Xbox under Chromium).
const B = { X: 0, O: 1, SQ: 2, TR: 3, L1: 4, R1: 5, L2: 6, R2: 7, SHARE: 8, OPT: 9, L3: 10, R3: 11, UP: 12, DOWN: 13, LEFT: 14, RIGHT: 15, PS: 16 }
const DEAD = 0.14
const CURSOR_MAX = 1500        // px/s with the stick fully pushed (1080p)
const SCROLL_MAX = 2400        // px/s
const REPEAT_DELAY = 380, REPEAT_RATE = 75

const cur = { x: innerWidth / 2, y: innerHeight / 2, down: false }
let lastClickAt = 0
let edit = null               // the page's field being edited: {type, value, placeholder}
let kbTarget = null           // 'page' | 'url'
const ZOOM_TV = 1.25         // readable from 3 m on a 1080p TV
let zoom = ZOOM_TV
let hover = false            // the cursor is over something that can be clicked
let chordAt = 0
let lastActive = performance.now()

// ---------- to the page ----------
function mouse(type, extra = {}) {
  return wv.sendInputEvent({ type, x: Math.round(cur.x), y: Math.round(cur.y), button: 'left', clickCount: 1, ...extra })
}
async function press() {
  cur.down = true
  const at = lastClickAt = performance.now()
  // In a captcha (pointer.js), it does not ask for the keyboard: the page often
  // takes the focus back to its own field, and the keyboard would cover it all.
  if (await mouse('mouseDown') === 'frame' && lastClickAt === at) lastClickAt = -Infinity
}
function key(code, char) {
  wv.sendInputEvent({ type: 'keyDown', keyCode: code })
  if (char) wv.sendInputEvent({ type: 'char', keyCode: char })
  wv.sendInputEvent({ type: 'keyUp', keyCode: code })
}
function drawCursor() { cursorEl.style.transform = `translate(${cur.x}px, ${cur.y}px)` + (cur.down ? ' scale(.72)' : '') }

function toast(msg, ms = 1400) {
  toastEl.textContent = msg; toastEl.hidden = false
  clearTimeout(toast.t); toast.t = setTimeout(() => { toastEl.hidden = true }, ms)
}
function toUrl(text) {
  const t = text.trim()
  if (!t) return null
  if (/^[a-z]+:\/\//i.test(t)) return t
  if (/^(localhost|\d+\.\d+\.\d+\.\d+)(:\d+)?(\/.*)?$/.test(t)) return 'http://' + t
  if (!/\s/.test(t) && /^[\w-]+(\.[\w-]+)+(:\d+)?(\/.*)?$/.test(t)) return 'https://' + t
  return 'https://www.google.com/search?q=' + encodeURIComponent(t)
}

// ---------- keyboard ----------
function openKeyboard(target) {
  if (kb.isOpen) return
  kbTarget = target
  if (target === 'url') {
    // Empty: what is typed goes at the end, and the page's address in front of a search made one address of both.
    kb.open({ title: 'Search or type an address', placeholder: 'Search Google or type a URL' })
  } else {
    const pwd = edit.type === 'password'
    // The rect is in the page's CSS px: times the zoom, it is in the window's, the view being at (0,0).
    const r = edit.rect, anchor = r && { left: r.left * zoom, top: r.top * zoom, bottom: r.bottom * zoom }
    kb.open({ value: pwd ? '' : (edit.value || ''), type: pwd ? 'password' : 'text', anchor,
      title: pwd ? 'Password' : 'Text', placeholder: edit.placeholder || 'Type your text…' })
  }
  document.body.classList.add('kb-open')
}
kb.addEventListener('ps5-close', () => document.body.classList.remove('kb-open'))
kb.addEventListener('ps5-submit', async e => {
  const value = e.detail.value
  if (kbTarget === 'url') { const u = toUrl(value); if (u) wv.loadURL(u); return }
  // Replaces the field's content as real typing does (React and Vue sites see a real "input").
  const submit = await wv.executeJavaScript(`(() => {
    const el = document.activeElement; if (!el) return false
    el.isContentEditable ? document.execCommand('selectAll') : el.select && el.select()
    const t = (el.getAttribute('type') || '').toLowerCase()
    const f = el.form
    const texts = f ? [...f.elements].filter(x => x.tagName === 'TEXTAREA' || (x.tagName === 'INPUT' && /^(text|search|email|url|tel|password|number|)$/.test((x.getAttribute('type') || '').toLowerCase()))) : []
    // Discord writes messages in an editable element: finishing one sends it.
    if (${DISCORD}) return el.isContentEditable
    return t === 'search' || el.getAttribute('role') === 'combobox' || (el.tagName !== 'TEXTAREA' && texts.length === 1)
  })()`).catch(() => false)
  if (value) wv.insertText(value); else key('Backspace')
  // A search field (Google…): Done starts the search, as on PS5.
  if (submit && value) setTimeout(() => key('Enter', '\r'), 60)
})

// ---------- from the page ----------
wv.addEventListener('ipc-message', e => {
  const [d] = e.args
  if (e.channel === 'edit-focus') {
    edit = d
    // Only after the player's click: a field focused by the page itself opens nothing.
    // Delayed: when the view takes the focus back, the OLD field gets a focusin just before the new one.
    clearTimeout(openKeyboard.t)
    // Discord moves the focus to the message box on every channel opened: there,
    // only a click on the box itself asks for the keyboard.
    openKeyboard.t = setTimeout(() => { if (edit && (edit.clicked || !DISCORD) && performance.now() - lastClickAt < 1200) openKeyboard('page') }, 160)
  } else if (e.channel === 'edit-read') { edit = d; openKeyboard('page') }
  else if (e.channel === 'edit-value' && edit) edit.value = d
  else if (e.channel === 'edit-blur') edit = null
  else if (e.channel === 'list') toast('D-pad: choose, ✕: confirm', 4000)
  else if (e.channel === 'hover') { hover = d; cursorEl.classList.toggle('link', d) }
})
wv.addEventListener('did-start-loading', () => { progress.className = 'on' })
wv.addEventListener('did-stop-loading', () => { progress.className = 'done' })
wv.addEventListener('dom-ready', () => {
  wv.insertCSS('*, *::before, *::after { cursor: none !important }')
  wv.setZoomFactor(zoom)
})
// Discord's page is there long before it draws anything: a first opening on a
// slow line was a black screen for a minute.
if (DISCORD) {
  let failed = false
  wv.addEventListener('did-fail-load', e => { if (e.errorCode !== -3 && e.isMainFrame) failed = true })
  wv.addEventListener('did-navigate', () => { failed = false })
  const opening = () => { toastEl.classList.add('big'); toast('Opening Discord…', 1e9) }
  opening()
  wv.addEventListener('dom-ready', () => {
    if (failed) return          // Chromium's own error page
    opening()
    wv.executeJavaScript(`new Promise((drawn) => {
      const look = () => document.body?.innerText.trim() ? drawn() : setTimeout(look, 200)
      look()
    })`).then(() => { toastEl.hidden = true; toastEl.classList.remove('big') }).catch(() => { /* another page comes */ })
  })
}
wv.addEventListener('console-message', e => console.log('[page]', e.message))
let lost = false              // nothing could be loaded, and the player has been told
wv.addEventListener('did-navigate', () => { if (lost) { lost = false; toastEl.hidden = true } })
wv.addEventListener('did-fail-load', e => {
  if (e.errorCode === -3) return
  if (!e.isMainFrame) return
  // It stays until a page comes: there is nothing else on the screen.
  if (!DISCORD) { lost = true; toast('Page not found: □ to try again, △ for another address', 1e9) }
  // No button reloads it there, and a box just woken has no network yet.
  else { toast('Discord cannot be reached, trying again…', 4000); setTimeout(() => wv.loadURL(START).catch(() => {}), 5000) }
})

// ---------- alert() and confirm() ----------
// The page stands still until `done` is called with true (OK) or false. A frame of
// another site can ask at the same time: each is answered in turn.
const asks = []
window.gcbAsk = (text, choice) => new Promise((done) => { if (asks.push({ text, choice, done }) === 1) showAsk() })
function showAsk() {
  askEl.querySelector('p').textContent = asks[0].text
  askEl.classList.toggle('choice', asks[0].choice)
  askEl.showPopover()
}
function reply(ok) { askEl.hidePopover(); asks.shift().done(ok); if (asks.length) showAsk() }

// ---------- pad ----------
const prev = []
const repeatAt = {}
// Back on the screen (Discord): a button still down was pressed for the game or the interface.
let reappeared = false
document.addEventListener('visibilitychange', () => { reappeared = true })
// Every pad in the room as one. Not the one used last: on Windows Chromium stamps
// them all at each poll, and only one player's pad was obeyed.
function pad() {
  const all = [...navigator.getGamepads()].filter(Boolean)
  const known = all.filter((p) => p.mapping === 'standard')
  const pads = known.length ? known : all
  if (pads.length < 2) return pads[0] || null
  const furthest = (i) => pads.map((p) => p.axes[i] || 0).reduce((a, b) => Math.abs(b) > Math.abs(a) ? b : a)
  return {
    buttons: Array.from({ length: 17 }, (_, i) => ({ pressed: pads.some((p) => p.buttons[i]?.pressed) })),
    axes: [0, 1, 2, 3].map(furthest),
  }
}
const dz = v => Math.abs(v) < DEAD ? 0 : (v - Math.sign(v) * DEAD) / (1 - DEAD)

function onPress(b) {
  lastActive = performance.now()
  if (asks.length) { if (b === B.X || b === B.O) reply(b === B.X); return }
  if (kb.isOpen) {
    if (b === B.X) kb.press()
    else if (b === B.O) kb.press('cancel')
    else if (b === B.SQ) kb.press('erase')
    else if (b === B.TR) kb.press('space')
    else if (b === B.R2 || b === B.OPT) kb.press('submit')
    else if (b === B.L2) kb.press('shift')
    else if (b === B.L1) kb.press('previous')
    else if (b === B.R1) kb.press('next')
    else if (b === B.R3) kb.press('cycle')
    else if (b === B.UP) kb.move('up')
    else if (b === B.DOWN) kb.move('down')
    else if (b === B.LEFT) kb.move('left')
    else if (b === B.RIGHT) kb.move('right')
    return
  }
  if (DISCORD && onDiscordPress(b)) return
  switch (b) {
    case B.X: press(); break
    case B.O: if (document.fullscreenElement) wv.executeJavaScript('document.exitFullscreen()', true); else if (wv.canGoBack()) wv.goBack(); else if (PORTAL) window.close(); else toast('Nothing to go back to'); break
    case B.TR: openKeyboard('url'); break
    case B.SQ: wv.reload(); break
    case B.L1: if (wv.canGoBack()) wv.goBack(); break
    case B.R1: if (wv.canGoForward()) wv.goForward(); break
    case B.L2: setZoom(zoom - 0.1); break
    case B.R2: setZoom(zoom + 0.1); break
    // Opens the keyboard again on the selected field (focused by the page, keyboard closed with ○…).
    case B.R3: if (edit) wv.send('edit-read'); else openKeyboard('url'); break
    case B.OPT: help.classList.toggle('off'); break
    case B.SHARE: wv.loadURL('https://www.google.com/'); break
    case B.UP: key('Up'); break
    case B.DOWN: key('Down'); break
    case B.LEFT: key('Left'); break
    case B.RIGHT: key('Right'); break
  }
}
/** What a button means in Discord instead of in the browser. True when it was one of these. */
function onDiscordPress(b) {
  switch (b) {
    case B.O: if (document.fullscreenElement) return false; key('Escape'); return true
    case B.TR: key('Enter', '\r'); return true
    case B.R3: if (edit) return false; toast('Click a text field first'); return true
    // A person's volume in a call is only in Discord's right-click menu.
    case B.SQ: lastClickAt = 0; for (const type of ['mouseDown', 'mouseUp']) mouse(type, { button: 'right' }); return true
    // Leaving the page would end the call.
    case B.SHARE: return true
    default: return false
  }
}
function onRelease(b) {
  if (b === B.X && cur.down) { cur.down = false; mouse('mouseUp') }
}
function setZoom(z) { zoom = Math.min(3, Math.max(0.5, Math.round(z * 20) / 20)); wv.setZoomFactor(zoom); toast(`Zoom ${Math.round(zoom * 100)} %`) }

const REPEATS = new Set([B.UP, B.DOWN, B.LEFT, B.RIGHT, B.SQ, B.L1, B.R1])
let stickDir = null, stickAt = 0
let t0 = performance.now()
function frame(now) {
  const dt = Math.min(0.05, (now - t0) / 1000); t0 = now
  const p = pad()
  if (p) {
    p.buttons.forEach((btn, i) => {
      const on = btn.pressed
      if (on && !prev[i] && reappeared) repeatAt[i] = Infinity
      else if (on && !prev[i]) { onPress(i); repeatAt[i] = now + REPEAT_DELAY }
      else if (on && REPEATS.has(i) && (kb.isOpen || (i !== B.SQ && i !== B.L1 && i !== B.R1)) && now >= repeatAt[i]) { onPress(i); repeatAt[i] = now + REPEAT_RATE }
      else if (!on && prev[i]) onRelease(i)
      prev[i] = on
    })
    reappeared = false
    // OPTIONS + SHARE held for 1 s: leave (as for a game in GameCore).
    if (p.buttons[B.OPT]?.pressed && p.buttons[B.SHARE]?.pressed) { if (!chordAt) chordAt = now; else if (now - chordAt > 1000) { chordAt = Infinity; leave() } }
    else chordAt = 0
    const lx = dz(p.axes[0] || 0), ly = dz(p.axes[1] || 0)
    const rx = dz(p.axes[2] || 0), ry = dz(p.axes[3] || 0)
    if (kb.isOpen) {
      // The left stick moves in the keyboard too, and repeats.
      const dir = Math.hypot(lx, ly) < 0.5 ? null : Math.abs(lx) > Math.abs(ly) ? (lx > 0 ? 'right' : 'left') : (ly > 0 ? 'down' : 'up')
      if (dir && (dir !== stickDir || now >= stickAt)) { kb.move(dir); stickAt = now + (dir !== stickDir ? REPEAT_DELAY : REPEAT_RATE * 1.6) }
      stickDir = dir
    } else {
      const mag = Math.hypot(lx, ly)
      if (mag > 0) {
        // Exponential curve: precise near the centre, fast at the end (L3 held = faster).
        // Slower over a link or a button, as the PS5 cursor: easier to aim.
        const speed = CURSOR_MAX * Math.pow(Math.min(mag, 1), 2.2) * (p.buttons[B.L3]?.pressed ? 1.8 : hover ? 0.5 : 1)
        cur.x = Math.min(innerWidth - 1, Math.max(0, cur.x + lx / mag * speed * dt))
        cur.y = Math.min(innerHeight - 1, Math.max(0, cur.y + ly / mag * speed * dt))
        mouse('mouseMove', cur.down ? { modifiers: ['leftButtonDown'] } : {})
        drawCursor(); lastActive = now
      }
      // Scrolling: right stick, or the cursor pushed against the top or bottom of the screen.
      let sx = rx, sy = ry
      if (!sy && mag > 0.6 && ((cur.y <= 1 && ly < 0) || (cur.y >= innerHeight - 2 && ly > 0))) sy = ly
      if (sx || sy) {
        const k = SCROLL_MAX * dt
        wv.sendInputEvent({ type: 'mouseWheel', x: Math.round(cur.x), y: Math.round(cur.y),
          deltaX: -Math.sign(sx) * Math.pow(Math.abs(sx), 1.6) * k, deltaY: -Math.sign(sy) * Math.pow(Math.abs(sy), 1.6) * k, canScroll: true })
        lastActive = now
      }
    }
  }
  // Hidden after 8 s without a move, back at the first one.
  cursorEl.classList.toggle('hidden', kb.isOpen || now - lastActive > 8000)
  requestAnimationFrame(frame)
}
// A full-screen video covers everything: the cursor, the help and the message go back to the top of the top layer.
function raise() { for (const el of [help, toastEl, cursorEl]) { if (el.matches(':popover-open')) el.hidePopover(); el.showPopover() } }
document.addEventListener('fullscreenchange', raise)
raise()
// Portal: ○ on the first page closes the browser and goes back to GameCore.
if (PORTAL) toast('Signing in to the Wi-Fi: ○ to leave', 7000)
drawCursor()
requestAnimationFrame(frame)
setTimeout(() => help.classList.add('off'), 9000)
addEventListener('resize', () => { cur.x = Math.min(cur.x, innerWidth - 1); cur.y = Math.min(cur.y, innerHeight - 1); drawCursor() })

// Called by main.js for a Wi-Fi portal, just before it closes.
window.gcbConnected = () => { lastActive = -Infinity; clearTimeout(toast.t); toastEl.textContent = 'Connected to the Internet ✓'; toastEl.hidden = false; toastEl.classList.add('big') }

// In Discord the window stays (discord.js): a page that closes itself cannot be kept.
function leave() { if (DISCORD) window.gcbLeave?.(); else window.close() }

// For the tests: window.__gcb drives it without a pad.
window.__gcb = { cur, onPress, onRelease, kb, wv, get edit() { return edit } }
