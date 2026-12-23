"""Soft standby — low power without losing SSH or the backend.

Not suspend-to-RAM: the box stays up, we just cut what actually draws
power. Two stages, driven by controller inactivity (evdev events fed by
gamepad_monitor):

  active ──idle──▶ screensaver (UI slideshow, ws "standby:screensaver")
         ──idle──▶ sleep       (DPMS screen off + powersave governor,
                                ws "standby:sleep")

Any controller button exits both stages (DPMS on, governor restored,
ws "standby:exit"). A running game blocks the whole machine.

None of which is enough on its own, because GameCore is not the only thing on
the box with an idle timer, and the others cannot see a gamepad at all —
libinput does not handle joystick devices, and the X server does not count
`ID_INPUT_JOYSTICK` as input. Two more mechanisms, covering different halves:

  · `_signal_user_activity()` reports controller input to the desktop
    session's screensaver service. Plasma on Wayland only — GameCore's own
    session has nothing that owns `org.freedesktop.ScreenSaver`, so there it
    cannot land and is not what holds the screen up.
  · `desktop_power.claim()` takes the idle timers themselves — PowerDevil's
    screen-off and the X server's screen saver and DPMS delays — so that the
    number the owner set from the sofa is the only one that decides. That is
    the one that fixed a film going dark mid-play in GameCore's own session.
    Re-asserted from `_tick`: see `_ensure_timers_owned()`.

Governor switching uses `sudo -n cpupower` — best effort: without a
sudoers rule it silently does nothing (the big saving is the screen).
Config lives in config/standby.json (kept across OTA updates).
"""
import asyncio
import json
import logging
import os
import time

from .. import config
from . import desktop_power
from .paths import config_dir
from .session import display_env
from .session import kscreen_available, wayland_env

log = logging.getLogger(__name__)

CONFIG_FILE = config_dir() / "standby.json"

# Off for an application: 20 minutes without the pad would black out the screen of
# somebody who works in another window.
DEFAULTS = {"enabled": config.CONSOLE_MODE, "screensaver_mins": 10, "sleep_mins": 20,
            # After a wake from sleep: how long the screen stays black once the
            # link is up, while the TV finds the signal (services/display_ready.py).
            "wake_settle_secs": 2.5}
WAKE_SETTLE_MAX_SECS = 8.0

_POLL_SECS = 15

# How often, at most, the compositor is told somebody is at the controller.
#
# The call below is cheap but not free, and `on_input()` fires per RETAINED
# event — a stick swung hard produces a burst of them, where a button press
# produces one. Two seconds is three orders of magnitude below the timeout it
# has to keep resetting (PowerDevil ships 900 s on this box), so throttling
# costs nothing and a game's worth of stick movement no longer means a D-Bus
# call per frame.
_ACTIVITY_SIGNAL_GAP = 2.0
_last_activity_signal = 0.0

# How long a silence has to be before the NEXT press might be arriving at a
# screen somebody else has switched off — and therefore has to pay for a real
# screen-on, not just an activity signal.
#
# Needed because the two do different things, which was only settled by
# measuring: SimulateUserActivity resets the session's idle timer but does NOT
# lift a screen already blanked. So a press has to be able to turn the screen
# back on. Doing that on EVERY press would spawn kscreen-doctor throughout a
# game for nothing — while somebody is playing, input never stops long enough
# for the screen to have gone out. A minute is far longer than any gap between
# two presses in play, and far shorter than any idle timeout worth the name.
_WAKE_AFTER_SILENCE = 60.0
# Only on_input() writes this. _last_input is not usable for the job: _tick()
# pushes it forward every fifteen seconds while a game runs, so after a long
# cutscene it would report a silence of zero and no press would ever wake.
_last_press = 0.0

# Said once, not per call: see _signal_user_activity().
_activity_signal_reported = False

# The claim on the box's idle timers cannot be made at startup and left there.
# The backend is a SYSTEM service: it starts at boot, before any session
# exists, so the one attempt in main._settle_the_screen() runs against no
# session at all and finds nothing to claim. Measured on the box — boot at
# 07:39:06, the session's compositor at 07:39:20 — and it is not a race that
# waiting would fix: the box switches between its own session and the desktop,
# and each switch is a new X server with its timers back at the default. So it
# is re-asserted from the watcher, which is the one thing here that runs for as
# long as the box does.
_CLAIM_RETRY_SECS = 60.0
_last_claim_attempt = 0.0

