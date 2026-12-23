"""Which app id a box means, and what the launcher does about it.

`install.appIds` is only half a fix. The other half is that nothing downstream
may re-freeze the choice: the day Ryujinx original left Flathub, a pack that
had spelled one id in `install.appId` and again in `launch.args` broke twice,
and the second break outlived the first. The installer could be corrected by a
release; the tile in a box's own `config/systems.json` could not, because
`config/` is deliberately excluded from the OTA rsync.

So the assertions here are about the SEAM, not about any particular emulator:

  · the resolver answers deterministically when nothing has been probed, or the
    generated `.dist` files would differ per developer machine;
  · a box that fell back gets its config directory, its BIOS directory and its
    launcher pointing at the SAME id — one drifting from the others is the
    gopher64 bug wearing a new hat;
  · a launcher that cannot be resolved refuses by name instead of handing
    `flatpak run @APPID@` to a shell.

Nothing here runs flatpak. The box is described, never probed — see the
`no_probe` fixture.
"""
from __future__ import annotations

import asyncio
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend.services.catalog import Pack, appid                    # noqa: E402
from backend.services import gamepad_monitor                         # noqa: E402
from backend.services.catalog import launch as catalog_launch       # noqa: E402
from backend.services.catalog.appid import probe as real_probe      # noqa: E402
from backend.services.catalog.tiles import APPID_TOKEN              # noqa: E402

PRIMARY, FALLBACK = "org.example.Primary", "org.example.Fallback"


def _pack(app_ids=(PRIMARY, FALLBACK), pack_id="probe", **overrides):
    data = {
        "id": pack_id, "kind": "app", "label": "Probe",
        "platform": "probe", "color": "#000000",
        "install": {"provider": "flatpak", "appIds": list(app_ids)},
        "launch": {"path": "flatpak", "args": f"run {APPID_TOKEN} -f"},
        "config": {"dest": "@FLATPAK_CONFIG@/probe"},
        "bios": {"dir": "@FLATPAK_DATA@/probe/keys"},
    }
    data.update(overrides)
    return Pack(id=pack_id, data=data, path=Path("/nonexistent"), origin="shipped")


@pytest.fixture(autouse=True)
def no_probe():
    """Every test starts from "nothing has been probed" and puts it back.

    The resolver's state is module-level by design — a box probes once. Leaking
    it between tests would make results depend on execution order, and leaking
    the DEVELOPER'S installed set into it would make them depend on which
    emulators happen to be on this machine.
    """
    appid.set_installed(None)
    yield
    appid.set_installed(None)


# ── the resolver ───────────────────────────────────────────────────────────

def test_an_unprobed_process_answers_the_declared_order():
    """The build, CI and the test suite never touch flatpak, and the `.dist`
    files they generate are compared byte-for-byte. An answer that depended on
    what is installed would make them differ per machine."""
    assert appid.resolve([PRIMARY, FALLBACK]) == PRIMARY
    assert appid.installed() is None


def test_the_installed_candidate_wins_over_the_preferred_one():
    appid.set_installed({FALLBACK})
    assert appid.resolve([PRIMARY, FALLBACK]) == FALLBACK


def test_the_preferred_candidate_wins_when_both_are_installed():
    appid.set_installed({PRIMARY, FALLBACK})
    assert appid.resolve([PRIMARY, FALLBACK]) == PRIMARY


def test_a_box_with_none_of_them_falls_back_to_the_declared_first():
    """A fresh box has nothing installed, and still has to name a config
    directory and a launcher. "The one we would install" is the only
    defensible answer, and it is what the single-valued field used to give."""
    appid.set_installed(set())
    assert appid.resolve([PRIMARY, FALLBACK]) == PRIMARY


def test_a_failed_probe_is_not_an_empty_box():
    """`flatpak list` failing means we cannot SEE the installation — wrong
    scope, flatpak not initialised, a sandbox. Reading that as "nothing is
    installed" is what would prune every tile off a working grid."""
    appid.set_installed(set())
    assert appid.installed() == frozenset()
    appid.set_installed(None)
    assert appid.installed() is None


def test_a_pack_that_is_not_flatpak_declares_no_app_id():
    """A github-asset pack expressing @FLATPAK_CONFIG@ would resolve its config
    directory against an application it never installs — gopher64, exactly."""
    pack = _pack(install={"provider": "github-asset", "repo": "a/b",
                          "asset": "x", "dest": "bin/x", "magic": "ELF"})
    assert pack.app_ids == []
    assert pack.app_id == ""


# ── the three paths must agree ─────────────────────────────────────────────

