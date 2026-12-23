// Tourne dans chaque page web : signale au navigateur quand un champ texte prend le focus.
const { ipcRenderer, webFrame } = require('electron')
// It runs in the page's frames too, for the drags below. The rest is the page's
// only: host.js would take a frame's field for one of the page's.
const tell = (...said) => { if (window.top === window) ipcRenderer.sendToHost(...said) }

const EDIT_TYPES = /^(text|search|email|url|tel|password|number|)$/
function editable(el) {
  if (!el) return false
  if (el.isContentEditable) return true
  if (el.tagName === 'TEXTAREA') return !el.readOnly && !el.disabled
  if (el.tagName === 'INPUT') return EDIT_TYPES.test((el.getAttribute('type') || '').toLowerCase()) && !el.readOnly && !el.disabled
  return false
}
// Discord's editor keeps an invisible U+FEFF in an empty box.
const text = el => 'value' in el ? el.value : el.textContent.replace(/\uFEFF/g, '')
// What the player last clicked: a page also moves the focus by itself.
// The name of a field stands for the field, as it does for the page.
let clicked = null
addEventListener('mousedown', e => { clicked = e.target.closest?.('label')?.control || e.target }, true)
// Answered in a window of their own, that the cursor does not reach (host.js).
const LISTS = 'select:not([multiple], [size]), input:is([type=date], [type=time], [type=month], [type=week], [type^=datetime])'
addEventListener('mousedown', e => { if (e.target.matches?.(LISTS)) tell('list') }, true)
function report(kind, el) {
  tell(kind, {
    clicked: el.contains(clicked),
    type: (el.getAttribute && el.getAttribute('type')) || el.tagName.toLowerCase(),
    value: text(el),
    placeholder: el.getAttribute('placeholder') || el.getAttribute('aria-label') || '',
    rect: (({ left, top, bottom }) => ({ left, top, bottom }))(el.getBoundingClientRect()),
  })
}
addEventListener('focusin', e => { if (editable(e.target)) report('edit-focus', e.target) }, true)
addEventListener('click', e => { const a = document.activeElement; if (editable(a)) report('edit-focus', a) }, true)
addEventListener('focusout', e => { if (editable(e.target)) setTimeout(() => { if (!editable(document.activeElement)) tell('edit-blur') }, 50) }, true)
addEventListener('input', e => { if (editable(e.target)) tell('edit-value', text(e.target)) }, true)
// Asked before the keyboard reopens: a page changes its own field with no event (a chat, once a message is sent).
ipcRenderer.on('edit-read', () => { const a = document.activeElement; if (editable(a)) report('edit-read', a); else tell('edit-blur') })

// Survol : nos mouseMove synthétiques arrivent comme de vrais mousemove ; on prévient l'hôte quand ça change.
const CLICKABLE = 'a[href],button,input,textarea,select,label,summary,[role=button],[role=link],[role=tab],[role=menuitem],[role=option],[onclick],[tabindex]:not([tabindex="-1"])'
let over = false
addEventListener('mousemove', e => {
  const now = !!(e.target.closest && e.target.closest(CLICKABLE))
  if (now !== over) { over = now; tell('hover', now) }
}, true)

// A drag belongs to the desktop as well, and only a real mouse can end it: after
// one, no click reached the page any more. The page must not think it began.
const noDrag = e => { e.preventDefault(); e.stopImmediatePropagation() }
// No preload runs in a frame without an address, as adverts are: the page it
// belongs to looks after it. Another site's frame throws here, and has its own.
const entered = e => { try { refuseDrags(e.composedPath()[0].contentWindow) } catch { /* not such a frame */ } }
function refuseDrags(w) {
  w.addEventListener('dragstart', noDrag, true)
  w.addEventListener('mouseover', entered, true)
}
refuseDrags(window)

// Discord asks for the sound of the screen it shares, and Chromium has none to
// give: it is an input of its own (share-sound.js), added here in the page's
// world. Must match SOURCE there. Without it, the screen goes without sound.
if (window.top === window && /(^|\.)discord\.com$/.test(location.hostname)) {
  webFrame.executeJavaScript(`(${withSound})(navigator.mediaDevices, 'GameCore share')`)
}

function withSound(media, SOUND) {
  if (!media || !media.getDisplayMedia) return
  const capture = media.getDisplayMedia.bind(media)
  const list = media.enumerateDevices.bind(media)
  const find = async () => (await list()).find(d => d.kind === 'audioinput' && d.label === SOUND)
  const ask = media.getUserMedia.bind(media)
  // Not offered as a microphone. With no other one, "Default" is that input too,
  // and the voice would send the game a second time.
  const isInput = d => d.kind === 'audioinput'
  media.enumerateDevices = async () => {
    const rest = (await list()).filter(d => d.label !== SOUND)
    return rest.some(d => isInput(d) && d.deviceId !== 'default') ? rest : rest.filter(d => !isInput(d))
  }
  media.getUserMedia = async (wanted) => {
    if (wanted?.audio && !(await media.enumerateDevices()).some(isInput)) throw new DOMException('Requested device not found', 'NotFoundError')
    return ask(wanted)
  }
  media.getDisplayMedia = async (wanted = {}) => {
    const stream = await capture(wanted)
    if (!wanted.audio || stream.getAudioTracks().length) return stream
    try {
      // Chromium hears of a new input a moment after it is there.
      let input = await find()
      for (let i = 0; !input && i < 10; i++) { await new Promise(done => setTimeout(done, 100)); input = await find() }
      if (!input) return stream
      const sound = await ask({ audio: { deviceId: { exact: input.deviceId }, channelCount: 2,
        echoCancellation: false, noiseSuppression: false, autoGainControl: false } })
      sound.getAudioTracks().forEach(track => stream.addTrack(track))
    } catch (error) { console.warn('[gamecore] shared without sound:', error) }
    return stream
  }
}
