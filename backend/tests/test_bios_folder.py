"""The dropped folder, end to end: files in, one look, files in their places.

Every BIOS, key and firmware here is made up. A known md5 is a fake's md5 added
to the table for the test.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.services import configgen, paths
from backend.services.bios_folder import identify, intake, place, watch
from backend.services.catalog import appid
from backend.services.errors import ServiceError

KNOWN_PS2 = b"fake ps2 image".ljust(4 << 20, b"\0")
PROD_KEYS = b"header_key = " + b"a" * 64 + b"\nmaster_key_00 = " + b"b" * 32 + b"\n"


def ds_firmware(size: int, console: int = 0xFF) -> bytes:
    return ((b"\0" * 8 + b"MACP").ljust(0x1D, b"\0") + bytes([console])).ljust(size, b"\0")


def zip_of(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return buf.getvalue()


def firmware_pieces(n: int = 40, salt: bytes = b"") -> dict[str, bytes]:
    blobs = [salt + b"nca %d" % i for i in range(n)]
    return {f"{hashlib.sha256(b).hexdigest()[:32]}.nca": b for b in blobs}


@pytest.fixture
def box(tmp_path, monkeypatch):
    """A console with every system on its grid, and an empty folder."""
    before = (paths.GAMECORE_ROOT, paths.GAMECORE_DATA)
    data, home = tmp_path / "data", tmp_path / "home"
    paths.use_roots(before[0], data)
    monkeypatch.setattr(configgen, "HOME", home)
    monkeypatch.setattr(appid, "probe", lambda timeout=60: None)
    monkeypatch.setattr(watch, "process_manager", SimpleNamespace(current_game=None, background_sessions=[]))
    monkeypatch.setattr(watch, "load_catalog", lambda: PACKS)
    watch._chosen.clear()
    monkeypatch.setitem(identify.KNOWN, hashlib.md5(KNOWN_PS2).hexdigest(),
                        {"system": "pcsx2", "size": len(KNOWN_PS2), "names": ["ps2-known.bin"]})
    box = SimpleNamespace(folder=data / "bios", home=home, data=data, live=set(PACKS),
                          app=lambda a: home / ".var/app" / a)
    monkeypatch.setattr(watch, "_live", lambda: box.live)

    def drop(files: dict[str, bytes]) -> dict[str, dict]:
        for name, content in files.items():
            (box.folder / name).parent.mkdir(parents=True, exist_ok=True)
            (box.folder / name).write_bytes(content)
        return look()

    def look() -> dict[str, dict]:
        return {r["file"]: r for r in watch.look(intake.listing(box.folder), box.live)}

    box.drop, box.look = drop, look
    yield box
    paths.use_roots(*before)


def _packs():
    from backend.services.catalog import load_catalog
    catalog = Path(__file__).resolve().parents[2] / "catalog"
    return load_catalog(catalog, Path("/nonexistent"), Path("/nonexistent"))


PACKS = _packs()


# ── recognised by content, filed, original untouched ───────────────────────

def test_each_file_lands_where_its_emulator_reads_it_and_the_original_stays(box):
    ps1 = b"Sony Computer Entertainment Inc".ljust(512 << 10, b"\0")
    rows = box.drop({"a.bin": KNOWN_PS2, "sub/b.rom": ps1, "c.txt": PROD_KEYS,
                     "fw": ds_firmware(256 << 10)})
    assert {r["outcome"] for r in rows.values()} == {"filed"}
    assert (box.app("net.pcsx2.PCSX2") / "config/PCSX2/bios/ps2-known.bin").read_bytes() == KNOWN_PS2
    assert (box.home / ".local/share/duckstation/bios/b.rom").read_bytes() == ps1
    assert (box.app("app.ryujinx.Ryujinx") / "config/Ryujinx/system/prod.keys").read_bytes() == PROD_KEYS
    assert (box.app("net.kuribo64.melonDS") / "config/melonDS/firmware.bin").stat().st_size == 256 << 10
    assert (box.folder / "c.txt").read_bytes() == PROD_KEYS
    assert {r["outcome"] for r in box.look().values()} == {"same"}


def test_a_zip_in_a_zip_is_opened_and_what_is_not_known_is_counted(box):
    inner = zip_of({"keys/whatever": PROD_KEYS})
    rows = watch_rows(box, {"pack.zip": zip_of({"README.txt": b"hi", "x.bin": b"?" * 9, "in.zip": inner})})
    assert [(r["outcome"], r["file"]) for r in rows] == [("filed", "pack.zip"), ("unknown", "pack.zip")]
    assert rows[1]["reason"].startswith("1 other file in it")


def watch_rows(box, files):
    box.drop(files)
    return watch.report()["rows"]


def test_an_arcade_set_is_filed_whole(box):
    naomi = zip_of({"epr-21576h.ic27": b"rom"})
    assert box.drop({"Naomi.zip": naomi})["Naomi.zip"]["outcome"] == "filed"
    assert (box.home / ".config/gamecore-retroarch/system/dc/naomi.zip").read_bytes() == naomi


@pytest.mark.parametrize("name,content,word", [
    ("aes_keys.txt", b"slot0x2CKeyX=" + b"0" * 32, "decrypted"),
    ("libSceFont.sprx", b"\x4f\x15\x3d\x1d" + b"\0" * 64, "recompiled"),
])
def test_what_no_console_needs_is_said_not_called_unknown(box, name, content, word):
    row = box.drop({name: content})[name]
    assert row["outcome"] == "unneeded" and word in row["reason"]


def test_a_dsi_firmware_is_not_taken_for_a_ds_one(box):
    rows = box.drop({"firmware.bin": ds_firmware(128 << 10), "other.bin": ds_firmware(256 << 10, 0x57)})
    for row in rows.values():
        assert row["dest"].endswith("dsi_firmware.bin") and "no DS menu" in row["reason"]


def test_both_us_mega_cd_dumps_are_known():
    for md5 in ("2efd74e3232ff260e371b99f84024f7f", "854b9150240a198070150e4566ae1290"):
        assert identify.KNOWN[md5]["names"] == ["bios_CD_U.bin"]
        assert md5 in PACKS["megacd"].data["bios"]["files"][1]["md5"]


# ── consoles that are not there yet, and old tiles ─────────────────────────

def test_a_file_waits_for_its_console_then_is_filed(box):
    box.live = {"pcsx2"}
    row = box.drop({"k": PROD_KEYS})["k"]
    assert row["outcome"] == "waiting" and row["system_label"] == "Nintendo Switch"
    box.live = {"ryujinx"}          # the old tile reads the same folder
    assert box.look()["k"]["outcome"] == "filed"


# ── what is already in place ───────────────────────────────────────────────

def test_a_different_file_is_kept_until_the_player_says_so(box):
    target = box.app("app.ryujinx.Ryujinx") / "config/Ryujinx/system/prod.keys"
    target.parent.mkdir(parents=True)
    target.write_text("mine")
    assert box.drop({"k": PROD_KEYS})["k"]["outcome"] == "kept"
    assert target.read_text() == "mine"

    watch.use_dropped("k")
    assert box.look()["k"]["outcome"] == "replaced"
    assert target.read_bytes() == PROD_KEYS
    assert [p.read_text() for p in (box.folder / ".replaced").rglob("prod.keys")] == ["mine"]
    with pytest.raises(ServiceError):
        watch.use_dropped("k")


def test_a_verified_dump_replaces_one_that_is_not_never_the_reverse(box):
    target = box.app("net.pcsx2.PCSX2") / "config/PCSX2/bios/ps2-known.bin"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"cut")
    assert box.drop({"a": KNOWN_PS2})["a"]["outcome"] == "replaced"
    other = b"RESET ROMVER".ljust(4 << 20, b"\0")
    assert box.drop({"ps2-known.bin": other})["ps2-known.bin"]["outcome"] == "kept"
    assert target.read_bytes() == KNOWN_PS2


def test_a_firmware_melonds_wrote_into_is_still_in_place(box):
    box.drop({"fw": ds_firmware(256 << 10)})
    placed = box.app("net.kuribo64.melonDS") / "config/melonDS/firmware.bin"
    placed.write_bytes(b"wifi settings" + placed.read_bytes()[13:])
    assert box.look()["fw"]["outcome"] == "same"


def test_the_file_the_player_chose_wins_over_another_dropped_one(box):
    target = box.app("app.ryujinx.Ryujinx") / "config/Ryujinx/system/prod.keys"
    other = PROD_KEYS.replace(b"a" * 64, b"c" * 64)
    rows = box.drop({"a": PROD_KEYS, "b": other})
    assert (rows["a"]["outcome"], rows["b"]["outcome"]) == ("filed", "kept")
    watch.use_dropped("b")
    box.look()
    assert target.read_bytes() == other
    rows = box.look()
    assert (rows["a"]["outcome"], rows["b"]["outcome"]) == ("kept", "same")


def test_two_files_of_one_name_replaced_together_are_both_set_aside(box):
    row = box.drop({"IPL.bin": b"ArtX Inc".ljust(2 << 20, b"\0")})["IPL.bin"]
    usa = Path(row["dest"]).parents[1] / "USA/IPL.bin"
    jap = usa.parents[1] / "JAP/IPL.bin"
    usa.write_bytes(b"my usa"), jap.write_bytes(b"my jap")
    watch._state_file().unlink()
    assert box.look()["IPL.bin"]["outcome"] == "kept"
    watch.use_dropped("IPL.bin")
    box.look()
    assert {p.read_bytes() for p in (box.folder / ".replaced").rglob("IPL.bin")} == {b"my usa", b"my jap"}


def test_a_dsi_nand_in_place_offers_no_choice(box):
    nand = Path(box.drop({"fw": ds_firmware(128 << 10)})["fw"]["dest"]).with_name("dsi_nand.bin")
    nand.write_bytes(b"saves")
    with (box.folder / "nand.bin").open("wb") as f:
        f.truncate(240 << 20)
    row = box.look()["nand.bin"]
    assert row["outcome"] == "unneeded" and "DSiWare" in row["reason"]
    assert nand.read_bytes() == b"saves"


def test_a_list_of_hashes_is_not_taken_for_wii_u_keys(box):
    line = b"0123456789abcdef" * 2 + b"\n"
    rows = box.drop({"dump.md5": line, "game.dkey": line, "keys.txt": line})
    assert {f: r["outcome"] for f, r in rows.items()} == {"game.dkey": "unknown", "keys.txt": "filed"}


# ── untrusted input ────────────────────────────────────────────────────────

def test_an_unsafe_member_reaches_nothing(box, tmp_path):
    rows = watch_rows(box, {"evil.zip": zip_of({"../../evil": PROD_KEYS, "/abs/evil": PROD_KEYS})})
    assert [r["outcome"] for r in rows] == ["unknown"]
    assert not list(tmp_path.rglob("evil"))


def test_an_archive_that_expands_too_much_is_dropped_and_the_others_go_on(box, monkeypatch):
    monkeypatch.setattr(intake, "MAX_EXPANDED", 1000)
    rows = box.drop({"a-bomb.zip": zip_of({"x": b"\0" * 5000}), "k": PROD_KEYS})
    assert "expands" in rows["a-bomb.zip"]["reason"] and rows["k"]["outcome"] == "filed"
    assert not (box.folder / ".work").exists()


def test_a_text_of_empty_lines_does_not_hold_the_look_up():
    began = time.monotonic()
    assert identify._by_text("keys.txt", "\n" * (1 << 20) + "x") is None
    assert time.monotonic() - began < 5


def test_a_zip_with_an_endless_list_of_members_is_not_read(box, monkeypatch):
    monkeypatch.setattr(intake, "MAX_DIRECTORY", 1000)
    row = box.drop({"many.zip": zip_of({f"{n}": b"" for n in range(50)})})["many.zip"]
    assert row["outcome"] == "unknown" and "more than" in row["reason"]


def test_a_full_disk_is_said_and_tried_again(box, monkeypatch):
    monkeypatch.setattr(intake, "FREE_MARGIN", 1 << 60)
    row = box.drop({"k.zip": zip_of({"k": PROD_KEYS})})["k.zip"]
    assert row["outcome"] == "failed" and "free space" in row["reason"]


def test_a_zip_with_a_password_says_so(box):
    locked = bytearray(zip_of({"k": PROD_KEYS}))
    locked[locked.index(b"PK\x01\x02") + 8] |= 1       # the flag, in the list of members
    assert "password" in box.drop({"k.zip": bytes(locked)})["k.zip"]["reason"]


def test_half_an_arcade_set_is_not_filed(box):
    whole = zip_of({"epr-21576h.ic27": b"rom" * 99})
    assert box.drop({"naomi.zip": whole[:-30]})["naomi.zip"]["outcome"] == "unknown"
    assert box.drop({"naomi.zip": whole})["naomi.zip"]["outcome"] == "filed"


def test_a_folder_with_too_many_files_says_so(box, monkeypatch):
    monkeypatch.setattr(intake, "MAX_FILES", 3)
    rows = box.drop({f"{n}": PROD_KEYS for n in range(5)})
    assert "first 3 only" in rows["The bios folder"]["reason"]


def test_links_are_not_followed(box, tmp_path):
    secret = tmp_path / "secret.keys"
    secret.write_bytes(PROD_KEYS)
    box.folder.mkdir(parents=True)
    (box.folder / "link").symlink_to(secret)
    (box.folder / "dir").symlink_to(tmp_path)
    assert box.look() == {}


def test_a_link_where_the_file_goes_is_left_alone(box, tmp_path):
    target = box.app("app.ryujinx.Ryujinx") / "config/Ryujinx/system/prod.keys"
    target.parent.mkdir(parents=True)
    target.symlink_to(tmp_path / "elsewhere")
    assert box.drop({"k": PROD_KEYS})["k"]["outcome"] == "failed"
    assert not (tmp_path / "elsewhere").exists()


def test_a_wrong_folder_does_not_fill_the_tv(box, monkeypatch):
    monkeypatch.setattr(intake, "MAX_UNKNOWN_ROWS", 3)
    rows = box.drop({f"{n}.bin": b"?" for n in range(9)})
    assert len(rows) == 4 and "6 more files" in rows


def test_a_7z_and_a_damaged_zip_say_what_to_do(box):
    rows = box.drop({"a.7z": b"7z\xbc\xaf\x27\x1c" + b"\0" * 32, "b.zip": zip_of({"k": PROD_KEYS})[:-30]})
    assert "zip" in rows["a.7z"]["reason"]
    assert rows["b.zip"]["outcome"] == "unknown"


# ── Switch firmware ────────────────────────────────────────────────────────

def test_a_switch_firmware_is_installed_from_a_zip_or_a_folder(box):
    registered = box.app("app.ryujinx.Ryujinx") / "config/Ryujinx/bis/system/Contents/registered"
    pieces = firmware_pieces()
    assert box.drop({"fw.zip": zip_of(pieces)})["fw.zip"]["outcome"] == "filed"
    assert {p.parent.name: p.read_bytes() for p in registered.glob("*/00")} == pieces

    newer = firmware_pieces(salt=b"newer")
    (box.folder / "fw.zip").unlink()
    row = box.drop({f"new/{n.replace('.nca', '.cnmt.nca')}": b for n, b in newer.items()})["new"]
    assert row["outcome"] == "kept"
    watch.use_dropped("new")
    assert box.look()["new"]["outcome"] == "replaced"
    assert {p.parent.name for p in registered.glob("*/00")} == set(newer)


def test_a_firmware_of_one_folder_per_piece_is_one_firmware(box):
    pieces = {f"fw/{name}/00": data for name, data in firmware_pieces().items()}
    rows = box.drop(pieces)
    assert {f: r["outcome"] for f, r in rows.items()} == {"fw": "filed"}


def test_the_rest_of_a_firmware_filed_too_early_completes_it(box):
    pieces = firmware_pieces(60)
    first = dict(list(pieces.items())[:35])
    assert box.drop({f"fw/{n}": b for n, b in first.items()})["fw"]["outcome"] == "filed"
    assert box.drop({f"fw/{n}": b for n, b in pieces.items()})["fw"]["outcome"] == "replaced"
    assert box.look()["fw"]["outcome"] == "same"


def test_two_dropped_firmwares_are_never_mixed(box):
    registered = box.app("app.ryujinx.Ryujinx") / "config/Ryujinx/bis/system/Contents/registered"
    old, new = firmware_pieces(salt=b"old"), firmware_pieces(salt=b"new")
    rows = box.drop({"a.zip": zip_of(old), "b.ZIP": zip_of(new)})
    assert (rows["a.zip"]["outcome"], rows["b.ZIP"]["outcome"]) == ("filed", "kept")
    assert {p.parent.name for p in registered.glob("*/00")} == set(old)


def test_a_damaged_switch_firmware_and_a_few_ncas_are_not_installed(box):
    pieces = firmware_pieces()
    pieces[next(iter(pieces))] = b"cut"
    rows = box.drop({"fw.zip": zip_of(pieces)})
    assert rows["fw.zip"]["outcome"] == "failed" and "1 of its 40" in rows["fw.zip"]["reason"]
    (box.folder / "fw.zip").unlink()
    assert box.drop({"few.zip": zip_of(firmware_pieces(3))})["few.zip"]["outcome"] == "unknown"


# ── when it looks, and what it says ────────────────────────────────────────

def test_a_copy_still_going_on_is_waited_for_and_nothing_new_is_not_looked_at(box):
    watcher = watch.Watcher()
    watcher.poll()                                      # makes the folder and its README
    assert (box.folder / "README.txt").is_file()
    watcher.poll()
    watcher.news.clear()
    (box.folder / "k").write_bytes(PROD_KEYS[:80])
    watcher.poll()
    (box.folder / "k").write_bytes(PROD_KEYS)
    watcher.poll()
    assert watcher.news == []
    watcher.poll()
    assert watcher.news == [{"filed": [{"label": "Switch console keys", "system": "Nintendo Switch"}],
                             "attention": 0}]
    watcher.poll()
    assert len(watcher.news) == 1

    again = watch.Watcher()                             # a restart: nothing changed
    again.poll(), again.poll()
    assert again.news == []


def test_a_file_that_keeps_failing_is_tried_less_and_less_often(box, monkeypatch):
    now = [10_000.0]
    monkeypatch.setattr(watch.time, "monotonic", lambda: now[0])
    looks = []
    monkeypatch.setattr(watch.place, "place_all",
                        lambda *a: looks.append(now[0]) or [{"file": "f", "outcome": "failed"}])
    watcher = watch.Watcher()
    for _ in range(1000):
        watcher.poll()
        now[0] += 60
    assert 4 < len(looks) < 12
    assert sum(n["attention"] for n in watcher.news) == 1


def test_nothing_happens_while_a_game_is_on(box, monkeypatch):
    monkeypatch.setattr(watch, "process_manager", SimpleNamespace(current_game={"id": 1}, background_sessions=[]))
    watcher = watch.Watcher()
    watcher.poll(), watcher.poll()
    assert not box.folder.exists()


def test_the_news_waits_for_a_screen(box, monkeypatch):
    from backend import ws
    sent, screens = [], []

    async def broadcast(event, data=None):
        sent.append((event, data["attention"]))

    async def sleep(_s):
        if sent:
            raise asyncio.CancelledError
        if len(ticks) > 5:
            screens.append(1)
        ticks.append(1)

    ticks: list[int] = []
    monkeypatch.setattr(ws, "broadcast", broadcast)
    monkeypatch.setattr(ws, "has_clients", lambda: bool(screens))
    monkeypatch.setattr(watch.asyncio, "sleep", sleep)
    box.folder.mkdir(parents=True)
    (box.folder / "what.bin").write_bytes(b"?" * 99)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(watch.run())
    assert sent == [("bios:filed", 1)]


def test_a_console_waits_while_its_firmware_goes_in(box, monkeypatch):
    monkeypatch.setattr(watch, "_installing", "switch")
    assert "firmware" in watch.launch_blocker("switch")
    assert "firmware" in watch.launch_blocker("ryujinx")
    assert watch.launch_blocker("pcsx2") == ""


def test_an_install_cut_short_is_done_again(box, monkeypatch):
    seen = []
    hook = SimpleNamespace(install_firmware=lambda files, home, replace: (seen.append(replace), ("filed", ""))[1])
    monkeypatch.setattr(place.configgen, "load_generator", lambda pack: hook)
    watch._state_file().parent.mkdir(parents=True, exist_ok=True)
    watch._state_file().write_text(json.dumps({"installing": "rpcs3"}))
    box.drop({"PS3UPDAT.PUP": b"SCEUF" + b"\0" * 100})
    box.look()
    assert seen == [True, False]

    # An error later in the same run is not a cut install: the owner's firmware is safe.
    monkeypatch.setattr(watch.place, "place_all", _raise_after(place.place_all))
    with pytest.raises(OSError):
        box.look()
    monkeypatch.undo()
    assert watch._interrupted(watch._load()) == ""


def test_a_power_cut_after_a_firmware_was_kept_does_not_replace_it(box, monkeypatch):
    hook = SimpleNamespace(install_firmware=lambda files, home, replace: ("kept", ""))
    monkeypatch.setattr(place.configgen, "load_generator", lambda pack: hook)
    marks = []
    monkeypatch.setattr(place, "_place_file", lambda *a: marks.append(watch._load()["installing"]) or
                        {"outcome": "same", "reason": "", "dest": ""})
    box.drop({"PS3UPDAT.PUP": b"SCEUF" + b"\0" * 100, "k": PROD_KEYS})
    assert marks == [""]


def _raise_after(place_all):
    def wrapped(*args):
        place_all(*args)
        raise OSError("disk full")
    return wrapped


def test_a_game_started_during_the_look_puts_the_install_off(box, monkeypatch):
    box.folder.mkdir(parents=True)
    (box.folder / "fw.zip").write_bytes(zip_of(firmware_pieces()))
    real, manager = intake.recognise, watch.process_manager
    monkeypatch.setattr(intake, "recognise", lambda *a: (setattr(manager, "current_game", {"id": 1}), real(*a))[1])
    watcher = watch.Watcher()
    watcher.poll(), watcher.poll()
    assert watcher.news == [] and not list(box.home.rglob("registered"))
    manager.current_game = None
    monkeypatch.setattr(intake, "recognise", real)
    watcher.poll()
    assert watcher.news[0]["filed"]


def test_a_broken_state_file_costs_one_more_look(box):
    box.drop({"k": PROD_KEYS})
    watch._state_file().write_text("{")
    assert box.look()["k"]["outcome"] == "same"
    assert os.stat(box.folder / "k").st_size == len(PROD_KEYS)
