"""DuckStation (PS1) — role bindings, an SDL index, the multitap for slots 3+, no update check.

All the mechanics live in the shared tier0 helper: PCSX2 and DuckStation differ
only in three values, and those are declared in pack.json
(`controllers.padType`, `controllers.multitap`).
"""
from __future__ import annotations

from collections.abc import Collection
from pathlib import Path

from backend.services.configgen.helpers import tier0
from backend.services.configgen.helpers.base import atomic_write, backup
from backend.services.configgen.helpers.ini import set_key, set_section, section

EMU_ID = "duckstation"


def generate(player_index: int, pad, opts: dict) -> str | None:
    ctl = opts["controllers"]
    return tier0.apply(opts["target"], EMU_ID, player_index,
                       pad_type=ctl["padType"], multitap=ctl.get("multitap"))


def release(player_index: int, opts: dict,
            occupied: Collection[int] = ()) -> list[str]:
    ctl = opts["controllers"]
    return tier0.release(opts["target"], EMU_ID, player_index,
                         multitap=ctl.get("multitap"), occupied=occupied)


def disable_update_check(settings: Path) -> bool:
    """Force `[AutoUpdater] CheckAtStartup = false`. Returns True if it wrote.

    The AppImage checks at every start: its updater window covers the game
    and holds a black screen for ~9 s. The seed only reaches new installs.
    """
    if not settings.is_file():
        return False
    text = settings.read_text()
    if section(text, "AutoUpdater") is None:
        new = set_section(text, "AutoUpdater", "CheckAtStartup = false\n")
    else:
        new, _ = set_key(text, "AutoUpdater", "CheckAtStartup", "false")
    if new == text:
        return False
    backup(settings)
    atomic_write(settings, new)
    return True


def prepare_launch(*, home, **_launch) -> dict:
    """Before DuckStation starts: no update check on this box."""
    from backend.services import configgen
    from backend.services.catalog import load_catalog

    config_dir = configgen.resolve_config_dir(load_catalog()[EMU_ID], Path(home))
    if config_dir is not None:
        disable_update_check(config_dir / "settings.ini")
    return {}
