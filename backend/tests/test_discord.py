"""Discord over a game: what is suspended, what comes back, and what survives.

The process on the other end of the pipes is real, a few lines of Python in
Electron's place, because the pipes are the part that can go wrong. The windows
and the emulators are not.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.services import discord, launch, rest_mode   # noqa: E402
from backend.services import process_manager as pm   # noqa: E402
from backend.services import standby                 # noqa: E402
from backend.services.errors import ServiceError     # noqa: E402
# The real process_manager with recorded signals, and a session on it.
from backend.tests.test_guide_gesture import _resident, manager  # noqa: E402,F401

# Writes down every order it is given, and says what Electron would.
WINDOW = """
import pathlib, sys
orders = pathlib.Path(__file__).with_name("orders")
say = lambda text: print(text, flush=True)
say("[4242:ERROR:gpu_process_host.cc] Chromium prints here too")
for line in sys.stdin:
    with orders.open("a") as f:
        f.write(line)
    if line.strip() == "show":
        SHOW
"""
OPENS = 'say("gamecore-discord: shown")'


class Box:
    """Discord switched on, with `WINDOW` in Electron's place."""

    def __init__(self, folder: Path, broadcast: AsyncMock):
        self.folder, self._broadcast = folder, broadcast

    def window(self, on_show: str) -> None:
        (self.folder / "window.py").write_text(WINDOW.replace("SHOW", on_show))

    @property
    def orders(self) -> list[str]:
        path = self.folder / "orders"
        return path.read_text().split() if path.exists() else []

    @property
    def announced(self) -> list[bool]:
        """`open`, each time the interface was told."""
        return [c.args[1]["open"] for c in self._broadcast.await_args_list
                if c.args[0] == "discord:state"]

    def run(self, scenario) -> None:
        async def body():
            discord._lock = asyncio.Lock()          # one per loop
            try:
                await scenario()
            finally:
                await discord._quit()
        asyncio.run(body())

    async def until(self, condition, what: str) -> None:
        deadline = time.monotonic() + 10
        while not condition():
            assert time.monotonic() < deadline, f"never happened: {what}"
            await asyncio.sleep(0.01)


@pytest.fixture
def box(tmp_path, monkeypatch, manager):
    broadcast = AsyncMock()
    monkeypatch.setattr(discord.ws, "broadcast", broadcast)
    monkeypatch.setattr(discord.window_focus, "raise_class", AsyncMock(return_value=True))
    monkeypatch.setattr(discord, "CONFIG_FILE", tmp_path / "config" / "discord.json")
    for name, value in (("_open", False), ("_paused", None), ("_proc", None),
                        ("_settled", asyncio.Event())):
        monkeypatch.setattr(discord, name, value)

    async def env():
        return dict(os.environ)
    monkeypatch.setattr(discord, "display_env", env)
    monkeypatch.setattr(discord.paths, "browser_app",
                        lambda: (Path(sys.executable), tmp_path / "window.py"))
    b = Box(tmp_path, broadcast)
    b.window(OPENS)
    discord._save(enabled=True)
    return b


# ── over a game, and back ────────────────────────────────────────────────────

def test_the_game_is_suspended_under_it_and_comes_back(box, manager):
    game = _resident(manager, game_key="zelda.iso", system_id="dolphin")

    async def scenario():
        await discord.toggle()
        assert discord.is_open() and game.state == "background"
        await discord.toggle()
        assert not discord.is_open() and game.state == "foreground"

    box.run(scenario)
    assert box.orders == ["show", "hide"]
    assert box.announced == [True, False]


def test_the_interface_lets_go_of_the_pad_before_the_game_stops_covering_it(box, manager):
    game = _resident(manager, game_key="zelda.iso", system_id="dolphin")
    seen = []

    async def broadcast(event, data=None):
        seen.append((event, game.state))
    box._broadcast.side_effect = broadcast

    box.run(discord.show)
    assert seen[0] == ("discord:state", "foreground")


def test_a_call_outlives_the_trip_back_to_the_game(box, manager):
    """The whole reason Discord is not a session: those are frozen when they
    leave the screen."""
    _resident(manager, game_key="zelda.iso", system_id="dolphin")

    async def scenario():
        await discord.show()
        first = discord._proc
        await discord.hide()
        assert first.returncode is None
        await discord.show()
        assert discord._proc is first

    box.run(scenario)


