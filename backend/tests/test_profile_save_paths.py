"""Save options and folders pointed at a profile and back, on real seed files.

The owner's values are remembered before the first write and put back for the
primary profile; folders are swapped for a symlink and renamed back, never
copied.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from backend.services import profile_save_paths as psp
from backend.services.errors import ServiceError

CATALOG = Path(__file__).resolve().parents[2] / "catalog"


def _keys(file: Path, pack: str) -> list[tuple[Path, dict]]:
    import json
    spec = json.loads((CATALOG / pack / "pack.json").read_text())["profileSaves"]
    return [(file, e) for e in spec["keys"]]


@pytest.fixture
def root(tmp_path):
    return tmp_path / "profile-saves"


def test_retroarch_points_at_the_profile_before_its_include_and_back(tmp_path, root):
    cfg = tmp_path / "nes.cfg"
    shutil.copy(CATALOG / "nes" / "seed" / "nes.cfg", cfg)
    seed = cfg.read_text()
    sam = root / "sam" / "nes"
    psp.apply_keys(_keys(cfg, "nes"), sam, root)
    text = cfg.read_text()
    assert f'savefile_directory = "{sam}/saves"' in text
    assert text.index("savestate_directory") < text.index("#include"), "the include must not win"
    psp.apply_keys(_keys(cfg, "nes"), None, root)
    assert cfg.read_text() == seed, "absent before, absent again"


def test_an_ini_option_the_owner_set_comes_back(tmp_path, root):
    ini = tmp_path / "PCSX2.ini"
    shutil.copy(CATALOG / "pcsx2" / "seed" / "PCSX2.ini", ini)
    ini.write_text(ini.read_text().replace("MemoryCards = memcards", "MemoryCards = /mnt/cards"))
    before = ini.read_text()
    psp.apply_keys(_keys(ini, "pcsx2"), root / "sam" / "pcsx2", root)
    assert f"MemoryCards = {root}/sam/pcsx2/memcards" in ini.read_text()
    # Sam to Ana: still the owner's value that is remembered, not Sam's.
    psp.apply_keys(_keys(ini, "pcsx2"), root / "ana" / "pcsx2", root)
    psp.apply_keys(_keys(ini, "pcsx2"), None, root)
    assert ini.read_text() == before


def test_a_missing_section_is_added_and_removed_again(tmp_path, root):
    ini = tmp_path / "settings.ini"
    ini.write_text("[Main]\nSettingsVersion = 3\n")
    psp.apply_keys(_keys(ini, "duckstation"), root / "sam" / "duckstation", root)
    assert "[MemoryCards]\nDirectory = " in ini.read_text()
    psp.apply_keys(_keys(ini, "duckstation"), None, root)
    assert "Directory" not in ini.read_text() and "SaveStates" not in ini.read_text()


def test_qt_keys_with_backslashes(tmp_path, root):
    ini = tmp_path / "qt-config.ini"
    shutil.copy(CATALOG / "azahar" / "seed" / "qt-config.ini", ini)
    before = ini.read_text()
    psp.apply_keys(_keys(ini, "azahar"), root / "sam" / "azahar", root)
    text = ini.read_text()
    assert "use_custom_storage=true" in text and "use_custom_storage\\default=false" in text
    assert f"sdmc_directory={root}/sam/azahar/sdmc/" in text
    assert "nand_directory=" in text, "the NAND stays shared"
    psp.apply_keys(_keys(ini, "azahar"), None, root)
    assert ini.read_text() == before


def test_no_config_file_yet_still_gives_a_profile_its_folder(tmp_path, root):
    """RetroArch writes its .cfg on exit: a box that never ran a system has none,
    and refusing would lock every profile but the owner out of it."""
    missing = tmp_path / "cfg" / "nes.cfg"
    psp.apply_keys(_keys(missing, "nes"), None, root)
    assert not missing.exists(), "the primary writes nothing"
    psp.apply_keys(_keys(missing, "nes"), root / "sam" / "nes", root)
    assert str(root / "sam" / "nes") in missing.read_text()
    psp.apply_keys(_keys(missing, "nes"), None, root)
    assert "savefile_directory" not in missing.read_text(), "the owner's 'absent' comes back"


def test_a_folder_is_swapped_for_a_link_and_renamed_back(tmp_path):
    saves = tmp_path / "PSP" / "SAVEDATA"
    (saves / "ULUS10041").mkdir(parents=True)
    (saves / "ULUS10041" / "DATA.BIN").write_text("owner")
    sam = tmp_path / "profile-saves" / "sam" / "ppsspp" / "SAVEDATA"
    psp.apply_dir(saves, sam, sam.parents[2])
    assert saves.is_symlink() and saves.resolve() == sam.resolve()
    assert (tmp_path / "PSP" / "SAVEDATA.gamecore-primary" / "ULUS10041" / "DATA.BIN").read_text() == "owner"
    (saves / "NEW").mkdir()                       # Sam's game writes through the link
    psp.apply_dir(saves, None, sam.parents[2])
    assert not saves.is_symlink() and (saves / "ULUS10041" / "DATA.BIN").read_text() == "owner"
    assert (sam / "NEW").is_dir(), "Sam's save stays in Sam's folder"
    psp.apply_dir(saves, None, sam.parents[2])    # nothing to do twice


def test_a_folder_the_emulator_never_made_still_gets_a_link(tmp_path):
    saves = tmp_path / "nand" / "user" / "save"
    saves.parent.mkdir(parents=True)
    psp.apply_dir(saves, tmp_path / "sam", tmp_path)
    assert saves.is_symlink()
    psp.apply_dir(saves, None, tmp_path)
    assert not saves.exists()


def test_a_second_profile_can_be_the_first_to_play(tmp_path):
    """Nobody with a pad can "start the emulator once": the game is that start."""
    saves = tmp_path / "dev_hdd0" / "home" / "00000001" / "savedata"
    psp.apply_dir(saves, tmp_path / "sam", tmp_path)
    assert saves.is_symlink()
    psp.apply_dir(saves, None, tmp_path)
    assert saves.parent.is_dir() and not saves.exists()


def test_two_real_folders_are_never_merged(tmp_path):
    saves = tmp_path / "SAVEDATA"
    saves.mkdir()
    (tmp_path / "SAVEDATA.gamecore-primary").mkdir()
    with pytest.raises(ServiceError):
        psp.apply_dir(saves, None, tmp_path)
    with pytest.raises(ServiceError):
        psp.apply_dir(saves, tmp_path / "sam", tmp_path)


def test_the_owners_own_symlink_is_kept_for_every_profile(tmp_path):
    elsewhere = tmp_path / "usb" / "switch-saves"
    (elsewhere / "0100").mkdir(parents=True)
    saves = tmp_path / "nand" / "user" / "save"
    saves.parent.mkdir(parents=True)
    saves.symlink_to(elsewhere)                   # the owner keeps his saves on another disk
    root = tmp_path / "profile-saves"
    psp.apply_dir(saves, None, root)              # the primary profile launches
    assert saves.is_symlink() and saves.resolve() == elsewhere.resolve()
    psp.apply_dir(saves, root / "sam" / "switch" / "save", root)
    assert saves.resolve() == (root / "sam" / "switch" / "save").resolve()
    psp.apply_dir(saves, None, root)
    assert saves.is_symlink() and saves.resolve() == elsewhere.resolve()
    assert (elsewhere / "0100").is_dir()


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads any file")
def test_a_record_that_cannot_be_read_stops_the_launch(tmp_path):
    """Read as empty, the next write forgot where the owner's own saves are."""
    root, cfg = tmp_path / "profile-saves", tmp_path / "emu.cfg"
    cfg.write_text("saves = mine\n")
    entries = [(cfg, {"key": "saves", "value": "@SAVES@"})]
    psp.apply_keys(entries, tmp_path / "sam", root)
    store = root / psp.STORE_NAME
    store.chmod(0)
    with pytest.raises(PermissionError):
        psp.apply_keys(entries, tmp_path / "sam", root)
    store.chmod(0o600)
    psp.apply_keys(entries, None, root)
    assert cfg.read_text() == "saves = mine\n"


