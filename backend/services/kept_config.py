"""An emulator asked to leave writes its settings as it read them at its start:
a pad plugged in during the game had lost its keys for the next one. Killed, it
wrote nothing, so the file is put back as it was when the game was closed."""
from __future__ import annotations

import logging

from ..utils import atomic_write_bytes
from . import configgen
from .catalog import load_catalog

log = logging.getLogger(__name__)


def keep(session) -> None:
    """Remember the settings file GameCore writes for this session's emulator."""
    from . import gamepad_monitor
    pack = load_catalog().get(session.system_id)
    opts = pack and configgen.generator_opts(pack, configgen.HOME, configgen.SNAP_DIR)
    try:
        if opts:
            pads = None if gamepad_monitor.unprofiled() else gamepad_monitor.roster()
            session.kept_config = (opts["target"], opts["target"].read_bytes(), pads)
    except OSError:
        pass


def put_back(session) -> None:
    """Once, before the profile's saves are released: they are in that file too.
    Never raises: a session's end must still be recorded."""
    kept, session.kept_config = session.kept_config, None
    if not kept:
        return
    from . import gamepad_monitor
    target, content, pads = kept
    try:
        if target.read_bytes() != content:
            atomic_write_bytes(target, content)
    except OSError:
        log.exception("could not put %s back", target)
    if pads is None or pads != gamepad_monitor.roster():     # one was written in the meantime
        gamepad_monitor.request_reprofile()
