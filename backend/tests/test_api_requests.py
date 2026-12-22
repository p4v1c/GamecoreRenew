"""What leaves the box for the keyed services, checked against their documentation.

Nobody can run ScreenScraper or TheGamesDB in CI without an account, so a local
server plays the first and a fake transport the second. The backend's own HTTP
code builds every request; the test reads what arrived.

The other half is what a refusal may write: "no such game" is kept for good,
while a refused login, a quota or a closed API says nothing about the game.
"""
import asyncio
import hashlib
import http.client
import http.server
import json
import socket
import sys
import threading
import urllib.parse
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

import httpx
import pytest

from backend.services import metadata, scraper
from backend.services.gamemedia import gamemedia as gm
from backend.services.gamemedia import registry, ss_client

# https://www.screenscraper.fr/webapi2.php, jeuInfos.php, "Paramètres d'entrée".
JEU_INFOS = {"devid", "devpassword", "softname", "output", "ssid", "sspassword", "crc", "md5", "sha1",
             "systemeid", "romtype", "romnom", "romtaille", "serialnum", "gameid"}
# A password holds anything: every one of these characters means something in a URL.
KEYS = {"devid": "dev", "devpassword": "p&ss=w#rd é%+ 'q'", "ssid": "me@home", "sspassword": '"$x?/ ü'}
ENV = {"devid": "SCREENSCRAPER_DEV_ID", "devpassword": "SCREENSCRAPER_DEV_PASSWORD",
       "ssid": "SCREENSCRAPER_USER", "sspassword": "SCREENSCRAPER_PASSWORD"}
ROM = "Pokémon & Co - L'Édition #1 (Europe) (En,Fr).nds"
PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 40
NOT_FOUND = (404, "Erreur : Rom/Iso/Dossier non trouvée !")


def _jeu(query: dict) -> dict:
    def media(kind: str) -> dict:       # the API repeats the account in every media URL
        login = {k: query[k] for k in (*KEYS, "softname")}
        return {"type": kind, "region": "eu", "format": "png",
                "url": "https://api.screenscraper.fr/api2/mediaJeu.php?" + urllib.parse.urlencode(
                    {**login, "systemeid": 15, "jeuid": 7, "media": f"{kind}(eu)"})}
    return {"response": {"jeu": {
        "id": "7", "noms": [{"region": "eu", "text": "Pokémon & Co - L'Édition #1"}],
        "synopsis": [{"langue": "en", "text": "A synopsis."}, {"langue": "fr", "text": "Un résumé."}],
        "systeme": {"id": "15", "text": "Nintendo DS"}, "medias": [media("box-2D"), media("video")]}}}


@pytest.fixture
def screenscraper(monkeypatch, tmp_path):
    """The service on a local port: `.asked` is what arrived, `.answer` what jeuInfos says."""
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            url = urllib.parse.urlsplit(self.path)
            query = dict(urllib.parse.parse_qsl(url.query, keep_blank_values=True, strict_parsing=True))
            page = url.path.rsplit("/", 1)[-1]
            server.asked.append((self.headers["Host"] + url.path, query))
            if page == "systemesListe.php":
                status, body = 200, {"response": {"systemes": [
                    {"id": 15, "noms": {"nom_eu": "Nintendo DS", "nom_retropie": "nds"}, "extensions": "nds"}]}}
            elif page == "jeuInfos.php":
                status, body = server.answer(query)
            else:
                status, body = 200, PNG
            if isinstance(body, dict):
                body = json.dumps(body)
            self.send_response(status)
            self.end_headers()
            self.wfile.write(body if isinstance(body, bytes) else body.encode())

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.asked = []
    server.answer = lambda query: (200, _jeu(query)) if query.get("systemeid") == "15" else NOT_FOUND
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()

    # The socket is the only thing replaced: request line and headers are the real ones.
    def connect(self):
        self.sock = socket.create_connection(server.server_address, 10)
    monkeypatch.setattr(http.client.HTTPSConnection, "connect", connect)
    for name, variable in ENV.items():
        monkeypatch.setenv(variable, KEYS[name])
    monkeypatch.setattr(registry, "_registry", None)
    monkeypatch.setattr(ss_client, "ss_remaining", None)
    monkeypatch.setattr(ss_client, "_ss_threads", None)
    monkeypatch.setattr(ss_client._ss_limiter, "_interval", 0)
    monkeypatch.setattr(ss_client.time, "sleep", lambda seconds: None)
    # LaunchBox is there and does not know the game: only then is a miss kept at all.
    monkeypatch.setattr(gm.gs, "lb_index_ready", lambda: True)
    monkeypatch.setattr(gm, "lb_everything", lambda *args: None)
    before = gm.CACHE_ROOT
    gm.set_cache_root(tmp_path / "cache")
    yield server
    gm.set_cache_root(before)
    server.shutdown()
    server.server_close()


