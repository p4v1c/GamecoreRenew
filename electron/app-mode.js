'use strict'
/**
 * GameCore as an application (GAMECORE_CONSOLE_MODE=0, set in gamecore-ui.service
 * when the installer's console mode is off): a window somebody opened from their
 * desktop's menu, and may close from it.
 *
 * install/bin/gamecore-app is the other half: it starts what GameCore needs,
 * and stops it once this process has gone.
 */
const fs = require('fs')
const path = require('path')

const APP_MODE = process.env.GAMECORE_CONSOLE_MODE === '0'
const SHOW_FILE = 'app-show'

/** Alt+F4 or the taskbar: here that is leaving, not a fault to rebuild from. */
function leaveOnClose(win, leave) {
  win.on('close', leave)
}

/** The menu entry opened a second time touches SHOW_FILE: come to the front. */
function watchShow({ dir, getWindow, sessionOwnsScreen }) {
  try {
    return fs.watch(dir, (_event, file) => {
      const win = getWindow()
      if (file !== SHOW_FILE || !win || sessionOwnsScreen()) return
      if (win.isMinimized()) win.restore()
      win.show()
      win.focus()
    })
  } catch (err) {
    console.warn('[app] a second start will not bring the window back:', err.message)
    return null
  }
}

function register({ getWindow, sessionOwnsScreen }) {
  const runtime = process.env.XDG_RUNTIME_DIR
  if (APP_MODE && runtime) watchShow({ dir: path.join(runtime, 'gamecore'), getWindow, sessionOwnsScreen })
}

module.exports = { APP_MODE, SHOW_FILE, leaveOnClose, watchShow, register }
