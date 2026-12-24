"""/api/settings/audio/apps: one row per program that plays, and its level.

The nodes below have the shape pw-dump prints, cut to the fields that are read;
fixtures/pw-dump-apps.json is a real answer cut the same way: a native player,
four Electrons (one untagged), Firefox, a plain loopback and a shared screen's.
"""
import asyncio
import json
from pathlib import Path

import pytest

from backend.services import app_volumes, pipewire
from backend.services.errors import ServiceError
from backend.services.process_manager import Session
from backend.services.sound_tag import sound_tag


def node(node_id: int, volume: float = 1.0, muted: bool = False, state: str = "running", **props):
    return {"id": node_id, "type": "PipeWire:Interface:Node", "version": 3, "info": {
        "state": state,
        "props": {"media.class": "Stream/Output/Audio", "object.serial": node_id + 1000,
                  "client.api": "pipewire-pulse", "node.name": props.get("application.name", ""), **props},
        "params": {"Props": [{"volume": 1.0, "mute": muted, "channelVolumes": [volume, volume],
                              "channelMap": ["FL", "FR"]}]}}}


GAME = {"application.id": "gamecore.snes", "application.name": "snes9x"}
DISCORD = {"application.id": "gamecore.discord", "application.name": "Chromium"}
BOX = [
    {"id": 0, "type": "PipeWire:Interface:Core", "version": 4, "info": {"props": {}}},
    node(50, **{"media.class": "Audio/Sink", "node.name": "alsa_output"}),
    node(60, 0.125, **GAME), node(61, 0.125, **GAME),
    node(62, muted=True, **DISCORD),
    node(63, **{"application.id": "gamecore.browser", "application.name": "Chromium"}),
    node(64, **{"application.id": "gamecore.interface", "application.name": "Chromium"}),
    node(65, **{"application.name": "Some\nplayer <b>"}),
    node(66, state="idle", **{"application.name": "speech-dispatcher-dummy"}),
    node(67, **{"node.name": "gamecore-share-takes"}),
    node(68, **{"node.name": "output.loopback", "node.link-group": "loopback-1"}),
    node(69, **{"media.class": "Stream/Input/Audio", **DISCORD}),
]


class Box:
    """What pw-dump answers, and what wpctl was told."""

    def __init__(self):
        self.objects, self.said, self.front, self.held = BOX, [], None, []

    async def run(self, *args, errors=True, secs=None):
        if args[0] == "pw-dump":
            return 0, json.dumps(self.objects)
        self.said.append(args)
        # wpctl waits for a stopped native client, and has given its order.
        return (124, "wpctl did not answer") if secs else (0, "")

    foreground_session = property(lambda self: self.front)
    background_sessions = property(lambda self: self.held)


@pytest.fixture
def box(monkeypatch):
    box = Box()
    monkeypatch.setattr(pipewire, "run", box.run)
    monkeypatch.setattr(app_volumes, "process_manager", box)
    monkeypatch.setattr(app_volumes, "_asked", {})
    monkeypatch.setattr(app_volumes.systems, "find", lambda i: {"label": "Browser"} if i == "browser" else None)
    box.front = Session(game_key="Super Mario World (USA).sfc", system_id="snes")
    return box


def rows():
    return asyncio.run(app_volumes.list_apps())


def test_one_row_per_program_under_the_name_a_person_knows(box):
    assert [(r["id"], r["name"], r["kind"], r["volume"], r["muted"]) for r in rows()] == [
        ("snes", "Super Mario World", "game", 50, False),
        ("browser", "Browser", "app", 100, False),
        ("discord", "Discord", "app", 100, True),
        ("other:Some player <b>", "Some player <b>", "other", 100, False),
    ]


