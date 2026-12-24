"""The programs that play sound, one row each, with their volume and mute.

What GameCore starts carries its id in its sound streams (`sound_tag`): Discord
and the browser are the same Electron, YouTube and Twitch the same Firefox, and
a sandboxed emulator reports a pid of its own. WirePlumber files the levels it
remembers under the same id, so each keeps its own.
"""
import asyncio
import json
import re
from functools import lru_cache
from pathlib import Path

from . import local_media, pipewire, systems
from .errors import ServiceError
from .process_manager import Session, process_manager
from .rom_scanner import clean_name
from .sound_tag import DISCORD, INTERFACE, TAG

# electron/browser/share-sound.js: what a shared screen listens through.
SHARE_NODES = "gamecore-share"
NAME_MAX = 60
_KIND_ORDER = {"game": 0, "app": 1, "other": 2}

# Levels asked of a program that is suspended. One that speaks to PipeWire
# itself applies them, and reports them, only once it runs again. Until then
# wpctl waits for it, although the order is given within a few milliseconds.
SUSPENDED_SECS = 0.5
_asked: dict[int, tuple[int, bool]] = {}
_lock = asyncio.Lock()


def _percent(props: dict) -> int:
    """The loudest channel on wpctl's scale, which is the cube root."""
    channels = props.get("channelVolumes") or [props.get("volume", 1.0)]
    return round(min(1.0, max(0.0, *channels, 0.0) ** (1 / 3)) * 100)


def read_streams(objects: list) -> list[dict]:
    """Every stream that plays, from what pw-dump prints: node, app, name, volume, muted."""
    found = []
    for obj in objects:
        info = obj.get("info") or {}
        props = info.get("props") or {}
        if obj.get("type") != "PipeWire:Interface:Node" or props.get("media.class") != "Stream/Output/Audio":
            continue
        # A link group is a loopback or a filter: plumbing, not a program.
        if props.get("node.link-group") or str(props.get("node.name", "")).startswith(SHARE_NODES):
            continue
        tag = str(props.get("application.id", ""))
        name = " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", str(
            props.get("application.name") or props.get("node.name") or "")).split())[:NAME_MAX]
        ours = tag.startswith(TAG)
        if tag == TAG + INTERFACE or not ours and (info.get("state") != "running" or not name):
            continue
        level = ((info.get("params") or {}).get("Props") or [{}])[0]
        found.append({"node": int(obj["id"]), "serial": int(props.get("object.serial", obj["id"])),
                      "app": tag.removeprefix(TAG) if ours else f"other:{name}", "name": name,
                      "volume": _percent(level), "muted": bool(level.get("mute"))})
    return found


@lru_cache(maxsize=16)
def _game_title(system_id: str, rom_path: str, game_key: str) -> str:
    rom = Path(rom_path)
    title = local_media.get_title(system_id, rom) if rom_path and rom.is_dir() else None
    return title or clean_name(game_key)


def _describe(app: str, name: str, session: Session | None) -> dict:
    """The name a person knows it by. `game` names still need the interface's formatting."""
    if app.startswith("other:"):
        return {"name": name, "kind": "other"}
    if app == DISCORD:
        return {"name": "Discord", "kind": "app"}
    if session is not None and not session.is_app:
        return {"name": _game_title(session.system_id, session.rom_path, session.game_key), "kind": "game"}
    row = systems.find(app)
    return {"name": (row or {}).get("label") or name or app, "kind": "app"}


async def _read() -> tuple[list[dict], dict[str, Session]]:
    code, out = await pipewire.run("pw-dump", errors=False)
    try:
        streams = read_streams(json.loads(out)) if code == 0 else None
    except (ValueError, TypeError, AttributeError):
        streams = None
    if streams is None:
        raise ServiceError(503, "Could not read which applications are playing")
    held = process_manager.background_sessions
    front = process_manager.foreground_session
    sessions = {s.system_id: s for s in [*held, *([front] if front else [])]}
    paused = {s.system_id for s in held} - ({front.system_id} if front else set())
    waiting = {s["serial"] for s in streams if s["app"] in paused}
    for serial in [n for n in _asked if n not in waiting]:
        del _asked[serial]
    for stream in streams:
        if stream["serial"] in _asked:
            stream["volume"], stream["muted"] = _asked[stream["serial"]]
    return streams, sessions


def _rows(streams: list[dict], sessions: dict[str, Session]) -> list[dict]:
    apps: dict[str, list[dict]] = {}
    for stream in streams:
        apps.setdefault(stream["app"], []).append(stream)
    rows = []
    for app, mine in apps.items():
        session = sessions.get(app)
        rows.append({"id": app, **_describe(app, mine[0]["name"], session),
                     "volume": max(s["volume"] for s in mine), "muted": all(s["muted"] for s in mine),
                     "paused": session is not None and session.state == "background"})
    return sorted(rows, key=lambda r: (_KIND_ORDER[r["kind"]], r["name"].lower(), r["id"]))


async def list_apps() -> list[dict]:
    """One row per program: id, name, kind (game, app, other), volume, muted, paused."""
    async with _lock:
        streams, sessions = await _read()
    return await asyncio.to_thread(_rows, streams, sessions)


async def set_app(app: str, volume: int | None = None, muted: bool | None = None) -> None:
    """Set every stream of one program. A volume above 0 ends a mute, as the main one does."""
    if volume is not None:
        volume = max(0, min(100, volume))
        muted = False if volume and muted is None else muted
    # One at a time: two presses in a row must land in their order.
    async with _lock:
        streams, sessions = await _read()
        mine = [s for s in streams if s["app"] == app]
        if not mine:
            raise ServiceError(404, "This application is not playing any more")
        session = sessions.get(app)
        paused = session is not None and session.state == "background"
        secs = SUSPENDED_SECS if paused else None
        orders = []
        for stream in mine:
            node = str(stream["node"])
            if volume is not None:
                orders.append(pipewire.run("wpctl", "set-volume", node, f"{volume}%", secs=secs))
            if muted is not None:
                orders.append(pipewire.run("wpctl", "set-mute", node, str(int(muted)), secs=secs))
        answers = await asyncio.gather(*orders)
        if any(code and not (paused and code == pipewire.NO_ANSWER) for code, _ in answers):
            raise ServiceError(503, "The sound system refused the change")
        if paused:
            for stream in mine:
                _asked[stream["serial"]] = (
                    stream["volume"] if volume is None else volume,
                    stream["muted"] if muted is None else muted)