def _rom(tmp_path: Path) -> Path:
    rom = tmp_path / "roms" / "melonds" / ROM
    rom.parent.mkdir(parents=True)
    rom.write_bytes(b"a dump\r\n\x1a" * 100)
    return rom


def test_a_lookup_sends_the_documented_parameters_and_brings_the_game_back(screenscraper, tmp_path):
    rom = _rom(tmp_path)
    game = gm.resolve("melonds", str(rom), only={"box-front"})

    data = rom.read_bytes()
    account = {**KEYS, "softname": gm.gs.SS_SOFTNAME, "output": "json"}
    digests = {"crc": f"{zlib.crc32(data):08X}", "md5": hashlib.md5(data).hexdigest(),
               "sha1": hashlib.sha1(data).hexdigest(), "romtaille": str(len(data))}
    assert screenscraper.asked[0] == ("api.screenscraper.fr/api2/systemesListe.php", account)
    searches = [q for page, q in screenscraper.asked if page == "api.screenscraper.fr/api2/jeuInfos.php"]
    assert searches
    for query in searches:
        assert set(query) <= JEU_INFOS
        assert account.items() <= query.items()
        assert (query["romtype"], query["romnom"]) == ("rom", ROM)      # the name alone, never a path
        assert "systemeid" in query or "crc" in query                   # else: HTTP 400
        assert {k: v.lower() for k, v in query.items() if k in digests}.items() <= \
               {k: v.lower() for k, v in digests.items()}.items()
    assert {"crc", "md5", "sha1", "romtaille"} <= set(searches[0])

    assert game["found"] and game["source"] == "screenscraper"
    assert game["meta"]["title"] == "Pokémon & Co - L'Édition #1"
    assert game["meta"]["description"] == "A synopsis."
    folder = gm.entry_dir("melonds", str(rom))
    assert (folder / game["media"]["box-front"]["file"]).read_bytes() == PNG
    # The video waits, its address on the disk without the account, and gets it back to be fetched.
    assert game["media"]["video"]["deferred"]
    stored = urllib.parse.unquote_plus((folder / gm.MANIFEST).read_text("utf-8"))
    assert not [secret for secret in KEYS.values() if secret in stored and secret != "dev"]
    gm.fetch_media("melonds", str(rom), "video")
    page, query = screenscraper.asked[-1]
    assert page == "api.screenscraper.fr/api2/mediaJeu.php" and query["media"] == "video(eu)"
    assert KEYS.items() <= query.items()


