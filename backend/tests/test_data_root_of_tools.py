"""The tools run by hand find the player's data where the service keeps it."""
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("tool, args", [("scripts/check-install.sh", ()), ("install/bin/gamecore-theme", ("list",))])
def test_the_data_root_is_the_one_of_the_service(tmp_path, tool, args):
    """An installed box looked broken: its config/ was searched under the code."""
    data = tmp_path / "userdata"
    (data / "config" / "themes" / "mine").mkdir(parents=True)
    (data / "config" / "themes" / "mine" / "theme.json").write_text('{"id": "mine", "name": "Mine", "version": "1.0.0"}')
    fake = tmp_path / "bin" / "systemctl"
    fake.parent.mkdir()
    fake.write_text(f"#!/bin/sh\necho GAMECORE_PATH=/opt/GameCore GAMECORE_DATA={data} GAMECORE_BACKEND_PORT=1\n")
    fake.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k != "GAMECORE_DATA"}
    env |= {"PATH": f"{fake.parent}:{env['PATH']}", "GAMECORE_PATH": str(tmp_path / "code")}
    out = subprocess.run(["bash", str(ROOT / tool), *args], env=env, capture_output=True, text=True, timeout=60)
    assert "mine" in out.stdout or "config/\n" in out.stdout, out.stdout + out.stderr
