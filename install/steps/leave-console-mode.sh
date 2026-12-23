#!/usr/bin/env bash
# ================================================================
#  leave-console-mode.sh — take away what turns the PC into a console.
#
#  Called by setup-gamecore-session.sh when the manifest says CONSOLE_MODE=0:
#  at the install, and again at every update. On a PC that never was a console
#  there is nothing to remove and it does nothing. Never stops a service: an
#  update runs inside the backend. The services the installer enabled are
#  switched off by install/arch.sh, which knows which ones were its own.
#
#  Usage:  sudo ./leave-console-mode.sh
#  DESTDIR works on a staging tree and skips systemd/udev (tests).
# ================================================================
set -euo pipefail

DESTDIR="${DESTDIR:-}"
[[ $EUID -eq 0 || -n "$DESTDIR" ]] || { echo "Run me with sudo."; exit 1; }

ETC="$DESTDIR/etc"
STATE="$DESTDIR/var/lib/gamecore"
SDDM="$ETC/sddm.conf.d"
UNITS="$ETC/systemd/system"
LOGIND="$ETC/systemd/logind.conf.d/90-gamecore.conf"

had_logind=false
[[ -e "$LOGIND" ]] && had_logind=true
removed=0
for f in \
    "$SDDM/zz-gamecore-autologin.conf" "$SDDM/zz-gamecore-display.conf" \
    "$DESTDIR/usr/share/xsessions/gamecore.desktop" \
    "$UNITS/gamecore-rearm-console.service" \
    "$UNITS/graphical.target.wants/gamecore-rearm-console.service" \
    "$UNITS/graphical.target.wants/gamecore-ui.service" \
    "$STATE/rearm-console" \
    "$UNITS/gamecore-wake.service" "$UNITS/multi-user.target.wants/gamecore-wake.service" \
    "$DESTDIR/usr/local/bin/gamecore-wake-setup" \
    "$ETC/udev/rules.d/90-gamecore-wake.rules" "$ETC/udev/rules.d/99-gamecore-gpu.rules" \
    "$LOGIND" "$ETC/sudoers.d/gamecore-session" "$ETC/sudoers.d/gamecore-rest" \
    "$UNITS/multi-user.target.wants/gamecore-backend.service"; do
  [[ -e "$f" || -L "$f" ]] || continue
  rm -f -- "$f"
  removed=$((removed + 1))
done

# The owner's own auto-login, taken out of KDE's file when the console was set up.
if [[ -f "$STATE/kde_settings.conf.pre-gamecore" ]]; then
  mv -f "$STATE/kde_settings.conf.pre-gamecore" "$SDDM/kde_settings.conf"
  removed=$((removed + 1))
fi

if [[ -z "$DESTDIR" && $removed -gt 0 ]]; then
  systemctl daemon-reload || true
  udevadm control --reload || true
  # Reload only where logind handles it, never a restart: that ends the session.
  if $had_logind && [[ "$(systemctl show -p CanReload --value systemd-logind.service 2>/dev/null)" == yes ]]; then
    systemctl reload systemd-logind.service || true
  fi
fi
echo "  ✓ console mode is off ($removed console file(s) removed)"
