"""A file name in a request is looked for in its system's folder and nowhere else."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import media as media_router
from backend.routers import pergame as pergame_router
from backend.services import cover_pipeline, gamemedia, metadata


@pytest.fixture
def client():
    return TestClient(app)      # no `with`: none of this needs the lifespan


def test_the_options_panel_reads_the_game_the_library_names(client, tmp_path, monkeypatch):
    """Read from the backend's own folder, no dump was ever identified."""
    (tmp_path / "Zelda" / "meta").mkdir(parents=True)
    (tmp_path / "Zelda" / "meta" / "meta.xml").write_text(
        '<menu><title_id type="hexBinary" length="8">0005000010143500</title_id></menu>')
    monkeypatch.setattr(pergame_router, "find", lambda _id: {"id": "cemu", "romsPath": str(tmp_path)})
    answer = client.get("/api/pergame/cemu", params={"rom": "Zelda"}).json()
    assert answer["gameId"] == "0005000010143500"


@pytest.mark.parametrize("name", ["/dev/ptmx", "../../../../../../../../dev/ptmx"])
def test_the_options_panel_opens_nothing_outside_the_folder(client, tmp_path, monkeypatch, name):
    """A read of /dev/ptmx never returns: it froze every request, for good."""
    monkeypatch.setattr(pergame_router, "find", lambda _id: {"id": "gamecube", "romsPath": str(tmp_path)})
    monkeypatch.setattr(pergame_router.pergame, "identify", lambda *_: pytest.fail("a device was opened"))
    answer = client.get("/api/pergame/gamecube", params={"rom": name})
    assert answer.status_code == 200 and answer.json()["gameId"] is None


@pytest.mark.parametrize("route", ["media", "covers", "metadata"])
@pytest.mark.parametrize("absolute", [True, False])
def test_a_file_outside_the_folder_is_never_handed_to_the_scraper(tmp_path, monkeypatch, route, absolute):
    """The scraper reads the file it is given and sends its hash to ScreenScraper."""
    roms = tmp_path / "roms"
    roms.mkdir()
    secret = tmp_path / "Private Letter.gba"
    secret.write_bytes(b"x")
    asked = []

    async def resolve(_sid, target, **_kw):
        asked.append(str(target))
    monkeypatch.setattr(gamemedia, "available", lambda: True)
    monkeypatch.setattr(gamemedia, "resolve", resolve)

    async def nothing(*_a, **_kw):
        return None
    monkeypatch.setattr(cover_pipeline, "fetch_cover", nothing)
    monkeypatch.setattr(cover_pipeline, "COVERS_DIR", tmp_path / "covers")
    system = {"id": "mgba", "romsPath": str(roms)}
    name = str(secret) if absolute else "../Private Letter.gba"
    asyncio.run({"media": lambda: _media(monkeypatch, system, name),
                 "covers": lambda: cover_pipeline.resolve(system, name),
                 "metadata": lambda: metadata.resolve(system, name)}[route]())
    assert asked == ["Private Letter.gba"]


def _media(monkeypatch, system, name):
    monkeypatch.setattr(media_router, "find", lambda _id: system)
    return media_router.list_media("mgba", name)
