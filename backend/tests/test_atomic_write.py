"""What the backend writes survives the wall switch: the bytes reach the disk
before the name does, or a file written for the first time comes back empty."""
import os

import pytest

from backend import utils


@pytest.mark.parametrize("write,data", [(utils.atomic_write, "é\n"), (utils.atomic_write_bytes, b"\0\n")])
def test_the_bytes_are_on_the_disk_before_the_name(tmp_path, monkeypatch, write, data):
    calls, fsync, replace = [], os.fsync, os.replace

    def flushed(fd):
        calls.append(("flush", os.fstat(fd).st_ino))
        fsync(fd)

    def renamed(src, dst):
        calls.append(("rename", os.stat(src).st_ino))
        replace(src, dst)
    monkeypatch.setattr(os, "fsync", flushed)
    monkeypatch.setattr(os, "replace", renamed)
    write(tmp_path / "x", data)
    inode = (tmp_path / "x").stat().st_ino
    assert calls == [("flush", inode), ("rename", inode)]
    assert [p.name for p in tmp_path.iterdir()] == ["x"]


def test_a_name_as_long_as_the_disk_allows_can_be_written(tmp_path):
    """A cover carries the name of its game: 80 Japanese letters are 240 bytes."""
    name = "\u30b2" * 83 + ".png"
    utils.atomic_write_bytes(tmp_path / name, b"x")
    assert [p.name for p in tmp_path.iterdir()] == [name]
