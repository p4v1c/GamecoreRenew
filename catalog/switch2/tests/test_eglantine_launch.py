"""The Switch 2 launcher hands Eglantine a file it can open, with its own XDG dirs."""
from __future__ import annotations

import subprocess
from pathlib import Path

LAUNCH = Path(__file__).resolve().parents[1] / "files" / "eglantine-launch.sh"


def _run(tmp_path: Path, game: Path) -> subprocess.CompletedProcess:
    fake = tmp_path / "eglantine.AppImage"
    fake.write_text('#!/bin/sh\necho "$XDG_DATA_HOME"; printf "%s\\n" "$@"\n')
    fake.chmod(0o755)
    env = {"HOME": str(tmp_path / "home"), "PATH": "/usr/bin:/bin"}
    return subprocess.run(["sh", str(LAUNCH), str(fake), str(game)], env=env,
                          capture_output=True, text=True)


def test_a_folder_holding_a_packed_dump_passes_the_package(tmp_path):
    game = tmp_path / "Pokemon Pokopia"
    game.mkdir()
    (game / "Pokemon Pokopia.nup").write_bytes(b"")
    out = _run(tmp_path, game).stdout.splitlines()
    assert out == [f"{tmp_path}/home/.local/share/gamecore-eglantine/data", "-f", "-g",
                   str(game / "Pokemon Pokopia.nup")]


def test_a_loose_dump_folder_is_passed_as_its_exefs_even_one_level_down(tmp_path):
    game = tmp_path / "Mario Kart World 1.8"
    (game / "Mario kart world" / "exefs").mkdir(parents=True)
    (game / "Mario kart world" / "exefs" / "main").write_bytes(b"")
    (game / "Mario kart world" / "romfs").mkdir()
    out = _run(tmp_path, game).stdout.splitlines()
    assert out[-1] == str(game / "Mario kart world" / "exefs")


def test_a_folder_without_exefs_refuses_with_a_message(tmp_path):
    (tmp_path / "Not a dump").mkdir()
    result = _run(tmp_path, tmp_path / "Not a dump")
    assert result.returncode == 1
    assert "no .nup, .nx or exefs/main" in result.stderr
