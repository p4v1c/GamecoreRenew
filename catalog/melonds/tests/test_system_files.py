"""The DS files GameCore filed are named in melonDS.toml; the owner's choices stay."""
import importlib.util
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2]))
spec = importlib.util.spec_from_file_location("tested_melonds_generator_files", HERE.parent / "generator.py")
generator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generator)

SEED = (HERE.parent / "seed" / "melonDS.toml").read_text()


def _box(tmp_path):
    folder = tmp_path / "melonDS"
    folder.mkdir()
    toml = folder / "melonDS.toml"
    toml.write_text(SEED)
    return folder, toml


def test_the_three_ds_files_switch_the_external_bios_on(tmp_path):
    folder, toml = _box(tmp_path)
    assert not generator.use_system_files(toml, folder) and toml.read_text() == SEED

    (folder / "bios7.bin").write_bytes(b"7")
    (folder / "firmware.bin").write_bytes(b"f")
    assert generator.use_system_files(toml, folder)
    conf = tomllib.loads(toml.read_text())
    assert conf["DS"]["BIOS7Path"] == str(folder / "bios7.bin")
    assert conf["Emu"]["ExternalBIOSEnable"] is False, "melonDS starts nothing with one file missing"

    (folder / "bios9.bin").write_bytes(b"9")
    assert generator.use_system_files(toml, folder)
    conf = tomllib.loads(toml.read_text())
    assert conf["Emu"]["ExternalBIOSEnable"] is True
    assert conf["DSi"]["BIOS7Path"] == ""


def test_what_the_owner_set_stays(tmp_path):
    folder, toml = _box(tmp_path)
    mine = tmp_path / "mine.bin"
    mine.write_bytes(b"m")
    toml.write_text(SEED.replace('FirmwarePath = ""', f'FirmwarePath = "{mine}"', 1))
    for name in ("bios7.bin", "bios9.bin", "firmware.bin"):
        (folder / name).write_bytes(b"x")
    generator.use_system_files(toml, folder)
    assert tomllib.loads(toml.read_text())["DS"]["FirmwarePath"] == str(mine)

    off = toml.read_text().replace("ExternalBIOSEnable = true", "ExternalBIOSEnable = false")
    toml.write_text(off)
    assert not generator.use_system_files(toml, folder) and toml.read_text() == off


def test_a_dsi_file_added_later_does_not_switch_the_external_bios_back_on(tmp_path):
    folder, toml = _box(tmp_path)
    for name in ("bios7.bin", "bios9.bin", "firmware.bin"):
        (folder / name).write_bytes(b"x")
    generator.use_system_files(toml, folder)
    toml.write_text(toml.read_text().replace("ExternalBIOSEnable = true", "ExternalBIOSEnable = false"))
    (folder / "dsi_bios7.bin").write_bytes(b"7")
    assert generator.use_system_files(toml, folder)
    conf = tomllib.loads(toml.read_text())
    assert conf["DSi"]["BIOS7Path"] and conf["Emu"]["ExternalBIOSEnable"] is False


def test_a_path_the_owner_wrote_in_single_quotes_stays(tmp_path):
    folder, toml = _box(tmp_path)
    mine = tmp_path / "mine.bin"
    mine.write_bytes(b"m")
    (folder / "firmware.bin").write_bytes(b"x")
    toml.write_text(SEED.replace('FirmwarePath = ""', f"FirmwarePath = '{mine}'", 1))
    assert not generator.use_system_files(toml, folder)