# Set by POST /api/standby/dark once the UI has faded to black. DPMS waits for
# it so the screen goes off on a black frame, not mid-picture; capped for a box
# whose UI never answers (crashed kiosk, a frontend older than the endpoint).
# Made per sleep, so an earlier fade's answer is never already set.
_ui_dark: asyncio.Event | None = None
_UI_DARK_WAIT_SECS = 3.0

# state: "active" | "screensaver" | "sleep"
_state = "active"
_last_input = time.monotonic()


def load_config() -> dict:
    try:
        cfg = json.loads(CONFIG_FILE.read_text())
        return {**DEFAULTS, **cfg}
    except (OSError, json.JSONDecodeError):
        return dict(DEFAULTS)


def save_config(cfg: dict) -> dict:
    merged = {**load_config(), **{k: v for k, v in cfg.items() if k in DEFAULTS}}
    merged["screensaver_mins"] = max(1, int(merged["screensaver_mins"]))
    # 0 means NEVER turn the screen off, and it has to survive this function.
    #
    # The settings screen offers it — SLEEP_MINS ends in 0, labelled "Never" —
    # and the clamp below used to swallow it whole: max(screensaver_mins, 0) is
    # screensaver_mins, so choosing "never" set screen-off to the SAME minute as
    # the screensaver. The most cautious option on the page produced the most
    # aggressive setting there is, and it took the slideshow down with it —
    # _tick tests sleep_mins first, so the screensaver stage became unreachable.
    # Picking "Never" on a box at 4 minutes blacked the television at 4 minutes.
    merged["sleep_mins"] = max(0, int(merged["sleep_mins"]))
    merged["wake_settle_secs"] = min(WAKE_SETTLE_MAX_SECS,
                                     max(0.0, float(merged["wake_settle_secs"])))
    if merged["sleep_mins"]:
        # Otherwise screen-off always comes after (or with) the screensaver
        merged["sleep_mins"] = max(merged["screensaver_mins"], merged["sleep_mins"])
    # tmp + os.replace, like auth._write_private: write_text truncates first,
    # so an interrupted write left a half-written standby.json and load_config
    # fell back to the defaults, quietly undoing the player's timings.
    CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_FILE.with_name(CONFIG_FILE.name + ".tmp")
    tmp.write_text(json.dumps(merged, indent=2))
    os.replace(tmp, CONFIG_FILE)
    return merged


def get_state() -> str:
    return _state


# Output that means "I ran, I reported success, and I did nothing."
#
# This is the single most expensive thing that was wrong here, because it is
# the one that cannot be seen. `xset dpms force on` on an XWayland server
# prints "server does not have extension for dpms option", then "unknown option
# force", then a usage dump — and EXITS 0. The old test was `returncode == 0`,
# so _run_cmd returned True, _screen logged nothing, and the backend believed
# it had turned the television back on every single time. A wake that silently
# does nothing and reports success is worse than one that crashes.
#
# Checked as output rather than special-cased per tool: any command that says
# this has failed, whatever it is.
_INERT_OUTPUT = ("does not have extension", "unknown option")


def _reported_nothing_done(text: str) -> bool:
    """Did a command that exited 0 actually refuse the job?

    A function so a test can ask it the exact bytes the box produces —
    `_run_cmd` itself is neutralised suite-wide (tests/conftest.py) precisely
    so nothing runs a real command, which would otherwise leave this
    untestable.
    """
    return any(marker in text for marker in _INERT_OUTPUT)


async def _run_cmd(*argv: str, env: dict | None = None, quiet: bool = False) -> bool:
    """Run a command, and be honest about whether it did anything.

    THE choke point through which standby leaves the process — the test suite
    neutralises this one function to keep itself off a real machine
    (tests/conftest.py). Keep it that way: a second way out is a second thing
    to remember.

    `quiet=True` drops the failure line to DEBUG, for the callers that run on a
    timer and whose failure is a legitimate state rather than news. Measured on
    the box before it existed: the session-activity signal cannot be delivered
    in GameCore's own session — nothing there owns `org.freedesktop.ScreenSaver`
    — and its failure was logged at INFO from `_tick`, so the journal took one
    identical line every fifteen seconds for the whole of every game. Seventy
    minutes of Ryujinx is two hundred and eighty of them.
    """
    try:
        if env is None:
            # Same DISPLAY/XAUTHORITY resolution as game launches — under
            # systemd there is no X env at all, and xset needs the xauth
            # cookie, not just a DISPLAY guess. Awaited: the probe behind it
            # can block for seconds the first time, and this runs on every
            # standby transition.
            env = await display_env()
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=env,
        )
        out, _ = await proc.communicate()
        text = out.decode(errors="replace")
        if proc.returncode != 0:
            (log.debug if quiet else log.info)(
                "standby: %s exited %s — %s",
                argv[0], proc.returncode, " ".join(text.split())[:200])
            return False
        if _reported_nothing_done(text):
            log.warning("standby: %s reported success but did nothing — %s",
                        " ".join(argv), " ".join(text.split())[:200])
            return False
        return True
    except Exception as e:
        log.info("standby: could not run %s — %s", argv[0], e)
        return False


