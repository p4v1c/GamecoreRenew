"""Discord over whatever is on the screen, opened by holding the guide button.

Not a `process_manager` session, on purpose: those are SIGSTOPped off the
screen, which would cut a voice call. It is the gamepad browser in its
`--discord` mode (electron/browser/discord.js), hidden and kept running. Orders
go to its stdin, answers come from its stdout, and closing its stdin ends it.
"""
import asyncio
import json
import logging
import resource
from contextlib import suppress

from .. import ws
from ..utils import atomic_write_json
from . import launch, logs, paths, window_focus
from .errors import ServiceError
from .process_manager import SessionConflict, kill_process_group, process_manager
from .session import display_env
from .sound_tag import DISCORD, sound_tag

log = logging.getLogger(__name__)

CONFIG_FILE = paths.config_dir() / "discord.json"
# `signed_in` is what Discord's own page last showed, for Settings to say.
DEFAULTS = {"enabled": False, "signed_in": False}

WM_CLASS = "gamecore-discord"
# Chromium prints to stdout as well; only lines that start with this are ours.
PREFIX = "gamecore-discord:"

# From the order to a window. Past it something is wrong, and the interface
# must not go on ignoring the pad for a window that never came.
SHOW_WAIT_S = 20.0
QUIT_WAIT_S = 3.0

_lock = asyncio.Lock()
_open = False
# The session suspended to make room, so that closing resumes that one and not
# whichever happens to have been suspended last.
_paused: int | None = None
_proc: asyncio.subprocess.Process | None = None
_listener: asyncio.Task | None = None
# Set when the current show() is settled: the window is up, or it never will be.
_settled = asyncio.Event()


def load_config() -> dict:
    try:
        saved = json.loads(CONFIG_FILE.read_text())
        return {k: bool(saved.get(k, v)) for k, v in DEFAULTS.items()}
    except (OSError, ValueError, AttributeError):
        return dict(DEFAULTS)


def _save(**changes: bool) -> None:
    atomic_write_json(CONFIG_FILE, {**load_config(), **changes}, indent=2)


def is_open() -> bool:
    return _open


def state() -> dict:
    return {**load_config(), "open": _open}


async def _announce() -> None:
    await ws.broadcast("discord:state", state())


async def _set_open(value: bool) -> None:
    global _open
    _open = value
    await _announce()


# ── the process ─────────────────────────────────────────────────────────────

async def _start() -> None:
    """Start the Discord process unless it is already running."""
    global _proc, _listener
    if _proc is not None and _proc.returncode is None:
        return
    cmd = [str(p) for p in paths.browser_app()] + ["--discord"]
    with logs.launch_output("discord", "discord", cmd) as errors:
        _proc = await asyncio.create_subprocess_exec(
            *cmd, env={**await display_env(), **sound_tag(DISCORD)}, start_new_session=True,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=errors)
    _let_sound_go_first(_proc.pid)
    _listener = asyncio.create_task(_listen(_proc))


def _let_sound_go_first(pid: int) -> None:
    """Let Discord ask for real time for the threads that play the call.

    A game busy on every core makes them wait, and the voices break up. The unit
    gives the right as a hard limit only, so the games do not inherit it.
    """
    with suppress(OSError):         # ended already
        hard = resource.getrlimit(resource.RLIMIT_RTPRIO)[1]
        resource.prlimit(pid, resource.RLIMIT_RTPRIO, (hard, hard))


async def _order(word: str) -> None:
    if _proc is None or _proc.returncode is not None:
        return
    try:
        _proc.stdin.write(f"{word}\n".encode())
        await _proc.stdin.drain()
    except OSError:
        log.info("discord: it ended before it could be told to %s", word)


async def _listen(proc: asyncio.subprocess.Process) -> None:
    """Hear what the window says, until the process ends."""
    while True:
        try:
            raw = await proc.stdout.readline()
        except ValueError:
            continue                # a line past the stream's limit is not ours
        if not raw:
            break
        line = raw.decode(errors="replace").strip()
        if not line.startswith(PREFIX):
            continue
        try:
            await _heard(line[len(PREFIX):].strip())
        except Exception:
            # This loop also gives the game back after a crash: it has to go on.
            log.exception("discord: could not act on %r", line)
    await proc.wait()
    # Gone by itself: a game must not stay frozen under a window that crashed.
    if proc is _proc:
        await hide()


