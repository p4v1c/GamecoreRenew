"""Captive portal detection and the demo flow (services/captive_portal.py).

No real network: conftest replaces `captive_portal._fetch`; tests that need an
answer patch it again.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.routers.settings import wifi
from backend.services import captive_portal as cp


@pytest.fixture
def client():
    cp._sim = None
    yield TestClient(app)
    cp._sim = None


@pytest.mark.parametrize("status,location,expected", [
    (204, None, ("online", "")),
    (302, "https://login.hotel.example/?r=1", ("portal", "https://login.hotel.example/?r=1")),
    (302, "/login", ("portal", "http://connectivitycheck.gstatic.com/login")),   # relative Location
    (200, None, ("portal", cp.PROBE_URL)),            # portal serving its page in place
    (302, None, ("portal", cp.PROBE_URL)),            # redirect without a target
])
def test_classify(status, location, expected):
    assert cp.classify(status, location) == expected


def test_no_network_is_offline_not_a_portal(client):
    assert client.get("/api/settings/wifi/portal").json() == {"state": "offline", "url": ""}


def test_a_redirecting_network_reports_its_sign_in_page(client, monkeypatch):
    async def hotel():
        return 302, "http://wifi.hotel.example/login"
    monkeypatch.setattr(cp, "_fetch", hotel)
    assert client.get("/api/settings/wifi/portal").json() == \
        {"state": "portal", "url": "http://wifi.hotel.example/login"}


def test_the_demo_portal_flow_end_to_end(client, monkeypatch):
    sent = []

    async def fake_broadcast(event, data=None):
        sent.append((event, data))
    monkeypatch.setattr("backend.ws.broadcast", fake_broadcast)

    assert client.get("/api/settings/wifi/portal/demo").status_code == 404   # no demo running
    r = client.post("/api/settings/wifi/portal/simulate").json()
    assert r["state"] == "portal" and r["url"].endswith(cp.DEMO_PATH)
    assert sent and sent[0][0] == "wifi:portal"

    page = client.get("/api/settings/wifi/portal/demo")
    assert page.status_code == 200 and f'action="{cp.DEMO_PATH}"' in page.text
    assert client.post("/api/settings/wifi/portal/demo").status_code == 200   # "Accept"
    assert client.get("/api/settings/wifi/portal").json()["state"] == "online"
    assert client.get("/api/settings/wifi/portal/demo").status_code == 404


ELECTRON = "electron/node_modules/electron/dist/electron"
BROWSER = "electron/browser"


@pytest.fixture
def gamecore_root(tmp_path, monkeypatch):
    """An install holding GameCore's own browser — and NO Browser app tile."""
    (tmp_path / ELECTRON).parent.mkdir(parents=True)
    (tmp_path / ELECTRON).write_text("")
    (tmp_path / BROWSER).mkdir(parents=True)
    (tmp_path / BROWSER / "main.js").write_text("")
    monkeypatch.setattr(wifi.paths, "GAMECORE_ROOT", tmp_path)
    return tmp_path


def test_open_uses_gamecores_own_browser_not_the_app_pack(client, monkeypatch, gamecore_root):
    """Getting online is a core feature: it must not need the optional Browser app."""
    cp.simulate()
    launched = {}

    async def fake_launch(system, system_id, rom_path, game_key):
        launched.update(system=system, system_id=system_id, rom_path=rom_path)
        return {"ok": True}
    monkeypatch.setattr(wifi.launch_service, "launch", fake_launch)

    assert client.post("/api/settings/wifi/portal/open").json()["ok"] is True
    s = launched["system"]
    assert s["path"] == str(gamecore_root / ELECTRON)
    assert s["args"].startswith(str(gamecore_root / BROWSER) + " ")
    assert cp.DEMO_PATH in s["args"] and "--portal-check=http://127.0.0.1:" in s["args"]
    assert "catalog" not in s["path"] + s["args"]
    assert launched["system_id"] == wifi.PORTAL_ID and launched["rom_path"] == ""


def test_open_refuses_clearly_when_the_core_browser_is_missing(client, monkeypatch, tmp_path):
    cp.simulate()
    monkeypatch.setattr(wifi.paths, "GAMECORE_ROOT", tmp_path)
    r = client.post("/api/settings/wifi/portal/open")
    assert r.status_code == 424 and "Update GameCore" in r.json()["detail"]


def test_open_does_nothing_when_already_online(client, monkeypatch):
    async def online():
        return 204, None
    monkeypatch.setattr(cp, "_fetch", online)
    assert client.post("/api/settings/wifi/portal/open").json() == {"ok": False, "state": "online"}


def test_a_page_on_another_site_cannot_trigger_the_portal(client):
    r = client.post("/api/settings/wifi/portal/open", headers={"Origin": "https://evil.example", "Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403
