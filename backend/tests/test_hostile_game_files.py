"""A game file anybody may have made: what reads it holds a bounded amount in memory."""
import struct
import zlib

import pytest

from backend.services import cover_encode, local_media, sfo
from backend.services.iso9660 import Iso9660


def _sfo(values: list[bytes], length: int | None = None, repeat: int = 1) -> bytes:
    """A PARAM.SFO of `values`; `repeat` entries name each of them, `length` lies about their size."""
    keys, data, rows = b"", b"", b""
    for value in values:
        for _ in range(repeat):
            rows += struct.pack("<HHIII", len(keys), 0x0204, length or len(value), len(value), len(data))
            keys += f"K{len(keys)}\0".encode()
        data += value
    start = 20 + len(rows)
    return struct.pack("<4sIIII", b"\0PSF", 0x101, start, start + len(keys), len(values) * repeat) + rows + keys + data


def test_an_ordinary_description_is_read():
    assert list(sfo.parse_bytes(_sfo([b"BLES01234\0", b"A game\0"])).values()) == ["BLES01234", "A game"]


def test_a_description_whose_entries_all_name_the_same_megabyte_is_refused():
    big = b"A" * (1 << 20)
    assert sfo.parse_bytes(_sfo([big], repeat=20)) == {}
    assert sfo.parse_bytes(_sfo([b"A" * 1000], repeat=1500)) == {}


def test_a_file_as_large_as_its_disc_is_read_up_to_a_limit(tmp_path):
    image = tmp_path / "game.iso"
    with open(image, "wb") as f:
        f.seek(16 * 2048)
        f.write(b"\x01CD001")
        f.truncate(4 * 16 * 1024 * 1024)        # sparse
    with Iso9660.open(image) as iso:
        assert len(iso._read_extent(0, 0xFFFFFFFF)) == 16 * 1024 * 1024


def _png(side: int) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    dots = zlib.compress(b"\0" * (side // 8 + 1) * side)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", side, side, 1, 0, 0, 0, 0))
            + chunk(b"IDAT", dots) + chunk(b"IEND", b""))


def test_an_icon_of_a_huge_size_is_not_decoded(tmp_path, monkeypatch):
    icon = tmp_path / "ICON0.png"
    icon.write_bytes(_png(320))
    assert cover_encode.to_webp(icon).suffix == ".webp"
    icon.write_bytes(_png(5000))
    monkeypatch.setattr(cover_encode.Image.Image, "load", lambda *_: 1 / 0)     # to_webp would hide the error
    monkeypatch.setattr(cover_encode.log, "debug", lambda *a, **k: 1 / 0)
    assert cover_encode.to_webp(icon) == icon


@pytest.mark.parametrize("system, inner", [("rpcs3", "PS3_GAME/ICON0.PNG"), ("shadps4", "sce_sys/icon0.png")])
def test_an_icon_file_of_a_huge_size_is_not_read(tmp_path, system, inner):
    icon, cover = tmp_path / inner, tmp_path / "cover.png"
    icon.parent.mkdir()
    icon.write_bytes(b"small")
    assert local_media.extract_icon(system, tmp_path, cover) == cover
    with open(icon, "wb") as f:
        f.truncate(16 * 1024 * 1024 + 1)
    assert local_media.extract_icon(system, tmp_path, cover) is None