async def _heard(said: str) -> None:
    if said == "shown":
        _settled.set()
        # The window manager may refuse the focus to a window the pad opened:
        # it does not count a pad as somebody asking.
        await window_focus.raise_class(WM_CLASS)
    elif said == "close":
        await hide(resume=False)
    elif said in ("account in", "account out"):
        signed_in = said == "account in"
        if load_config()["signed_in"] != signed_in:
            _save(signed_in=signed_in)
            await _announce()


# ── showing and hiding ──────────────────────────────────────────────────────

async def _suspend_game() -> int | None:
    """Freeze what is on the screen. Returns its session, None if nothing was."""
    if not process_manager.is_foreground:
        return None
    session = process_manager.foreground_session
    try:
        await process_manager.background()
    except SessionConflict as e:
        raise ServiceError(409, str(e)) from e
    return session.session_id


async def show() -> dict:
    """Put Discord on the screen, suspending the game under it."""
    global _paused, _settled
    async with _lock:
        if _open:
            return state()
        if not load_config()["enabled"]:
            raise ServiceError(409, "Discord is turned off in Settings")
        if reason := launch.closed():
            raise ServiceError(409, reason)
        _settled = settled = asyncio.Event()
        # Said before the game stops covering the interface, which would
        # otherwise answer the pad for the moment in between.
        await _set_open(True)
        try:
            _paused = await _suspend_game()
            await _start()
            await _order("show")
        except Exception as e:
            await _leave(resume=True)
            if isinstance(e, OSError):
                raise ServiceError(503, f"Discord could not start: {e}") from e
            raise
        proc = _proc
    try:
        await asyncio.wait_for(settled.wait(), SHOW_WAIT_S)
    except asyncio.TimeoutError:
        log.error("discord: no window after %ss", SHOW_WAIT_S)
        # Another show() may have replaced this one: its window is not ours to take down.
        if settled is _settled:
            # Ended, not hidden: stuck once, it would be stuck the next time too.
            await close(resume=True)
        raise ServiceError(503, "Discord did not open") from None
    if proc is _proc and proc.returncode is not None:
        raise ServiceError(503, "Discord did not open")
    return state()


async def _leave(resume: bool) -> None:
    """Take Discord off the screen. Called with the lock held."""
    global _paused
    paused, _paused = _paused, None
    if resume and paused is not None and not process_manager.is_foreground:
        try:
            await process_manager.foreground(paused)
        except SessionConflict as e:
            log.info("discord: the game under it cannot come back (%s)", e)
    # After the game is in front again: the interface would flash between the two.
    await _order("hide")
    await _set_open(False)
    _settled.set()


async def hide(resume: bool = True) -> None:
    """Take Discord off the screen. It keeps running, and so does a call.

    The game that was under it comes back, unless `resume` is false: then it
    stays suspended and the player is in the interface.
    """
    async with _lock:
        if _open:
            await _leave(resume)


async def toggle() -> None:
    """The guide button held down. With Discord off in Settings, nothing."""
    if _open:
        await hide()
    elif load_config()["enabled"]:
        try:
            await show()
        except ServiceError as e:
            log.warning("discord: not opened (%s)", e.detail)


# ── the switch ──────────────────────────────────────────────────────────────

async def _quit() -> None:
    """End the process. Closing its stdin lets it save the sign-in first."""
    global _proc
    proc, _proc = _proc, None
    if proc is None or proc.returncode is not None:
        return
    proc.stdin.close()
    try:
        await asyncio.wait_for(proc.wait(), QUIT_WAIT_S)
    except asyncio.TimeoutError:
        log.warning("discord: still running after %ss, killed", QUIT_WAIT_S)
        await kill_process_group(proc)


async def close(resume: bool = False) -> None:
    """End Discord, and a call with it. The game under it comes back on `resume`."""
    # Under the lock: a show() must not start a second process on the profile
    # the first one is still saving.
    async with _lock:
        if _open:
            await _leave(resume)
        await _quit()


async def set_enabled(enabled: bool) -> dict:
    """The switch in Settings. Off ends Discord; the sign-in is kept."""
    _save(enabled=enabled)
    if not enabled:
        await close(resume=True)
    await _announce()
    return state()