async def _screen(on: bool) -> None:
    """Turn the television on or off, with whatever this box actually answers to.

    `xset dpms` was the only backend, and on the reference box it is inert:
    the session is Plasma on Wayland and XWayland carries no DPMS extension at
    all. routers/settings/display.py had already learned exactly this for
    resolution — "XWayland cannot set modes" — and picks kscreen-doctor at
    runtime; standby went on calling xset for years afterwards, which is why
    the screen never came back and why nothing said so.

    Measured on the box, with the television already blanked by the session's
    own power manager:

        kscreen-doctor --dpms show   →  off
        kscreen-doctor --dpms on     →  on      ← this is what wakes it
        SimulateUserActivity         →  off     ← this does NOT

    So the two mechanisms are not alternatives and neither is redundant:
    _signal_user_activity() keeps the idle timer from ever firing, and this
    recovers the screen once it has.
    """
    want = "on" if on else "off"
    if kscreen_available():
        if await _run_cmd("kscreen-doctor", "--dpms", want, env=wayland_env()):
            return
        log.warning("standby: kscreen-doctor --dpms %s failed — falling back to xset",
                    want)
    if not await _run_cmd("xset", "dpms", "force", want):
        log.warning("standby: could not turn the screen %s", want)


async def _signal_user_activity() -> None:
    """Tell the desktop session that somebody is at the controller.

    This is the fix for "pressing a button does not wake the box", and the
    reason it cannot be done with DPMS is that DPMS is not what put the screen
    out. The box runs Plasma on Wayland; the screen is turned off by the
    session's own power manager, on a timer GameCore never sees, and that timer
    is reset by input the COMPOSITOR sees. It never sees a gamepad: the kernel
    tags a DualShock 4's buttons `ID_INPUT_JOYSTICK`, and libinput does not
    handle joysticks at all.

    That is the whole of the reported fault, and it is why it looked like it
    was "only the controller". The same physical pad exposes its touchpad as a
    separate `ID_INPUT_TOUCHPAD` node, which libinput DOES handle — so sliding
    a thumb across the pad woke the television and pressing any button on it
    did not. Nothing in GameCore could produce that asymmetry, because
    GameCore's own screen control (`xset dpms`) is inert here: XWayland carries
    no DPMS extension, and `xset` reports success anyway.

    So we say it out loud, on the session bus, in the one vocabulary the power
    manager is listening to. `SimulateUserActivity` both resets the idle timer
    and lifts a screen already blanked, which is exactly the pair of things a
    button press is supposed to do.
    """
    global _activity_signal_reported
    if not await _run_cmd(
            "gdbus", "call", "--session",
            "--dest", "org.freedesktop.ScreenSaver",
            "--object-path", "/org/freedesktop/ScreenSaver",
            "--method", "org.freedesktop.ScreenSaver.SimulateUserActivity",
            quiet=True):
        # Best effort: a box with no session bus (headless, a test, X11 without
        # a screensaver service) is a legitimate state, and this runs off every
        # button press. GameCore's OWN session is one of them — it is an X11
        # session with kwin_x11 and no PowerDevil, and nothing there owns
        # `org.freedesktop.ScreenSaver` at all, so this can never land. What
        # keeps the screen up there is desktop_power's X arm, not this.
        #
        # Said once rather than never: silence made it impossible to tell a
        # signal that was landing from one that was refused every time, and
        # said per call it was one journal line every fifteen seconds.
        if not _activity_signal_reported:
            _activity_signal_reported = True
            log.info("standby: no session screensaver service answers here — "
                     "the X server's own idle timers are what hold the screen "
                     "up (see desktop_power)")
    if not config.CONSOLE_MODE:
        # X's own timers are not taken then (desktop_power), and cannot see a pad.
        await _run_cmd("xset", "s", "reset", quiet=True)