@pytest.mark.parametrize("status, text, kept", [
    (*NOT_FOUND, True),
    (401, "API fermé pour les non membres ou les membres inactifs", False),
    (403, "Erreur de login : Vérifier vos identifiants développeur !", False),
    (423, "API totalement fermé", False),
    (426, "Le logiciel de scrape utilisé a été blacklisté (non conforme / version obsolète)", False),
    (429, "Le nombre de threads autorisé pour le membre est atteint", False),
    (430, "Votre quota de scrape est dépassé pour aujourd'hui !", False),
    (500, "", False),
])
def test_only_no_such_game_is_kept(screenscraper, tmp_path, status, text, kept):
    screenscraper.answer = lambda query: (status, text)
    rom = str(_rom(tmp_path))
    answer = gm.resolve("melonds", rom, only={"box-front"})
    assert (answer["found"], answer["unreachable"]) == (False, not kept)
    assert (gm.load_cached("melonds", rom) is not None) is kept


# ── TheGamesDB, github.com/TheGamesDB/TheGamesDBv2, API/spec.yaml ───────────

SPEC = {"/v1/Games/ByGameName": {"apikey", "name", "fields", "filter[platform]", "include", "page"},
        "/v1/Games/Images": {"apikey", "games_id", "filter[type]", "page"},
        "/v1/Genres": {"apikey"}}
TGDB = {"/v1/Games/ByGameName": {"games": [{"id": 77, "game_title": "Pokémon & Co", "overview": "A synopsis.",
                                            "release_date": "2009-05-22", "platform": 8, "genres": [4]}]},
        "/v1/Games/Images": {"images": {"77": [{"side": "back", "filename": "boxart/back/77-1.jpg"},
                                               {"side": "front", "filename": "boxart/front/77-1.jpg"}]}},
        "/v1/Genres": {"genres": {"4": {"id": 4, "name": "Role-Playing"}}}}


@pytest.fixture
def thegamesdb(monkeypatch):
    asked = []

    async def handle(self, request):
        asked.append(request.url)
        if request.url.host == "cdn.thegamesdb.net":
            return httpx.Response(200, content=PNG)
        if asked[0].params["apikey"] == "refused":
            return httpx.Response(403, json={"code": 403, "status": "Invalid API key was provided."})
        return httpx.Response(200, json={"code": 200, "data": TGDB[request.url.path]})
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", handle)
    monkeypatch.setattr(metadata, "_genres", None)

    def key(value):
        monkeypatch.setattr(metadata, "THEGAMESDB_API_KEY", value)
        monkeypatch.setattr(scraper, "THEGAMESDB_API_KEY", value)
        return asked
    return key


def test_thegamesdb_gets_its_documented_parameters(thegamesdb, tmp_path):
    asked = thegamesdb("k&y")
    game = asyncio.run(metadata._fetch_tgdb(8, "Pokémon & Co"))
    cover = asyncio.run(scraper._fetch_tgdb_cover("Pokémon & Co", "melonds", tmp_path / "cover.png"))

    assert (game["title"], game["description"], game["year"], game["genres"]) == (
        "Pokémon & Co", "A synopsis.", "2009", ["Role-Playing"])
    assert Path(cover).read_bytes() == PNG
    assert str(asked[-1]) == "https://cdn.thegamesdb.net/images/medium/boxart/front/77-1.jpg"
    for url in asked[:-1]:
        assert url.host == "api.thegamesdb.net" and set(url.params) <= SPEC[url.path]
        assert url.params["apikey"] == "k&y"
    searches = [url.params for url in asked if url.path.endswith("ByGameName")]
    assert [(p["name"], p["filter[platform]"]) for p in searches] == [("Pokémon & Co", "8")] * 2
    assert [url.params["games_id"] for url in asked if url.path.endswith("Images")] == ["77"]


def test_a_refused_thegamesdb_key_is_not_an_answer_about_the_game(thegamesdb, tmp_path):
    thegamesdb("refused")
    with pytest.raises(scraper.Unreachable):
        asyncio.run(metadata._fetch_tgdb(8, "Pokémon & Co"))
    with pytest.raises(scraper.Unreachable):
        asyncio.run(scraper._fetch_tgdb_cover("Pokémon & Co", "melonds", tmp_path / "cover.png"))