def test_a_second_profile_may_play_the_first_n64_game(tmp_path, root):
    """RMG writes its own folders at its first start only, over a profile's, unless a
    mark says it did. With the options gone after that, it starts no game any more."""
    cfg = tmp_path / "mupen64plus.cfg"
    cfg.write_text("[Core]\nVersion = 1.01\n")            # GameCore's pads come before RMG's first start
    keys = _keys(cfg, "gopher64")
    psp.apply_keys(keys, tmp_path / "saves" / "p2", root)
    text = cfg.read_text()
    assert "p2/sram" in psp.read_key(text, "Core", "SaveSRAMPath")
    assert psp.read_key(text, "Rosalie's Mupen GUI Core Settings", "HasForceUsedSetOnce") == "True"
    psp.apply_keys(keys, None, root)
    healed = cfg.read_text()
    assert psp.read_key(healed, "Core", "SaveSRAMPath").endswith('/Save/Game"')
    assert psp.read_key(healed, "Core", "SaveStatePath").endswith('/Save/State"')

    # A box that lost them before this repair gets them back at the primary's next game.
    cfg.write_text("[Core]\nVersion = 1.01\n")
    psp.apply_keys(keys, None, root)
    assert sorted(cfg.read_text().splitlines()) == sorted(healed.splitlines())

    # No file at all: without its version RMG's core empties [Core], folders included.
    cfg.unlink()
    psp.apply_keys(keys, tmp_path / "saves" / "p2", root)
    assert psp.read_key(cfg.read_text(), "Core", "Version") == "1.01"
    psp.apply_keys(keys, None, root)

    # What the owner chose is never replaced.
    mine = psp.write_key(healed, "Core", "ScreenshotPath", '"/mnt/shots"')
    mine = psp.write_key(mine, "Core", "SaveSRAMPath", '"/mnt/n64"')
    cfg.write_text(mine)
    psp.apply_keys(keys, tmp_path / "saves" / "p2", root)
    assert psp.read_key(cfg.read_text(), "Core", "ScreenshotPath") == '"/mnt/shots"'
    psp.apply_keys(keys, None, root)
    assert cfg.read_text() == mine
