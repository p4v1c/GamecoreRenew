// Tourne dans chaque page web : signale au navigateur quand un champ texte prend le focus.
const { ipcRenderer } = require('electron')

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
let clicked = null
addEventListener('mousedown', e => { clicked = e.target }, true)
function report(kind, el) {
  ipcRenderer.sendToHost(kind, {
    clicked: el.contains(clicked),
    type: (el.getAttribute && el.getAttribute('type')) || el.tagName.toLowerCase(),
    value: text(el),
    placeholder: el.getAttribute('placeholder') || el.getAttribute('aria-label') || '',
    rect: (({ left, top, bottom }) => ({ left, top, bottom }))(el.getBoundingClientRect()),
  })
}
// shortcut: seul le document principal est suivi (pas les iframes) ; activer nodeIntegrationInSubFrames si un site en a besoin.
addEventListener('focusin', e => { if (editable(e.target)) report('edit-focus', e.target) }, true)
addEventListener('click', e => { const a = document.activeElement; if (editable(a)) report('edit-focus', a) }, true)
addEventListener('focusout', e => { if (editable(e.target)) setTimeout(() => { if (!editable(document.activeElement)) ipcRenderer.sendToHost('edit-blur') }, 50) }, true)
addEventListener('input', e => { if (editable(e.target)) ipcRenderer.sendToHost('edit-value', text(e.target)) }, true)
// Asked before the keyboard reopens: a page changes its own field with no event (a chat, once a message is sent).
ipcRenderer.on('edit-read', () => { const a = document.activeElement; if (editable(a)) report('edit-read', a); else ipcRenderer.sendToHost('edit-blur') })

// Survol : nos mouseMove synthétiques arrivent comme de vrais mousemove ; on prévient l'hôte quand ça change.
const CLICKABLE = 'a[href],button,input,textarea,select,label,summary,[role=button],[role=link],[role=tab],[role=menuitem],[role=option],[onclick],[tabindex]:not([tabindex="-1"])'
let over = false
addEventListener('mousemove', e => {
  const now = !!(e.target.closest && e.target.closest(CLICKABLE))
  if (now !== over) { over = now; ipcRenderer.sendToHost('hover', now) }
}, true)

// A file picker is a desktop window that no pad can answer or close, and it
// would stay over the game once Discord is hidden.
if (/(^|\.)discord\.com$/.test(location.hostname)) {
  addEventListener('click', e => { if (e.target.type === 'file') e.preventDefault() }, true)
}
