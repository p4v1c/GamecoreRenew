"""A `.cmd` in the MAME folder is MAME's own command line, and it may come from a phone."""
import pytest

from backend.routers.games import scan_roms
from backend.services import launch
from backend.services.errors import ServiceError


@pytest.mark.parametrize("line, fine", [
    ("kof98", True), ('mame genesis -cart "Sonic - The Game.zip" -rp "/userdata/roms"', True),
    ("cdi -cdrom game.chd -bios cdi910\n", True),
    ("pong -autoboot_script notes.zip", False), ('pong "-script" notes.zip', False),
    ("pong\x0b-script notes.zip", False), ("pong --script notes.zip", False),
    ("pong -autoboot_command x", False), ("pong -plugins -pluginspath .", False),
    ("pong -cart1 -console", False), ("pong " + "x" * 5000, False)])
def test_a_command_file_names_a_game_and_starts_nothing_else(tmp_path, line, fine):
    """The real core ran a program from a Lua script that was uploaded as notes.zip."""
    rom = tmp_path / "game.cmd"
    rom.write_text(line, newline="")
    assert [g["filename"] for g in scan_roms(tmp_path, ["*.zip", "*.cmd"])] == ["game.cmd"] * fine
    system = {"romsPath": str(tmp_path)}
    if fine:
        launch._check_rom_path(system, str(rom))
    else:   # changed since it was listed
        with pytest.raises(ServiceError) as refused:
            launch._check_rom_path(system, str(rom))
        assert refused.value.status == 403
