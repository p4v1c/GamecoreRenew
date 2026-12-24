"""Running PipeWire's own tools (wpctl, pw-dump) from a systemd service."""
import asyncio
import logging
import os

log = logging.getLogger(__name__)

TOOL_SECS = 5
NO_ANSWER = 124


def _session_env() -> dict:
    env = os.environ.copy()
    uid = os.getuid()
    if not env.get("XDG_RUNTIME_DIR"):
        env["XDG_RUNTIME_DIR"] = f"/run/user/{uid}"
    if not env.get("DBUS_SESSION_BUS_ADDRESS"):
        env["DBUS_SESSION_BUS_ADDRESS"] = f"unix:path=/run/user/{uid}/bus"
    return env


async def run(*args: str, errors: bool = True, secs: float | None = None) -> tuple[int, str]:
    """(exit code, output). 127 when the tool is missing, 124 when it hangs.

    `errors` adds what it writes on stderr; off for output that is parsed.
    `secs` is for a caller that expects no answer: it is not logged then.
    """
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT if errors else asyncio.subprocess.DEVNULL,
            env=_session_env(),
        )
    except OSError as e:
        log.warning("audio: %s cannot run: %s", args[0], e)
        return 127, f"{args[0]} cannot run"
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), secs or TOOL_SECS)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        if secs is None:
            log.warning("audio: %s did not answer in %ss", args[0], TOOL_SECS)
        return NO_ANSWER, f"{args[0]} did not answer"
    return proc.returncode or 0, out.decode(errors="replace").strip()
