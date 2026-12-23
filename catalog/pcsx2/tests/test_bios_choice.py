"""PCSX2 starts with the BIOS its settings name: one that is there."""
import importlib.util
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("tested_pcsx2_generator_bios", HERE.parent / "generator.py")
generator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(generator)

SEED = (HERE.parent / "seed" / "PCSX2.ini").read_text()


def test_a_bios_of_another_region_is_named_and_a_choice_that_exists_stays(tmp_path):
    ini, folder = tmp_path / "PCSX2.ini", tmp_path / "bios"
    ini.write_text(SEED)
    folder.mkdir()
    (folder / "small.nvm").write_bytes(b"x")
    assert generator.choose_bios(ini, folder) == "" and ini.read_text() == SEED

    (folder / "usa.bin").write_bytes(b"\0" * generator.BIOS_SIZE)
    assert generator.choose_bios(ini, folder) == "usa.bin"
    assert ini.read_text() == SEED.replace("ps2-0150e-20001228.bin", "usa.bin")

    (folder / "a.bin").write_bytes(b"\0" * generator.BIOS_SIZE)
    assert generator.choose_bios(ini, folder) == ""
