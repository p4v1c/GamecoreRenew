"""When the folder is looked at, what is remembered of it, what the TV is told.

Looked at when what it holds, the consoles on the grid or GameCore's version
changed since the last look, a restart in between included. Never while a game
is on: a firmware install and an emulator's settings do not mix with one.
"""
from __future__ import annotations

import asyncio
import json
import logging
import shutil
import threading
import time
import uuid
from pathlib import Path

from ...utils import atomic_write, atomic_write_json
from .. import configgen, paths, systems
from ..catalog import appid, load_catalog
from ..errors import ServiceError
from ..process_manager import process_manager
from . import intake, place

log = logging.getLogger(__name__)

# Two looks that agree mean the copy is over: 5 to 10 s after the last byte.
POLL_S = 5.0
RETRY_FAILED_S = 600.0          # then twice as long each time: a damaged file stays damaged
MAX_DOUBLINGS = 5

README_TEXT = """GameCore: BIOS, firmware and key files
=======================================

Copy the files of your own consoles here: loose files, folders or zips.
GameCore recognises them by their content and puts each one where its
emulator reads it. PlayStation 3 and Switch firmwares are installed too.

What you copy here is never changed, moved or deleted. Keep it: a console
you add later takes its files from here.

On the TV, Settings, BIOS says what was filed, what was not recognised and
what each console still lacks.

GameCore never downloads any of these files and never says where to find them.
"""

_RUN = uuid.uuid4().hex         # this run of the backend
_lock = threading.Lock()
_chosen: set[str] = set()       # dropped files the player told us to use
_installing: str = ""           # the pack whose firmware is being installed


class GameOn(Exception):
    """A game started while the folder was being read."""


def _state_file() -> Path:
    return paths.config_dir() / "bios-folder.json"