def test_only_the_game_that_was_under_it_comes_back(box, manager):
    """YouTube was suspended last, and by the player. Closing Discord is not a
    request to watch it."""
    game = _resident(manager, game_key="zelda.iso", system_id="dolphin", pid=11)

    async def scenario():
        await discord.show()
        app = _resident(manager, game_key="youtube", system_id="youtube",
                        state="background", pid=22)
        await discord.hide()
        assert game.state == "foreground" and app.state == "background"

    box.run(scenario)


def test_the_window_asking_to_close_leaves_the_game_suspended(box, manager):
    """Start+Select in Discord, seen by its own page: the same way out as in a
    game, so it ends in the same place."""
    game = _resident(manager, game_key="zelda.iso", system_id="dolphin")
    box.window(OPENS + '; say("gamecore-discord: close")')

    async def scenario():
        await discord.show()
        await box.until(lambda: not discord.is_open(), "Discord closing")
        assert game.state == "background"

    box.run(scenario)


def test_a_game_that_ended_underneath_does_not_break_closing(box, manager):
    _resident(manager, game_key="zelda.iso", system_id="dolphin")

    async def scenario():
        await discord.show()
        manager._sessions.clear()
        await discord.hide()

    box.run(scenario)
    assert box.announced[-1] is False


# ── when it goes wrong, the player gets the screen back ──────────────────────

def test_a_crash_gives_the_game_back(box, manager):
    game = _resident(manager, game_key="zelda.iso", system_id="dolphin")

    async def scenario():
        await discord.show()
        discord._proc.kill()
        await box.until(lambda: not discord.is_open(), "the crash being noticed")
        assert game.state == "foreground"

    box.run(scenario)


def test_a_window_that_never_comes_gives_the_game_back(box, manager, monkeypatch):
    """Without the deadline the interface ignores the pad for good. The process
    goes too: stuck once, it would freeze the game again at the next opening."""
    game = _resident(manager, game_key="zelda.iso", system_id="dolphin")
    monkeypatch.setattr(discord, "SHOW_WAIT_S", 0.05)
    box.window("pass")

    async def scenario():
        with pytest.raises(ServiceError) as refused:
            await discord.show()
        assert refused.value.status == 503
        assert game.state == "foreground" and not discord.is_open()

        monkeypatch.setattr(discord, "SHOW_WAIT_S", 10)
        box.window(OPENS)
        assert (await discord.show())["open"] is True

    box.run(scenario)


def test_a_process_that_dies_before_its_window_is_an_error(box, manager):
    """Settings waits for this answer to say why nothing opened."""
    game = _resident(manager, game_key="zelda.iso", system_id="dolphin")
    box.window("sys.exit(1)")

    async def scenario():
        with pytest.raises(ServiceError) as refused:
            await discord.show()
        assert refused.value.status == 503

    box.run(scenario)
    assert game.state == "foreground" and not discord.is_open()


def test_a_full_disk_does_not_stop_it_from_listening(box, monkeypatch):
    """The loop that saves the sign-in also hears the way out, and a crash."""
    box.window(OPENS + '; say("gamecore-discord: account in"); say("gamecore-discord: close")')
    monkeypatch.setattr(discord, "_save", Mock(side_effect=OSError("No space left on device")))

    async def scenario():
        await discord.show()
        await box.until(lambda: not discord.is_open(), "the request to close")

    box.run(scenario)


def test_an_install_without_the_browser_says_so_and_gives_the_game_back(box, manager,
                                                                        monkeypatch):
    game = _resident(manager, game_key="zelda.iso", system_id="dolphin")
    monkeypatch.setattr(discord.paths, "browser_app",
                        Mock(side_effect=ServiceError(424, "Update GameCore.")))

    async def scenario():
        with pytest.raises(ServiceError) as refused:
            await discord.show()
        assert refused.value.status == 424

    box.run(scenario)
    assert game.state == "foreground"
    assert box.announced == [True, False]


def test_holding_the_button_again_cancels_a_slow_start(box, manager):
    box.window("pass")

    async def scenario():
        opening = asyncio.create_task(discord.show())
        await box.until(lambda: "show" in box.orders, "the order to show")
        await discord.toggle()
        assert (await opening)["open"] is False

    box.run(scenario)


