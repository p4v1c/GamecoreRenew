'use strict'
/**
 * What a page may use without being asked.
 *
 * Electron grants every request when nobody answers, the microphone, the
 * camera and opening other programs included. There is no prompt to show on a
 * box driven by a pad, so what is not listed here is refused.
 */
const ANY_PAGE = new Set(['fullscreen', 'pointerLock', 'clipboard-sanitized-write',
  'mediaKeySystem', 'storage-access', 'top-level-storage-access'])

/** @param mayListen (url) => whether that page may use the microphone */
function allows(permission, url, mediaTypes, mayListen) {
  if (ANY_PAGE.has(permission)) return true
  // An empty list is a screen capture, so audio has to be named.
  if (permission === 'media') return mediaTypes.length > 0 && mediaTypes.every((t) => t === 'audio') && mayListen(url)
  return permission === 'speaker-selection' && mayListen(url)
}

function guard(session, mayListen = () => false) {
  session.setPermissionRequestHandler((_page, permission, answer, details = {}) =>
    answer(allows(permission, details.requestingUrl, details.mediaTypes || [], mayListen)))
  session.setPermissionCheckHandler((_page, permission, origin, details = {}) =>
    allows(permission, origin, [details.mediaType], mayListen))
}

module.exports = { guard }