def test_a_real_answer_tells_the_same_program_apart_by_its_tag():
    dump = json.loads((Path(__file__).parent / "fixtures" / "pw-dump-apps.json").read_text())
    assert sorted((s["app"], s["name"]) for s in app_volumes.read_streams(dump)) == [
        ("browser", "Chromium"), ("discord", "Chromium"), ("other:Chromium", "Chromium"),
        ("snes", "pw-play"), ("youtube", "Firefox")]


def test_a_level_goes_to_every_stream_of_that_program_and_to_no_other(box):
    asyncio.run(app_volumes.set_app("snes", volume=35))
    assert sorted(box.said) == [("wpctl", "set-mute", "60", "0"), ("wpctl", "set-mute", "61", "0"),
                                ("wpctl", "set-volume", "60", "35%"), ("wpctl", "set-volume", "61", "35%")]
    box.said.clear()
    asyncio.run(app_volumes.set_app("discord", muted=False))
    assert box.said == [("wpctl", "set-mute", "62", "0")]


def test_volume_zero_leaves_the_mute_alone_and_bounds_hold(box):
    asyncio.run(app_volumes.set_app("discord", volume=-5))
    asyncio.run(app_volumes.set_app("discord", volume=400))
    assert [a for a in box.said if a[1] == "set-volume"] == [
        ("wpctl", "set-volume", "62", "0%"), ("wpctl", "set-volume", "62", "100%")]
    assert [a[3] for a in box.said if a[1] == "set-mute"] == ["0"]


@pytest.mark.parametrize("app", ["--help", "interface", "gone", "other:speech-dispatcher-dummy", "62"])
def test_what_is_not_listed_cannot_be_changed(box, app):
    with pytest.raises(ServiceError) as refused:
        asyncio.run(app_volumes.set_app(app, volume=10))
    assert refused.value.status == 404 and box.said == []


def test_a_suspended_game_shows_the_level_it_will_come_back_with(box):
    """A stopped native client reports its old level until it runs again."""
    box.held, box.front = [box.front], None
    box.held[0].state = "background"
    asyncio.run(app_volumes.set_app("snes", volume=20))
    assert (rows()[0]["volume"], rows()[0]["paused"]) == (20, True)
    box.held, box.front = [], box.held[0]
    box.front.state = "foreground"
    assert (rows()[0]["volume"], rows()[0]["paused"]) == (50, False)
    assert app_volumes._asked == {}


@pytest.mark.parametrize("answer", [(127, "pw-dump cannot run"), (0, "not json"), (0, "{}"), (0, "[3]")])
def test_no_answer_from_pipewire_is_said(box, monkeypatch, answer):
    async def run(*_args, **_options):
        return answer
    monkeypatch.setattr(pipewire, "run", run)
    if answer == (0, "{}"):
        assert rows() == []
        return
    with pytest.raises(ServiceError) as refused:
        rows()
    assert refused.value.status == 503


def test_a_tool_that_hangs_or_is_missing_gives_the_page_back(monkeypatch):
    monkeypatch.setattr(pipewire, "TOOL_SECS", 0.1)
    assert asyncio.run(pipewire.run("sleep", "30"))[0] == 124
    assert asyncio.run(pipewire.run("gamecore-no-such-tool"))[0] == 127


def test_the_tag_reaches_both_ways_of_playing():
    assert sound_tag("snes") == {"PULSE_PROP": "application.id=gamecore.snes",
                                 "PIPEWIRE_PROPS": '{ application.id = "gamecore.snes" media.role = "gamecore.snes" }'}


def test_the_page_reads_the_list_and_sends_one_change_at_a_time(box):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.routers.settings import audio
    app = FastAPI()
    app.include_router(audio.router, prefix="/api")
    client = TestClient(app)
    assert client.get("/api/settings/audio/apps").json()[0] == {
        "id": "snes", "name": "Super Mario World", "kind": "game",
        "volume": 50, "muted": False, "paused": False}
    assert client.post("/api/settings/audio/app", json={"app": "discord", "muted": False}).json() == {"ok": True}
    assert box.said == [("wpctl", "set-mute", "62", "0")]
