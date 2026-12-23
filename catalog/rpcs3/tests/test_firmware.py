"""A dropped PS3 update: read, compared with what is installed, handed to RPCS3."""
from __future__ import annotations

import importlib.util
import struct
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("tested_rpcs3_firmware", HERE.parent / "firmware.py")
firmware = importlib.util.module_from_spec(spec)
spec.loader.exec_module(firmware)


def pup(path: Path, version: bytes = b"4.90\n", extra: int = 0) -> Path:
    header = 48 + 32
    path.write_bytes(struct.pack(">8sQQQQQ", b"SCEUF\0\0\0", 1, 1, 1, header, len(version))
                     + struct.pack(">QQQQ", 0x100, header, len(version), 0) + version + b"\0" * extra)
    return path


@pytest.fixture
def box(tmp_path, monkeypatch):
    config = tmp_path / ".var/app/net.rpcs3.RPCS3/config/rpcs3"
    calls = []

    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        assert Path(argv[-1]).is_file()
        if box.works:
            install(config, "04.9000")
        return subprocess.CompletedProcess(argv, box.code, b"")

    def install(config, version):
        (config / "dev_flash/sys/external").mkdir(parents=True, exist_ok=True)
        (config / "dev_flash/sys/external/liblv2.sprx").write_bytes(b"x")
        (config / "dev_flash/vsh/etc").mkdir(parents=True, exist_ok=True)
        (config / "dev_flash/vsh/etc/version.txt").write_text(f"release:{version}:\nbuild:1\n")

    monkeypatch.setattr(firmware.subprocess, "run", run)
    monkeypatch.setenv("DISPLAY", ":0")
    box = SimpleNamespace(works=True, code=0, calls=calls, installed=lambda v: install(config, v), dir=tmp_path,
                          install=lambda p, replace=False: firmware.install(
                              p, app_id="net.rpcs3.RPCS3", config_dir=config, replace=replace))
    return box


def test_it_is_installed_without_a_screen_and_the_original_stays(box):
    source = pup(box.dir / "any name")
    assert box.install(source) == ("filed", "")
    argv, kwargs = box.calls[0]
    assert "--headless" in argv and "--installfw" in argv
    assert "DISPLAY" not in kwargs["env"]
    assert source.is_file() and not Path(argv[-1]).exists()
    assert box.install(source) == ("same", "") and len(box.calls) == 1


def test_another_version_is_kept_until_asked(box):
    box.installed("04.8500")
    outcome, reason = box.install(pup(box.dir / "p"))
    assert outcome == "kept" and "4.85" in reason and "4.90" in reason
    assert box.install(pup(box.dir / "p"), replace=True)[0] == "replaced"


def test_code_0_does_not_mean_installed(box):
    box.works = False
    assert box.install(pup(box.dir / "p"))[0] == "failed"


def test_a_half_copied_update_never_reaches_rpcs3(box):
    source = pup(box.dir / "p")
    source.write_bytes(source.read_bytes()[:-1])
    assert "not whole" in box.install(source)[1]
    source.write_bytes(b"SCEUF")
    assert box.install(source)[0] == "failed"
    assert box.calls == []


def test_an_install_that_crashed_is_done_again_not_taken_for_complete(box):
    box.code = -11
    source = pup(box.dir / "p")
    assert box.install(source)[0] == "failed"
    box.code = 0
    assert box.install(source)[0] == "filed" and len(box.calls) == 2


def test_bytes_after_the_end_are_no_damage(box):
    assert box.install(pup(box.dir / "p", extra=5)) == ("filed", "")
