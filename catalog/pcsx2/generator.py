"""PCSX2 (PS2) — role bindings, an SDL index, and the multitap for slots 3+.

All the mechanics live in the shared tier0 helper: PCSX2 and DuckStation differ
only in three values, and those are declared in pack.json
(`controllers.padType`, `controllers.multitap`).
"""
from __future__ import annotations

from collections.abc import Collection
from pathlib import Path

from backend.services.configgen.helpers import tier0
from backend.services.configgen.helpers.base import atomic_write
from backend.services.configgen.helpers.ini import section, set_key

EMU_ID = "pcsx2"


def generate(player_index: int, pad, opts: dict) -> str | None:
    ctl = opts["controllers"]
    return tier0.apply(opts["target"], EMU_ID, player_index,
                       pad_type=ctl["padType"], multitap=ctl.get("multitap"))


def release(player_index: int, opts: dict,
            occupied: Collection[int] = ()) -> list[str]:
    ctl = opts["controllers"]
    return tier0.release(opts["target"], EMU_ID, player_index,
                         multitap=ctl.get("multitap"), occupied=occupied)


BIOS_SIZE = 4 << 20


def choose_bios(ini: Path, folder: Path) -> str:
    """Name in PCSX2.ini a BIOS that is there. Returns it, "" when nothing changed.

    PCSX2 starts with the one its settings name or with none, and only its
    own menus pick another. A choice that still exists is the owner's."""
    try:
        text = ini.read_text(encoding="utf-8")
        images = sorted(p.name for p in folder.iterdir() if p.is_file() and p.stat().st_size == BIOS_SIZE)
    except OSError:
        return ""
    named = next((line.partition("=")[2].strip() for line in (section(text, "Filenames") or "").splitlines()
                  if line.partition("=")[0].strip() == "BIOS"), "")
    if not images or named in images or (named and (folder / named).is_file()):
        return ""
    new, changed = set_key(text, "Filenames", "BIOS", images[0])
    if not changed:
        return ""
    atomic_write(ini, new)
    return images[0]


def prepare_launch(*, rom_path, home, exec_path: str, exec_args: str,
                   deadline: float) -> dict:
    """The BIOS the player has, whatever its region, before PCSX2 reads its settings."""
    from backend.services import bios, configgen
    from backend.services.catalog import load_catalog

    pack = load_catalog()[EMU_ID]
    choose_bios(configgen.resolve_config_dir(pack, home) / "PCSX2.ini", bios.directory(pack, home))
    return {}
