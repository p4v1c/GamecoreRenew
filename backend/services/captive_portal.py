"""Captive portals — the hotel / train / Wifirst sign-in page.

Joined, but not online: the network answers every plain-HTTP request with its
own login page until somebody accepts its terms. A phone notices and opens that
page by itself; this is the box doing the same, with the gamepad browser
(catalog/browser) as the window.

Detection is the one every OS uses: ask for a URL known to answer `204 No
Content` and look at what comes back.

    204                  online
    a redirect           portal — the Location is its sign-in page
    anything else        portal — it is serving its page in place of ours
    no answer at all     offline (no portal to show; not this module's problem)

Plain HTTP on purpose: a portal can rewrite HTTP, it cannot forge TLS, so an
HTTPS probe just fails behind one and says nothing. Google's endpoint because
portals are built to be detected by Android: they whitelist or intercept it
correctly where an obscure URL gets mangled.

`simulate()` exists because nobody can test this at home: it makes the next
probe report a portal whose sign-in page the backend serves itself (`DEMO_*`),
and accepting it there makes the box "online" again — the whole flow, on a real
box, with no hotel.
"""
from __future__ import annotations

import logging
from urllib.parse import urljoin

import httpx

from ..config import BACKEND_PORT

log = logging.getLogger(__name__)

PROBE_URL = "http://connectivitycheck.gstatic.com/generate_204"
PROBE_TIMEOUT = 5.0
DEMO_PATH = "/api/settings/wifi/portal/demo"
STATE_PATH = "/api/settings/wifi/portal"

# None | "pending" (demo portal up) | "done" (accepted, next probe is online).
_sim: str | None = None


def simulate() -> None:
    global _sim
    _sim = "pending"


def accept_demo() -> bool:
    """The demo portal's "Accept" button. False when no demo is running."""
    global _sim
    if _sim != "pending":
        return False
    _sim = "done"
    return True


def demo_active() -> bool:
    return _sim == "pending"


def local_url(path: str) -> str:
    return f"http://127.0.0.1:{BACKEND_PORT}{path}"


def classify(status: int, location: str | None) -> tuple[str, str]:
    """(state, portal_url) from the probe's answer. Pure, so it is tested alone."""
    if status == 204:
        return "online", ""
    if 300 <= status < 400 and location:
        return "portal", urljoin(PROBE_URL, location)
    return "portal", PROBE_URL


async def _fetch() -> tuple[int, str | None]:
    """The one network call — replaced under test (see tests/conftest.py)."""
    async with httpx.AsyncClient(follow_redirects=False, timeout=PROBE_TIMEOUT) as c:
        r = await c.get(PROBE_URL)
    return r.status_code, r.headers.get("location")


async def probe() -> dict:
    """{"state": "online"|"portal"|"offline", "url": portal page or ""}."""
    global _sim
    if _sim == "pending":
        return {"state": "portal", "url": local_url(DEMO_PATH)}
    if _sim == "done":
        _sim = None
        return {"state": "online", "url": ""}
    try:
        status, location = await _fetch()
    except httpx.HTTPError as e:
        log.info("captive portal: probe failed (%s) — offline", e.__class__.__name__)
        return {"state": "offline", "url": ""}
    state, url = classify(status, location)
    if state == "portal":
        log.info("captive portal: detected, sign-in page %s", url)
    return {"state": state, "url": url}


async def announce_if_portal(ssid: str = "") -> dict:
    """Probe, and tell the interface when a portal stands in the way."""
    from .. import ws
    result = await probe()
    if result["state"] == "portal":
        await ws.broadcast("wifi:portal", {"ssid": ssid, "url": result["url"]})
    return result


DEMO_PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8">
<title>Wi-Fi — Connexion requise</title>
<style>
 body{margin:0;min-height:100vh;display:grid;place-items:center;background:#eef2f7;font:18px/1.5 system-ui,sans-serif;color:#1d2533}
 main{background:#fff;padding:40px 44px;border-radius:18px;box-shadow:0 20px 50px #0002;width:min(520px,90vw)}
 h1{margin:0 0 6px;font-size:28px} p{color:#5b6576;margin:0 0 22px}
 input[type=email]{width:100%;box-sizing:border-box;font:inherit;padding:12px 14px;border:1px solid #c6cfdc;border-radius:10px;margin-bottom:14px}
 label{display:flex;gap:10px;align-items:center;margin-bottom:22px}
 button{width:100%;font:inherit;font-weight:600;padding:14px;border:0;border-radius:10px;background:#2563eb;color:#fff}
</style></head><body><main>
<h1>Bienvenue sur le Wi-Fi</h1>
<p>Portail de démonstration GameCore — identique à celui d'un hôtel ou d'un train.</p>
<form method="post" action="{action}">
 <input type="email" name="email" placeholder="Adresse e-mail">
 <label><input type="checkbox" name="cgu" checked> J'accepte les conditions d'utilisation</label>
 <button type="submit">Se connecter à Internet</button>
</form></main></body></html>"""

DEMO_DONE = """<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Connecté</title>
<style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#eef2f7;font:24px system-ui,sans-serif;color:#1d2533}</style>
</head><body><main>Vous êtes connecté à Internet ✓</main></body></html>"""
