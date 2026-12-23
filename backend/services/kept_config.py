"""An emulator asked to leave writes its settings as it read them at its start:
a pad plugged in during the game had lost its keys for the next one. Killed, it
wrote nothing, so the file is put back as it was when the game was closed."""
from __future__ import annotations

import logging
from pathlib import Path

from ..utils import atomic_write_bytes
from . import configgen
from .catalog import load_catalog

log = logging.getLogger(__name__)


def read(system_id: str) -> tuple[Path, bytes] | None:
    """The settings file GameCore writes for this system, and its content."""
    try:
        pack = load_catalog().get(system_id)
        opts = pack and configgen.generator_opts(pack, configgen.HOME, configgen.SNAP_DIR)
        return (opts["target"], opts["target"].read_bytes()) if opts else None
    except OSError:
        return None


def put_back(kept: tuple[Path, bytes] | None) -> None:
    """Never raises: a session's end must still be recorded."""
    if not kept:
        return
    target, content = kept
    try:
        if target.read_bytes() != content:
            atomic_write_bytes(target, content)
    except OSError:
        log.exception("could not put %s back", target)
