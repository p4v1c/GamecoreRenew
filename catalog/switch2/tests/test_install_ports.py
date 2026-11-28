"""postInstall: a tile for each built port, none for an unbuilt one, the player's copy kept."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

STEP = Path(__file__).resolve().parents[1] / "steps" / "install-ports.sh"
OOT = "The Legend of Zelda Ocarina of Time.sh"


def _data(tmp_path: Path) -> Path:
    """A data root where both launchers are already fetched: the step stays offline."""
    data = tmp_path / "data"
    recomp = data / "Recomp"
    (recomp / "MarioKartWorld").mkdir(parents=True)
    appimage = recomp / "MarioKartWorld" / "mkw-recomp.AppImage"
    appimage.write_text("")
    appimage.chmod(0o755)
    (recomp / "Pokopia" / "launcher").mkdir(parents=True)
    (recomp / "Pokopia" / "launcher" / "Recompia.AppImage").write_text("")
    longshot = recomp / "Longshot" / "game" / "bin" / "longshot"
    longshot.parent.mkdir(parents=True)
    longshot.write_text("")
    longshot.chmod(0o755)
    return data


def _run(data: Path) -> subprocess.CompletedProcess:
    env = {"GAMECORE_DATA": str(data), "PATH": "/usr/bin:/bin", "HOME": str(data)}
    return subprocess.run(["bash", str(STEP)], env=env, capture_output=True, text=True, check=True)


def test_a_built_port_gets_its_tile_pointing_at_the_data_root(tmp_path):
    data = _data(tmp_path)
    out = _run(data).stdout
    tile = data / "emu" / "switch2" / OOT
    assert os.access(tile, os.X_OK)
    assert f"GAME={data}/Recomp/Longshot/game" in tile.read_text()
    assert "@RECOMP@" not in tile.read_text()
    assert "Ocarina of Time tile added" in out


def test_an_unbuilt_port_gets_no_tile_and_says_how_to_build_it(tmp_path):
    data = _data(tmp_path)
    out = _run(data).stdout
    assert not (data / "emu" / "switch2" / "Mario Kart World.sh").exists()
    assert "Mario Kart World not built yet" in out and "Set up" in out


def test_the_players_own_tile_is_never_overwritten(tmp_path):
    data = _data(tmp_path)
    tile = data / "emu" / "switch2" / OOT
    tile.parent.mkdir(parents=True)
    tile.write_text("#!/bin/sh\n# mine\n")
    _run(data)
    assert tile.read_text() == "#!/bin/sh\n# mine\n"


def test_an_offline_box_still_gets_the_tiles_of_built_games(tmp_path):
    """No launcher fetched yet and no network: curl fails, the OoT tile still comes."""
    data = _data(tmp_path)
    (data / "Recomp" / "MarioKartWorld" / "mkw-recomp.AppImage").unlink()
    stub = tmp_path / "bin"
    stub.mkdir()
    (stub / "curl").write_text("#!/bin/sh\nexit 6\n")
    (stub / "curl").chmod(0o755)
    env = {"GAMECORE_DATA": str(data), "PATH": f"{stub}:/usr/bin:/bin", "HOME": str(data)}
    out = subprocess.run(["bash", str(STEP)], env=env, capture_output=True, text=True, check=True).stdout
    assert "launcher not fetched" in out
    assert (data / "emu" / "switch2" / OOT).exists()
