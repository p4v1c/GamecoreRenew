"""A file name in a request is looked for in its system's folder and nowhere else."""
import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.routers import pergame as pergame_router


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