async def _governor(gov: str) -> None:
    if not config.CONSOLE_MODE:
        return      # the governor is the PC owner's
    # Best effort — needs a sudoers rule for cpupower; the screen is the
    # real power sink, so failure here is fine
    if not await _run_cmd("sudo", "-n", "cpupower", "frequency-set", "-g", gov):
        log.debug("standby: cpupower %s not permitted (no sudoers rule)", gov)


async def _enter(stage: str) -> None:
    global _state, _ui_dark
    from .. import ws
    if _state == stage:
        return
    log.info("standby: %s → %s", _state, stage)
    _state = stage
    if stage == "screensaver":
        await ws.broadcast("standby:screensaver", {})
    elif stage == "sleep":
        _ui_dark = dark = asyncio.Event()
        await ws.broadcast("standby:sleep", {})
        if ws.has_clients():
            try:
                await asyncio.wait_for(dark.wait(), _UI_DARK_WAIT_SECS)
            except asyncio.TimeoutError:
                log.info("standby: no UI faded to black, screen off anyway")
        if _state != "sleep":
            return      # a press woke the box during the fade
        await _screen(False)
        await _governor("powersave")


def ui_dark() -> None:
    """The UI has finished fading to black: the screen may go off now."""
    if _ui_dark is not None:
        _ui_dark.set()


async def exit_standby() -> None:
    """Wake the box. Deliberately unconditional — see resume_after_restart().

    It used to return immediately when _state was already "active", which is
    exactly the case where waking matters: the screen can be off while this
    process believes it is on, and POST /api/standby/exit then did nothing at
    all. Asking to wake up is never a no-op.
    """
    global _state, _last_input
    from .. import ws
    _last_input = time.monotonic()
    was = _state
    _state = "active"
    if was != "active":
        log.info("standby: wake from %s", was)
    await _screen(True)
    await _governor("performance")
    await ws.broadcast("standby:exit", {})


async def resume_after_restart() -> None:
    """Undo, at startup, any standby the previous process left on the screen.

    _state is in memory; its effect is not. `xset dpms force off` is a property
    of the X server, and X belongs to SDDM — it does not restart with the
    backend. So after a crash, a `systemctl restart`, or the end of an OTA
    (update/linux.sh restarts the service), the box came back holding
    _state == "active" with the screen still off. on_input() tests
    `_state != "active"` before waking, so a button press did nothing; gamepad
    events arrive over evdev rather than X, so DPMS never re-armed by itself
    either. The TV stayed black until someone SSH'd in or plugged a keyboard.

    Called from the lifespan before the watcher starts, so it also repairs a box
    that is already in that state — restarting the backend is what a stuck user
    will try, and now it works.
    """
    global _state, _last_input
    _state = "active"
    _last_input = time.monotonic()
    await _screen(True)
    await _governor("performance")


def _spawn(coro) -> None:
    """Fire-and-forget from the evdev read loop, without an unretrieved warning."""
    task = asyncio.create_task(coro)
    task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)


def on_input() -> None:
    """Any controller button — called from gamepad_monitor's evdev loop."""
    global _last_input, _last_activity_signal, _last_press
    now = time.monotonic()
    _last_input = now
    silence, _last_press = now - _last_press, now

    # Unconditional, and NOT folded into the `_state != "active"` branch below.
    # That branch asks whether GAMECORE thinks it is asleep, and the screen
    # being out is not GameCore's opinion to hold: on this box the session's
    # power manager blanks the television on its own timer, while _state sits
    # at "active" throughout. Waking only when GameCore believed itself asleep
    # is precisely the bug exit_standby() already had to be cured of — the same
    # mistake one layer up. Throttled instead, which costs a press nothing.
    if now - _last_activity_signal >= _ACTIVITY_SIGNAL_GAP:
        _last_activity_signal = now
        _spawn(_signal_user_activity())

    if _state != "active":
        _spawn(exit_standby())          # already turns the screen back on
    elif silence >= _WAKE_AFTER_SILENCE:
        # GameCore thinks it is awake, and the television may still be dark:
        # the session's power manager blanks it on a timer of its own, without
        # telling anyone. This is the press that comes back to a dark room, and
        # the activity signal above cannot fix it — measured, see _screen().
        _spawn(_screen(True))


