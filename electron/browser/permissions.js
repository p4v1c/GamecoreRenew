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

function guard(session) {
  session.setPermissionRequestHandler((_page, permission, answer) => answer(ANY_PAGE.has(permission)))
  session.setPermissionCheckHandler((_page, permission) => ANY_PAGE.has(permission))
}

module.exports = { guard }
