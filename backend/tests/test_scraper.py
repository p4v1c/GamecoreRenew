"""Covers by name: which addresses are asked, and with which name."""
import asyncio
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

import httpx
import pytest

from backend.services import scraper

PNG = b"\x89PNG\r\n\x1a\n" + b"pixels" * 20
RAW = "https://raw.githubusercontent.com/libretro-thumbnails/Nintendo_-_Nintendo_DS/master/Named_Boxarts/"
TREE = "https://api.github.com/repos/libretro-thumbnails/Nintendo_-_Nintendo_DS/git/trees/master:Named_Boxarts"


@pytest.fixture
def web(monkeypatch):
    """`pages` maps an address to its answer, anything else is a 404; `asked` lists the requests."""
    pages, asked = {}, []

    async def handle(self, request):
        asked.append(str(request.url))
        await asyncio.sleep(0)          # as on a network, the other covers go on meanwhile
        return pages.get(str(request.url)) or httpx.Response(404, json={"message": "Not Found"})
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
    monkeypatch.setattr(scraper, "_INDEX_CACHE", {})
    monkeypatch.setitem(scraper.PLATFORM_MAP, "melonds", ["Nintendo - Nintendo DS"])
    monkeypatch.setattr(scraper, "THEGAMESDB_API_KEY", "")
    return pages, asked


def _cover(tmp_path, name="Mario & Luigi (France).nds"):
    return asyncio.run(scraper.fetch_cover(name, "melonds", dest=tmp_path / "cover.png"))


def test_a_libretro_cover_comes_from_the_repository_of_its_console(web, tmp_path):
    """The list gives the real name: another region, and libretro's `_` for `&`."""
    pages, asked = web
    pages[TREE] = httpx.Response(200, json={"tree": [{"path": "Mario _ Luigi (Europe).png"}, {"path": "README.md"}]})
    pages[RAW + "Mario%20_%20Luigi%20%28Europe%29.png"] = httpx.Response(200, content=PNG)
    assert Path(_cover(tmp_path)).read_bytes() == PNG
    assert asked[0] == RAW + "Mario%20%26%20Luigi%20%28France%29.png"       # its own name first


def _full(*_args):
    raise OSError(28, "No space left on device")


def test_a_drive_that_fills_up_leaves_no_half_picture(web, tmp_path, monkeypatch):
    """A cover that is there is served for good, broken or not."""
    pages, _ = web
    pages[RAW + "Game.png"] = httpx.Response(200, content=PNG)
    with monkeypatch.context() as m:
        m.setattr("os.fsync", _full)
        with pytest.raises(OSError):
            _cover(tmp_path, "Game.nds")
    assert list(tmp_path.iterdir()) == []
    assert Path(_cover(tmp_path, "Game.nds")).read_bytes() == PNG


def test_a_cover_asked_twice_at_once_answers_both(web, tmp_path, monkeypatch):
    """The grid and the prefetch ask for a new game together. Both wrote the same
    file, and one of the two got no picture."""
    from io import BytesIO
    from PIL import Image
    from backend.services import cover_pipeline
    pages, asked = web
    picture = BytesIO()
    Image.effect_noise((300, 300), 40).convert("RGB").save(picture, "PNG")
    monkeypatch.setattr(cover_pipeline, "COVERS_DIR", tmp_path)
    system = {"id": "melonds", "romsPath": ""}

    async def together(name):
        return await asyncio.gather(*(cover_pipeline.resolve(system, name) for _ in range(3)))
    for i in range(5):
        pages[RAW + f"Game{i}.png"] = httpx.Response(200, content=picture.getvalue())
        for cover in asyncio.run(together(f"Game{i}.nds")):
            assert cover and cover.is_file()
    assert len(asked) == 5, "one request is enough"


def test_a_game_never_gets_the_box_of_its_sequel(web, tmp_path):
    """Its name without a region begins both, and the sequel's is the shorter one."""
    pages, _ = web
    pages[TREE] = httpx.Response(200, json={"tree": [
        {"path": "Sonic The Hedgehog 3 (USA).png"}, {"path": "Sonic The Hedgehog (USA, Europe).png"}]})
    pages[RAW + "Sonic%20The%20Hedgehog%203%20%28USA%29.png"] = httpx.Response(200, content=b"the sequel")
    pages[RAW + "Sonic%20The%20Hedgehog%20%28USA%2C%20Europe%29.png"] = httpx.Response(200, content=PNG)
    assert Path(_cover(tmp_path, "Sonic the Hedgehog.nds")).read_bytes() == PNG


def test_a_link_in_the_repository_is_followed(web, tmp_path):
    """GitHub serves a link as the name of the other file: that text was no picture."""
    pages, _ = web
    pages[RAW + "Game%20%28USA%29.png"] = httpx.Response(200, content=b"Game (World).png")
    pages[RAW + "Game%20%28World%29.png"] = httpx.Response(200, content=PNG)
    assert Path(_cover(tmp_path, "Game (USA).nds")).read_bytes() == PNG


def test_a_console_libretro_does_not_have_costs_one_listing(web, tmp_path):
    _, asked = web
    assert _cover(tmp_path) is None and _cover(tmp_path, "Other.nds") is None
    assert asked.count(TREE) == 1       # GitHub allows 60 of these an hour


def test_a_screen_of_covers_costs_one_listing(web, tmp_path):
    """The grid asks for six at once; each fetched the same list, and ten consoles
    spent the hour. A refusal is not asked again by the five that wait."""
    pages, asked = web

    async def screen():
        await asyncio.gather(*(scraper.fetch_cover(f"Game {n}.nds", "melonds", dest=tmp_path / f"{n}.png")
                               for n in range(6)), return_exceptions=True)
    asyncio.run(screen())
    assert asked.count(TREE) == 1
    scraper._INDEX_CACHE.clear()
    pages[TREE] = httpx.Response(403, json={"message": "API rate limit exceeded"})
    asyncio.run(screen())
    assert asked.count(TREE) == 2


def test_thegamesdb_is_asked_for_the_title_without_its_tags(web, tmp_path, monkeypatch):
    """The server looks for the name inside its titles, and none holds "(France)"."""
    _, asked = web
    monkeypatch.setattr(scraper, "THEGAMESDB_API_KEY", "key")
    monkeypatch.setitem(scraper.TGDB_PLATFORM_MAP, "melonds", 8)
    with pytest.raises(scraper.Unreachable):        # the 404 above: no answer about the game
        _cover(tmp_path)
    assert httpx.URL(asked[-1]).params["name"] == "Mario & Luigi"
