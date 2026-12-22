"""A refusal from ScreenScraper costs an hour at most, not every lookup until a restart.

The backend of a console lives for weeks. Three answers used to be kept for its
whole life: a console list that did not load, "slow down", and a spent quota.
"""
import io
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))

import pytest

from backend.services.gamemedia import gamemedia as gm
from backend.services.gamemedia import registry, ss_client


@pytest.fixture
def service(monkeypatch):
    """urlopen answers the scripted (status, body) pairs, in order; returns the script."""
    script = []

    def urlopen(request, timeout=0):
        status, body = script.pop(0)
        raw = io.BytesIO((body if isinstance(body, str) else json.dumps(body)).encode())
        if status != 200:
            raise urllib.error.HTTPError(request.full_url, status, "", {}, raw)
        return raw
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(ss_client, "ss_remaining", None)
    monkeypatch.setattr(ss_client._ss_limiter, "_interval", 0)
    monkeypatch.setattr(ss_client.time, "sleep", lambda seconds: None)
    return script


def test_slow_down_is_waited_for_and_does_not_close_the_day(service):
    """429 is "too many threads, or requests this minute", not the daily quota (430)."""
    service += [(429, ""), (200, {"response": {"jeu": {}}})]
    assert ss_client.ss_request("jeuInfos.php", {}) == {"response": {"jeu": {}}}

    service += [(429, "")] * ss_client.SS_RETRIES
    with pytest.raises(ss_client.ScreenScraperUnreachable):
        ss_client.ss_request("jeuInfos.php", {})
    service += [(200, {"response": {}})]
    assert ss_client.ss_request("jeuInfos.php", {}) == {"response": {}}


@pytest.mark.parametrize("status, text", [
    (430, "Votre quota de scrape est dépassé pour aujourd'hui !"),
    (403, "Erreur de login : Vérifier vos identifiants développeur !"),
    (200, "Erreur de login : Verifier vos identifiants developpeur !"),     # systemesListe.php, as seen
])
def test_a_refusal_about_the_account_is_asked_about_once_an_hour(service, monkeypatch, status, text):
    now = [1_000_000.0]
    monkeypatch.setattr(ss_client.time, "time", lambda: now[0])
    service += [(status, text)]
    for _ in range(3):                  # one request; the others stop before leaving
        with pytest.raises(ss_client.ScreenScraperClosed):
            ss_client.ss_request("jeuInfos.php", {})
    now[0] += 3601
    service += [(200, {"response": {}})]
    assert ss_client.ss_request("jeuInfos.php", {}) == {"response": {}}


def test_a_console_list_that_did_not_load_is_asked_for_again(monkeypatch):
    lists = [[], [{"id": 15, "noms": {"nom_eu": "Nintendo DS"}, "extensions": "nds"}]]
    monkeypatch.setattr(registry, "fetch_systems", lambda: lists.pop(0))
    monkeypatch.setattr(registry, "_registry", None)
    now = [1000.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])

    assert registry.system_candidates("a.nds") == []
    assert registry.system_candidates("a.nds") == []        # not at each call: a refusal takes seconds
    now[0] += 301
    assert registry.system_candidates("a.nds") == [15]
    now[0] += 100_000
    assert registry.system_candidates("a.nds") == [15]      # a real list is kept


def test_a_miss_without_the_console_list_is_not_an_answer_about_the_game(monkeypatch):
    """Only the hash was asked. Kept as "no such game", the name was never tried again."""
    monkeypatch.setattr(registry, "fetch_systems", lambda: [])
    monkeypatch.setattr(registry, "_registry", None)
    monkeypatch.setattr(gm.gs, "ss_credentials", lambda: {"devid": "x"})
    monkeypatch.setattr(gm, "hashes_for", lambda path: {"crc": "1"})
    monkeypatch.setattr(gm, "ss_request", lambda *args: None)
    with pytest.raises(gm.ScreenScraperUnreachable):
        gm.ss_everything({"source": "a.nds", "title": "a", "region": None, "ss_candidates": []},
                         Path("a.nds"), False)