@pytest.mark.parametrize("owner, name, value", [
    (launch, "_launching", True), (pm.process_manager, "_launching", True),
    (launch, "_gate_reason", rest_mode.GATE_REASON),
], ids=["a game being prepared", "a game being spawned", "the box going to sleep"])
def test_it_does_not_open_over_what_is_under_way(box, monkeypatch, owner, name, value):
    monkeypatch.setattr(owner, name, value)

    async def scenario():
        with pytest.raises(ServiceError) as refused:
            await discord.show()
        assert refused.value.status == 409

    box.run(scenario)
    assert not discord.is_open() and box.orders == []


def test_a_game_that_starts_takes_the_screen(box, manager, monkeypatch):
    """✕ on a game, then the button held: the launch arrives with Discord up."""
    paused = _resident(manager, game_key="zelda.iso", system_id="dolphin")
    open_at_launch = []

    async def spawn(*_args):
        open_at_launch.append(discord.is_open())
        return {}
    monkeypatch.setattr(launch, "_launch", spawn)

    async def scenario():
        await discord.show()
        await launch.launch({}, "pcsx2", "", "ico.iso")

    box.run(scenario)
    assert open_at_launch == [False]
    assert paused.state == "background"


# ── the switch and the account ───────────────────────────────────────────────

def test_switched_off_the_button_does_nothing(box, manager):
    game = _resident(manager, game_key="zelda.iso", system_id="dolphin")
    discord._save(enabled=False)

    box.run(discord.toggle)
    assert game.state == "foreground"
    assert box.announced == [] and box.orders == []


def test_switching_off_ends_the_process(box, manager):
    async def scenario():
        assert (await discord.show())["open"] is True       # over the menu: nothing to suspend
        proc = discord._proc
        state = await discord.set_enabled(False)
        assert proc.returncode == 0                 # its stdin closed; not killed
        assert state["enabled"] is False and state["open"] is False

    box.run(scenario)


def test_signing_in_is_remembered_and_announced(box, manager):
    box.window(OPENS + '; say("gamecore-discord: account in")')

    async def scenario():
        await discord.show()
        await box.until(lambda: discord.state()["signed_in"], "the sign-in")

    box.run(scenario)
    assert json.loads(discord.CONFIG_FILE.read_text()) == {"enabled": True, "signed_in": True}


@pytest.mark.parametrize("text", ["{half a fi", "[]", "null"])
def test_an_unreadable_config_is_discord_off(box, text):
    discord.CONFIG_FILE.write_text(text)
    assert discord.load_config() == {"enabled": False, "signed_in": False}


# ── what the rest of the box does about it ───────────────────────────────────

def test_the_box_does_not_fall_asleep_under_discord(box, monkeypatch):
    monkeypatch.setattr(discord, "_open", True)
    monkeypatch.setattr(standby, "_last_input", time.monotonic() - 9999)
    monkeypatch.setattr(standby, "_ensure_timers_owned", AsyncMock())
    monkeypatch.setattr(standby, "_signal_user_activity", AsyncMock())
    enter = AsyncMock()
    monkeypatch.setattr(standby, "_enter", enter)

    asyncio.run(standby._tick({"enabled": True, "screensaver_mins": 1, "sleep_mins": 2}))
    enter.assert_not_awaited()


def test_the_box_goes_to_sleep_without_it(box, manager):
    """Left open, the box wakes on an interface that ignores the pad."""
    async def scenario():
        await discord.show()
        proc = discord._proc
        await rest_mode.close_everything()
        assert not discord.is_open() and proc.returncode == 0

    box.run(scenario)


def test_the_settings_page_routes(box, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.main import _service_error
    from backend.routers import discord as router

    app = FastAPI()
    app.include_router(router.router, prefix="/api")
    app.add_exception_handler(ServiceError, _service_error)
    client = TestClient(app)

    assert client.get("/api/discord").json() == {
        "enabled": True, "signed_in": False, "open": False}
    assert client.post("/api/discord/config", json={"enabled": False}).json()["enabled"] is False
    refused = client.post("/api/discord/open")
    assert refused.status_code == 409
    assert "Settings" in refused.json()["detail"]


def test_only_discord_may_put_its_sound_before_the_game(box, monkeypatch):
    """The unit's limit is hard only: Discord raises its own, a game does not get it."""
    raised = []
    monkeypatch.setattr(discord.resource, "getrlimit", lambda _what: (0, 20))
    monkeypatch.setattr(discord.resource, "prlimit", lambda *args: raised.append(args))

    async def scenario():
        await discord.show()
        assert raised == [(discord._proc.pid, discord.resource.RLIMIT_RTPRIO, (20, 20))]
    box.run(scenario)