def _load() -> dict:
    """{"signature", "rows", "filed", "installing", "run"}; {} when there is none."""
    try:
        state = json.loads(_state_file().read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def _interrupted(state: dict) -> str:
    """The pack whose firmware install a power cut or a restart stopped, or ""."""
    return state.get("installing", "") if state.get("run") != _RUN else ""


def report() -> dict:
    """For the BIOS page: the folder and a row per dropped file."""
    return {"path": str(paths.bios_dir()), "rows": _load().get("rows", []), "installing": _installing}


def use_dropped(file: str) -> None:
    """The player prefers this dropped file to the one in place."""
    if not any(r.get("file") == file and r.get("outcome") == place.KEPT for r in _load().get("rows", [])):
        raise ServiceError(404, "This file is not waiting for a choice.")
    _chosen.add(file)


def launch_blocker(system_id: str) -> str:
    """Why this console cannot start right now, or ""."""
    busy = _installing
    pack = load_catalog().get(system_id) if busy else None
    if pack is None or busy not in (pack.id, pack.emulator_owner):
        return ""
    return "Its firmware is being installed. Start the game again in a minute."


def _version() -> str:
    try:
        return (paths.GAMECORE_ROOT / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _signature(files: list, live: set[str]) -> str:
    """JSON text, so what was saved and what is seen compare as they are."""
    return json.dumps([_version(), sorted(live), files])


def _live() -> set[str]:
    return {row["id"] for row in systems.get_systems() if isinstance(row, dict) and "id" in row}


def _prepare_folder() -> Path:
    folder = paths.bios_dir()
    folder.mkdir(parents=True, exist_ok=True)
    readme = folder / intake.README
    if not readme.exists():
        atomic_write(readme, README_TEXT)
    return folder


def look(files: list, live: set[str]) -> list[dict]:
    """One pass over the folder. Returns the rows, which are also saved."""
    global _installing
    folder, state = paths.bios_dir(), _load()
    work = folder / ".work"
    shutil.rmtree(work, ignore_errors=True)      # a power cut leaves one
    appid.probe(timeout=10)                      # a console added since has its folder now
    packs = load_catalog()
    chosen = set(_chosen)
    run = place.Pass(packs=packs, live=live, home=configgen.HOME, set_aside=folder / ".replaced",
                     replace=chosen, filed=dict(state.get("filed", {})))
    # Cut in the middle, an install looks finished: it is done again.
    interrupted = _interrupted(state)

    def installing(system_id: str) -> None:
        global _installing
        _installing = system_id         # first: from here on launch_blocker() refuses its games
        if system_id and _game_on():
            raise GameOn
        run.redo = bool(system_id) and interrupted == system_id
        atomic_write_json(_state_file(), {**state, "filed": run.filed, "signature": "",
                                          "installing": system_id, "run": _RUN})

    try:
        found, rows = intake.recognise(folder, files, work, place.declared_zips(packs))
        rows = place.place_all(found, run, installing) + rows
    finally:
        _installing = ""
        shutil.rmtree(work, ignore_errors=True)
    _chosen.difference_update(chosen)
    atomic_write_json(_state_file(), {"signature": _signature(files, live), "rows": rows, "filed": run.filed},
                      indent=1)
    for r in rows:
        log.info("bios folder: %s: %s %s", r["file"], r["outcome"], r.get("reason", ""))
    return rows


def _game_on() -> bool:
    from ..launch import is_launching       # it asks launch_blocker() here
    return bool(is_launching() or process_manager.current_game or process_manager.background_sessions)


def _news(rows: list[dict], before: list[dict]) -> dict:
    """What changed for the player: filed now, and files that need a look."""
    seen = {(r.get("file"), r.get("outcome")) for r in before}
    return {"filed": [{"label": r["label"], "system": r["system_label"]}
                      for r in rows if r["outcome"] in (place.FILED, place.REPLACED)],
            "attention": sum(r["outcome"] in (intake.UNKNOWN, place.KEPT, place.FAILED)
                             and (r["file"], r["outcome"]) not in seen for r in rows)}


class Watcher:
    """The state between two polls."""

    def __init__(self) -> None:
        self._previous: str | None = None
        self._looked_at = 0.0
        self._retries = 0
        self._first = True
        self.news: list[dict] = []      # held until a screen is there to show it

    def _is_due(self, signature: str, state: dict) -> bool:
        if _chosen or signature != state.get("signature"):
            return True
        rows = state.get("rows", [])
        if self._first and any(r.get("outcome") in (place.FILED, place.REPLACED, place.SAME) and r.get("dest")
                               and not Path(r["dest"]).exists() for r in rows):
            return True                 # an emulator removed with its data came back
        return (time.monotonic() - self._looked_at > RETRY_FAILED_S * 2 ** self._retries
                and any(r.get("outcome") == place.FAILED for r in rows))

    def poll(self) -> None:
        """One comparison; a pass when something changed and is done changing."""
        if _game_on():
            return
        folder = _prepare_folder()
        files, live = intake.listing(folder), _live()
        signature = _signature(files, live)
        settled, self._previous = signature == self._previous, signature
        if not settled:
            return
        with _lock:
            state = _load()
            if not self._is_due(signature, state):
                self._first = False
                return
            try:
                rows = look(files, live)
            except GameOn:
                return
        same = signature == state.get("signature")
        self._retries = min(self._retries + 1, MAX_DOUBLINGS) if same else 0
        self._first, self._looked_at = False, time.monotonic()
        self.news.append(_news(rows, state.get("rows", [])))


async def run() -> None:
    """Watch the folder for as long as the box is up."""
    from ... import ws

    watcher = Watcher()
    while True:
        try:
            await asyncio.to_thread(watcher.poll)
            while watcher.news and ws.has_clients():
                await ws.broadcast("bios:filed", watcher.news.pop(0))
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("bios folder: the look failed, trying again")
            await asyncio.sleep(RETRY_FAILED_S)      # a full disk, most likely
        await asyncio.sleep(POLL_S)