async def _ensure_timers_owned(enabled: bool) -> None:
    """Re-assert GameCore's claim on the box's idle timers, at most once a minute.

    A function so the watcher does not have to know how the claim works, and so
    a test can watch how often it is attempted. `claim()` is idempotent and
    reads before it writes, so an already-claimed box costs one read per minute
    and changes nothing.
    """
    global _last_claim_attempt
    now = time.monotonic()
    if now - _last_claim_attempt < _CLAIM_RETRY_SECS:
        return
    _last_claim_attempt = now
    try:
        # Standby off still holds X's timers: they cannot see a pad or a game.
        await (desktop_power.claim() if enabled else desktop_power.claim_x())
    except Exception:
        # Never at the expense of the tick that follows it: the screensaver and
        # sleep stages are what the player actually notices.
        log.exception("standby: could not claim the box's idle timers")


async def _tick(cfg: dict) -> None:
    """One pass of the watcher. A function so a test can ask for one.

    Otherwise the only way to exercise any of this is to wait _POLL_SECS of real
    time for the loop to come round, which is why none of it was covered.
    """
    global _last_input, _last_activity_signal
    from . import discord
    from .process_manager import process_manager

    await _ensure_timers_owned(cfg["enabled"])
    if not cfg["enabled"]:
        # The clock stops with the switch, and this line is the fix.
        #
        # It used to `continue` and leave `_last_input` where it was, so the
        # counter went on accumulating against a threshold nobody was
        # measuring. Turn standby off, use the box all afternoon, turn it back
        # on — and it slept within one poll, straight past the screensaver,
        # because it believed nobody had touched it since lunchtime.
        _last_input = time.monotonic()
        if not config.CONSOLE_MODE and (process_manager.is_foreground or discord.is_open()):
            await _signal_user_activity()   # nothing else holds the screen during a cutscene
        return
    if process_manager.is_foreground or discord.is_open():
        # A game counts as activity — idle starts when it exits. So does
        # Discord while it is on the screen: a stream is watched hands off.
        #
        # `is_foreground`, so a SUSPENDED game does not hold the box awake. It
        # is frozen: nobody is playing it, and holding the clock for it would
        # mean a console that never sleeps again because someone backgrounded
        # a game last Tuesday. What happens to that game when the box does
        # sleep is nothing at all — SIGSTOP is already the state a sleeping
        # process should be in, and it is still suspended on the way back.
        _last_input = time.monotonic()
        # And the session has to be told, because the line above only holds OUR
        # standby off. The box also runs a desktop power manager with a timer of
        # its own, which knows nothing about games and cannot see the pad: a
        # cutscene, a pause menu, or a long turn in a strategy game is fifteen
        # minutes of perfect silence to it, and it blanks the television in the
        # middle of a session that never stopped.
        #
        # Said on every tick rather than held as a D-Bus inhibition on purpose.
        # An inhibition would have to survive in a connection we do not keep —
        # `gdbus call` closes its own the moment it returns, dropping the lock —
        # and a lock we DID manage to hold would outlive a crashed emulator or a
        # restarted backend, leaving a box that never sleeps again. That failure
        # is silent and permanent; this one is neither. If the watcher stops,
        # the box simply goes back to sleeping normally.
        #
        # It is a best effort and not the protection, which is what the report
        # of a film going dark mid-play settled: in GameCore's own session
        # nothing owns `org.freedesktop.ScreenSaver`, so this lands nowhere and
        # the journal said so fifteen times a minute for seventy minutes of
        # Ryujinx. What actually holds the screen up is having taken the timers
        # themselves — `_ensure_timers_owned()` above.
        _last_activity_signal = _last_input
        await _signal_user_activity()
        return
    idle_mins = (time.monotonic() - _last_input) / 60
    # `cfg["sleep_mins"] and` — 0 is "never turn the screen off", not "turn it
    # off at zero minutes". Without the guard the box goes straight to sleep on
    # the first tick, which is what the option is there to prevent.
    if cfg["sleep_mins"] and idle_mins >= cfg["sleep_mins"]:
        await _enter("sleep")
    elif idle_mins >= cfg["screensaver_mins"]:
        await _enter("screensaver")


async def run() -> None:
    log.info("standby: watcher started")
    while True:
        await asyncio.sleep(_POLL_SECS)
        try:
            await _tick(load_config())
        except Exception:
            log.exception("standby: tick failed")