def test_config_bios_and_launcher_all_follow_the_same_fallback(monkeypatch):
    """The one that matters. A box that installed the fallback must not write
    its seed under the primary's ~/.var/app: the emulator would read an empty
    config directory while a fully populated one sat next to it, which is the
    gopher64 failure with different names.

    All three answers are taken in one test on purpose. Each is correct on its
    own in the two other files that cover it; what has to hold is that they
    agree, and only comparing them in one place can show that.
    """
    appid.set_installed({FALLBACK})
    pack, home = _pack(), Path("/home/player")
    monkeypatch.setattr(catalog_launch, "load_catalog", lambda *a, **k: {"probe": pack})
    monkeypatch.setattr(catalog_launch.appid, "probe", lambda *a, **k: appid.installed())

    launcher = catalog_launch.resolve_args("probe", pack.data["launch"]["args"])
    config = pack.expand(pack.data["config"]["dest"], home)
    bios = pack.expand(pack.data["bios"]["dir"], home)

    assert pack.app_id == FALLBACK
    assert config == home / f".var/app/{FALLBACK}/config/probe"
    assert bios == home / f".var/app/{FALLBACK}/data/probe/keys"
    assert launcher == f"run {FALLBACK} -f"
    # Spelled out rather than trusted from the three lines above: the failure
    # this guards is two of them agreeing and the third quietly not.
    assert {FALLBACK} == {pack.app_id, config.parts[-3], bios.parts[-4],
                          launcher.split()[1]}


# ── the launcher ───────────────────────────────────────────────────────────

def test_the_launcher_resolves_to_what_is_installed(monkeypatch):
    pack = _pack()
    monkeypatch.setattr(catalog_launch, "load_catalog", lambda *a, **k: {"probe": pack})
    monkeypatch.setattr(catalog_launch.appid, "probe",
                        lambda *a, **k: appid.set_installed({FALLBACK}))

    assert catalog_launch.resolve_args("probe", f"run {APPID_TOKEN} -f") == \
        f"run {FALLBACK} -f"


def test_launch_probe_has_a_short_budget(monkeypatch):
    pack = _pack()
    monkeypatch.setattr(catalog_launch, "load_catalog", lambda: {"probe": pack})
    budgets = []

    def probe(*, timeout):
        budgets.append(timeout)
        appid.set_installed({PRIMARY})

    monkeypatch.setattr(appid, "probe", probe)
    catalog_launch.resolve_args("probe", f"run {APPID_TOKEN}")
    assert budgets == [2]


def test_a_launcher_without_the_token_is_untouched(monkeypatch):
    """Every native emulator and every browser kiosk goes through here. They
    must not pay a `flatpak list` — nor be able to fail because of one."""
    def explode(*_a, **_k):
        raise AssertionError("the catalogue was loaded for a tile with no token")

    monkeypatch.setattr(catalog_launch, "load_catalog", explode)
    assert catalog_launch.resolve_args("duck", "-nogui -fullscreen") == \
        "-nogui -fullscreen"


def test_a_token_no_pack_can_resolve_is_refused_by_name(monkeypatch):
    """Handing `flatpak run @APPID@` to the shell produces an error about an
    app id nobody typed. Refusing here names the system instead."""
    monkeypatch.setattr(catalog_launch, "load_catalog", lambda *a, **k: {})

    with pytest.raises(LookupError) as e:
        catalog_launch.resolve_args("ghost", f"run {APPID_TOKEN}")
    assert "ghost" in str(e.value)


def test_a_token_with_nothing_installed_says_so_rather_than_launching(monkeypatch):
    """The catalogue is fine and the emulator is simply not there. flatpak's
    own message names one id and never mentions that others were tried."""
    pack = _pack()
    monkeypatch.setattr(catalog_launch, "load_catalog", lambda *a, **k: {"probe": pack})
    monkeypatch.setattr(catalog_launch.appid, "probe", lambda *a, **k: frozenset())

    with pytest.raises(LookupError) as e:
        catalog_launch.resolve_args("probe", f"run {APPID_TOKEN} -f")
    assert PRIMARY in str(e.value) and FALLBACK in str(e.value), str(e.value)


def test_an_unprobeable_box_launches_the_preferred_candidate_anyway(monkeypatch):
    """flatpak unqueryable is not "nothing is installed". Refusing the launch
    there would take the grid down over a probe that cannot run — the same
    rule flatpakify's prune already follows."""
    pack = _pack()
    monkeypatch.setattr(catalog_launch, "load_catalog", lambda *a, **k: {"probe": pack})
    monkeypatch.setattr(catalog_launch.appid, "probe", lambda *a, **k: None)

    assert catalog_launch.resolve_args("probe", f"run {APPID_TOKEN} -f") == \
        f"run {PRIMARY} -f"


