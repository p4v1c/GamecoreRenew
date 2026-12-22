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

/**
 * @param mayListen (url) => whether that page may use the microphone
 * @param mayShare (url) => whether that page may capture the screen, now
 */
function allows(permission, url, mediaTypes, mayListen, mayShare) {
  if (ANY_PAGE.has(permission)) return true
  // Nothing named is a screen capture. The older way to ask for one
  // (chromeMediaSource) looks the same, and nothing is asked after this.
  if (permission === 'media' && !mediaTypes.length) return mayShare(url)
  if (permission === 'media') return mediaTypes.every((t) => t === 'audio') && mayListen(url)
  return permission === 'speaker-selection' && mayListen(url)
}

function guard(session, mayListen = () => false, mayShare = () => false) {
  session.setPermissionRequestHandler((_page, permission, answer, details = {}) =>
    answer(allows(permission, details.requestingUrl, details.mediaTypes || [], mayListen,
      (url) => !!details.isMainFrame && mayShare(url))))
  session.setPermissionCheckHandler((_page, permission, origin, details = {}) =>
    allows(permission, origin, [details.mediaType], mayListen))
}

module.exports = { guard }
