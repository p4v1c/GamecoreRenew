"""A box with no ScreenScraper account finds its games in the LaunchBox index.

Measured with 85 file names on such a box: 23 had no title and no synopsis. The
index was asked for the platform "xenia" or "pcengine", which LaunchBox does not
have, a Mega Drive `.md` was refused as a note, and `mslug.zip` names no game.
"""
import sqlite3
import zipfile

import pytest

from backend.services.catalog import load_catalog
from backend.services.gamemedia import common, gamemedia as gm, helpers, lb_index

EMULATORS = [p for p in load_catalog().values() if p.data["kind"] == "emulator"]

METADATA = """<LaunchBox>
<Game><DatabaseID>1</DatabaseID><Name>Halo 3</Name><Platform>Microsoft Xbox 360</Platform></Game>
<Game><DatabaseID>2</DatabaseID><Name>Call of Duty 3</Name><Platform>Sony Playstation 2</Platform></Game>
<Game><DatabaseID>3</DatabaseID><Name>Call of Duty 3</Name><Platform>Microsoft Xbox 360</Platform></Game>
<Game><DatabaseID>4</DatabaseID><Name>Metal Slug: Super Vehicle-001</Name><Platform>Arcade</Platform></Game>
<Game><DatabaseID>5</DatabaseID><Name>Metal Slug</Name><Platform>Sega Saturn</Platform></Game>
<Game><DatabaseID>6</DatabaseID><Name>Ikaruga</Name><Platform>Arcade</Platform></Game>
<Game><DatabaseID>7</DatabaseID><Name>Ikaruga</Name><Platform>Sega Naomi</Platform></Game>
<Game><DatabaseID>8</DatabaseID><Name>Gunstar Heroes</Name><Platform>Sega Genesis</Platform></Game>
<Game><DatabaseID>9</DatabaseID><Name>Marvel vs. Capcom 2</Name><Platform>Sega Naomi</Platform></Game>
<GameAlternateName><DatabaseID>9</DatabaseID>
  <AlternateName>Marvel Vs. Capcom 2: New Age of Heroes</AlternateName></GameAlternateName>
</LaunchBox>"""
MAME = """<LaunchBox>
<MameFile><FileName>mslug</FileName><Name>Metal Slug - Super Vehicle-001</Name></MameFile>
<MameFile><FileName>ikaruga</FileName><Name>Ikaruga</Name></MameFile>
<MameFile><FileName>mvsc2</FileName><Name>Marvel Vs. Capcom 2: New Age of Heroes</Name></MameFile>
</LaunchBox>"""


def build(folder, monkeypatch, members):
    def download(_url, dest, _label):
        with zipfile.ZipFile(dest, "w") as z:
            for name, text in members.items():
                z.writestr(name, text)
    monkeypatch.setattr(common, "CACHE_DIR", folder)
    monkeypatch.setattr(common, "DB_PATH", folder / "launchbox.sqlite")
    monkeypatch.setattr(lb_index, "_download", download)
    lb_index.build_index()


@pytest.fixture
def index(tmp_path, monkeypatch):
    build(tmp_path, monkeypatch, {"Metadata.xml": METADATA, "Mame.xml": MAME})
    monkeypatch.setattr(gm.gs, "ss_credentials", lambda: None)
    monkeypatch.setattr(gm, "detect_system", lambda *a: (None, {}))
    monkeypatch.setattr(gm, "system_candidates", lambda *a: [])
    monkeypatch.setattr(gm.paths, "CACHE_ROOT", tmp_path / "media")


@pytest.mark.parametrize("system, name, title, platform", [
    ("xenia", "Halo 3 (USA).iso", "Halo 3", "Microsoft Xbox 360"),
    # `.iso` alone says PlayStation 2: the wrong game, found without a doubt.
    ("xenia", "Call of Duty 3 (USA).iso", "Call of Duty 3", "Microsoft Xbox 360"),
    ("megadrive", "Gunstar Heroes (USA).md", "Gunstar Heroes", "Sega Genesis"),
    ("mame", "mslug.zip", "Metal Slug: Super Vehicle-001", "Arcade"),
    ("mame", "ikaruga.zip", "Ikaruga", "Arcade"),
    ("naomi", "ikaruga.zip", "Ikaruga", "Sega Naomi"),
    ("naomi", "mvsc2.zip", "Marvel vs. Capcom 2", "Sega Naomi"),
])
def test_a_game_is_found_on_its_own_console(index, system, name, title, platform):
    found = gm.resolve(system, name, only=set())
    assert found.get("found"), found.get("notes")
    assert (found["meta"]["title"], found["meta"]["platform"]) == (title, platform)


@pytest.mark.parametrize("system", ["mame", "naomi"])
def test_an_arcade_set_nobody_lists_gets_no_other_game(index, system):
    """`ikarugb` is a file name, not a title spelt nearly right."""
    assert not gm.resolve(system, "ikarugb.zip", only=set()).get("found")


def test_a_dump_without_the_arcade_list_still_gives_an_index(tmp_path, monkeypatch):
    build(tmp_path, monkeypatch, {"Metadata.xml": METADATA})
    db = sqlite3.connect(tmp_path / "launchbox.sqlite")
    assert db.execute("SELECT count(*) FROM games").fetchone() == (9,)


@pytest.mark.parametrize("pack", EMULATORS, ids=lambda p: p.id)
def test_every_emulator_names_its_launchbox_platform(pack):
    assert (pack.data.get("scraper") or {}).get("launchbox"), (
        f"{pack.id}: without scraper.launchbox the index is asked for a platform "
        f"called {pack.id!r}, and no game of this console is ever found")


@pytest.mark.parametrize("pack", EMULATORS, ids=lambda p: p.id)
def test_no_console_has_its_games_taken_for_notes(pack):
    refused = {glob: why for glob in pack.data["roms"].get("extensions") or []
               if (why := helpers.looks_like_game(glob.replace("*", "Some Game")))}
    assert refused == {}
    assert helpers.looks_like_game("README.md")