# ── a box that has the app under its former name ───────────────────────────

def test_pads_are_written_for_the_installed_name_before_any_game_ran(monkeypatch):
    """The first pass writes into the folder of the app this box has. Unasked, it
    was the folder of the first name, and the new pad did nothing in the game."""
    seen = []

    async def first_pass(*_a):
        seen.append(appid.resolve([PRIMARY, FALLBACK]))
        raise RuntimeError("one pass is enough")

    async def watch(_path):
        return None

    monkeypatch.setattr(gamepad_monitor, "_find_gamepad_devices",
                        lambda: {"/dev/input/event9": ("054c", "09cc", "pad", "")})
    monkeypatch.setattr(gamepad_monitor, "pads_by_key", lambda _d: {"pad": ("054c", "09cc", "pad")})
    monkeypatch.setattr(gamepad_monitor, "_watch_device", watch)
    monkeypatch.setattr(gamepad_monitor, "_reconcile", first_pass)
    monkeypatch.setattr(appid, "probe", lambda *_a, **_k: appid.set_installed({FALLBACK}))

    with pytest.raises(RuntimeError, match="one pass"):
        asyncio.run(gamepad_monitor.run())
    assert seen == [FALLBACK]


def test_a_failed_probe_keeps_what_was_known(monkeypatch):
    """`flatpak list` can pass a launch's two seconds on a busy box. Forgetting the
    answer then starts the first name, which this box does not have."""
    def slow(*_a, **_k):
        raise subprocess.TimeoutExpired("flatpak", 2)

    pack = _pack()
    monkeypatch.setattr(catalog_launch, "load_catalog", lambda *a, **k: {"probe": pack})
    monkeypatch.setattr(appid, "probe", real_probe)
    monkeypatch.setattr(appid.subprocess, "run", slow)
    appid.set_installed({FALLBACK})
    assert catalog_launch.resolve_args("probe", f"run {APPID_TOKEN}") == f"run {FALLBACK}"
    # An old answer may be behind: it never refuses an app installed since.
    appid.set_installed(set())
    assert catalog_launch.resolve_args("probe", f"run {APPID_TOKEN}") == f"run {PRIMARY}"


def test_reconfigure_seeds_the_installed_name(tmp_path):
    """The seed under the other name is a folder nothing reads, and one that stops
    flatpak from moving the saves over when it renames the app."""
    script = (ROOT / "install/bin/gamecore-emu").read_text()
    body = re.search(r"apply_pack\(\).*?<<'PY'\n(.*?)\nPY\n", script, re.S).group(1)
    stub = tmp_path / "bin/flatpak"
    stub.parent.mkdir()
    stub.write_text("#!/bin/sh\n[ \"$1\" = list ] && echo io.github.ryubing.Ryujinx\n")
    stub.chmod(0o755)
    # No user name: `~` is then $HOME, and never the home of whoever runs the suite.
    r = subprocess.run([sys.executable, "-", str(ROOT), "switch", "", str(tmp_path / "data")],
                       input=body, text=True, capture_output=True, timeout=120,
                       env={**os.environ, "HOME": str(tmp_path / "home"),
                            "GAMECORE_PATH": str(ROOT), "GAMECORE_DATA": str(tmp_path / "data"),
                            "PATH": f"{stub.parent}:{os.environ['PATH']}"})
    assert r.returncode == 0, r.stderr
    assert os.listdir(tmp_path / "home/.var/app") == ["io.github.ryubing.Ryujinx"]


# ── the shipped catalogue ──────────────────────────────────────────────────

def test_no_shipped_flatpak_launcher_spells_an_app_id_out():
    """The regression that would silently undo this whole phase: a pack added
    later that writes `run org.example.Thing` because that is what the other
    packs looked like before. check-catalog.py refuses it too — this is the
    half that runs in the test suite rather than the build.
    """
    from backend.services.catalog import load_catalog

    guilty = []
    for pack in load_catalog(ROOT / "catalog", ROOT / "config" / "catalog.d").values():
        for block in (pack.data["launch"],
                      pack.data["launch"].get("preferIfPresent") or {}):
            args = block.get("args", "")
            guilty += [f"{pack.id}: {a} in {args!r}" for a in pack.app_ids if a in args]
    assert guilty == [], "\n".join(guilty)
