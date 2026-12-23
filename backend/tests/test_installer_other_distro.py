"""On a distribution without pacman the installer says so before it touches anything."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_another_distribution_is_refused_at_once(tmp_path):
    run = subprocess.run([shutil.which("bash"), str(ROOT / "install" / "arch.sh"), "--full"],
                         env={"PATH": str(tmp_path)}, capture_output=True, text=True, timeout=30, cwd=tmp_path)
    assert run.returncode == 1
    assert "Arch Linux and Manjaro only" in run.stderr
    assert run.stdout == "", "something ran before the check"
