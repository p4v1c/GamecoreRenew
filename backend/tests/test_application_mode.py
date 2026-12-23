"""Console mode off: GameCore is an application, not the PC.

The setting is CONSOLE_MODE in the installer's conf and in its manifest. What
these tests hold: the console's parts are absent, opening GameCore starts what
it needs once, closing it stops all of that and nothing of the owner's, and the
choice can be changed in both directions. Every script runs for real, against a
staging tree and stubs of `systemctl` and `sudo`.
"""
from __future__ import annotations

import ast
import os
import re
import socket
import subprocess
import textwrap
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
ARCH = REPO / "install" / "arch.sh"
APP = REPO / "install" / "bin" / "gamecore-app"
STEP = REPO / "install" / "steps" / "setup-gamecore-session.sh"
RESTART = REPO / "install" / "bin" / "gamecore-restart"
GUI = REPO / "install" / "installer-gui" / "gamecore_installer.py"

# Units are files in $UNITS: there means active. Starting the session target
# starts what is linked under it, as systemd does.
SYSTEMCTL = r"""
#!/usr/bin/env bash
echo "$*" >> "$CALLS"
args=(); for a in "$@"; do [[ "$a" == -* ]] || args+=("$a"); done
case "${args[0]}" in
  start)
    for u in "${args[@]:1}"; do
      [[ "$u" == "${REFUSE:-}" ]] && exit 1
      touch "$UNITS/$u"
      if [[ "$u" == gamecore-session.target ]]; then
        for l in "$HOME/.config/systemd/user/$u.wants"/*; do touch "$UNITS/${l##*/}"; done
      fi
    done ;;
  stop) for u in "${args[@]:1}"; do rm -f "$UNITS/$u"; done ;;
  is-active) [[ -e "$UNITS/${args[1]}" ]] && { [[ " $* " == *" --quiet "* ]] || echo active; exit 0; }
             [[ " $* " == *" --quiet "* ]] || echo inactive; exit 3 ;;
esac
exit 0
"""


def _exe(path: Path, body: str) -> None:
    path.write_text(textwrap.dedent(body).strip() + "\n")
    path.chmod(0o755)


@pytest.fixture
def desktop(tmp_path):
    """Somebody's PC, with GameCore installed as an application."""
    home, bins, units, run = (tmp_path / n for n in ("home", "bin", "units", "run"))
    user = home / ".config" / "systemd" / "user"
    for d in (bins, units, run, user / "default.target.wants", user / "gamecore-session.target.wants"):
        d.mkdir(parents=True)
    calls = tmp_path / "calls"
    calls.touch()
    (user / "gamecore-ui.service").write_text("[Service]\nEnvironment=GAMECORE_BACKEND_PORT=9100\n")
    (user / "gamecore-session.target.wants" / "gamecore-ui.service").symlink_to("../gamecore-ui.service")
    caddyfile = tmp_path / "Caddyfile"
    caddyfile.write_text("# GameCore\n")
    _exe(bins / "systemctl", SYSTEMCTL)
    _exe(bins / "sudo", """
        #!/usr/bin/env bash
        echo "sudo $*" >> "$CALLS"
        [[ "$1" == -n ]] && shift
        shift; exec systemctl "$@"
    """)
    _exe(bins / "curl", """
        #!/usr/bin/env bash
        echo "curl ${*: -1}" >> "$CALLS"
        [[ "$*" == */update/status ]] && [[ -s "$UPDATING" ]] && { sed -i 1d "$UPDATING"; echo '{"running":true}'; }
        exit 0
    """)
    for name in ("logger", "notify-send"):
        _exe(bins / name, "#!/bin/sh\nexit 0\n")
    env = {"PATH": f"{bins}:/usr/bin:/bin", "HOME": str(home), "XDG_RUNTIME_DIR": str(run),
           "DISPLAY": ":7", "XAUTHORITY": "/run/xauth_x", "CALLS": str(calls), "UNITS": str(units),
           "UPDATING": str(tmp_path / "updating"), "GAMECORE_CADDYFILE": str(caddyfile),
           "GAMECORE_APP_POLL": "0.1"}
    procs = []

    def open_app(**more) -> subprocess.Popen:
        p = subprocess.Popen(["bash", str(APP)], env={**env, **more}, text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        procs.append(p)
        return p

    yield {"open": open_app, "env": env, "units": units, "user": user, "run": run / "gamecore",
           "caddyfile": caddyfile, "tmp": tmp_path,
           "calls": lambda: calls.read_text().splitlines(),
           "active": lambda: {p.name for p in units.iterdir()}}
    for p in procs:
        p.kill()
        p.wait()


def _until(condition, what: str) -> None:
    deadline = time.monotonic() + 20
    while not condition():
        assert time.monotonic() < deadline, f"never happened: {what}"
        time.sleep(0.02)


def _opened(d, **more) -> subprocess.Popen:
    p = d["open"](**more)
    _until(lambda: "bluetooth.service" in d["active"]() and "gamecore-ui.service" in d["active"](),
           "GameCore is open")
    return p


def _close(d, p) -> str:
    (d["units"] / "gamecore-ui.service").unlink()
    return p.communicate(timeout=20)[0]


# ── opening and closing ─────────────────────────────────────────────────────

def test_closing_stops_everything_that_opening_started(desktop):
    p = _opened(desktop)
    assert {"gamecore-backend.service", "caddy.service", "gamecore-ui.service"} <= desktop["active"]()
    assert "DISPLAY=:7" in (desktop["run"] / "session.env").read_text()

    _close(desktop, p)

    assert p.returncode == 0
    assert desktop["active"]() == set()
    assert not (desktop["run"] / "session.env").exists()


def test_games_are_closed_before_the_backend_goes(desktop):
    _close(desktop, _opened(desktop))
    calls = desktop["calls"]()
    closing = calls.index("curl http://127.0.0.1:9100/api/power/close")
    assert closing < calls.index("sudo -n /usr/bin/systemctl stop gamecore-backend.service")


def test_an_update_is_never_cut_in_the_middle(desktop):
    """It runs inside the backend: stopped there, the install is half replaced."""
    p = _opened(desktop)
    (desktop["tmp"] / "updating").write_text("1\n2\n3\n")
    _close(desktop, p)
    calls = desktop["calls"]()
    asked = [i for i, c in enumerate(calls) if c.endswith("/api/update/status")]
    assert len(asked) == 4
    assert asked[-1] < calls.index("sudo -n /usr/bin/systemctl stop gamecore-backend.service")


def test_signing_out_closes_it_too(desktop):
    p = _opened(desktop)
    p.terminate()
    p.communicate(timeout=20)
    assert desktop["active"]() == set()


def test_a_second_signal_does_not_cut_the_closing_short(desktop):
    p = _opened(desktop)
    (desktop["tmp"] / "updating").write_text("1\n" * 10)     # keeps the closing busy
    p.terminate()
    _until(lambda: (desktop["run"] / "app-closing").exists(), "it is closing")
    p.terminate()
    p.communicate(timeout=20)
    assert desktop["active"]() == set()


def test_what_the_owner_had_running_is_left_running(desktop):
    (desktop["units"] / "bluetooth.service").touch()
    (desktop["units"] / "caddy.service").touch()
    desktop["caddyfile"].write_text("example.org\n")   # their own site
    p = _opened(desktop)
    _until(lambda: "gamecore-backend.service" in desktop["active"](), "the backend runs")
    _close(desktop, p)
    assert desktop["active"]() == {"bluetooth.service", "caddy.service"}


def test_a_second_start_shows_the_one_already_open(desktop):
    first = _opened(desktop)
    before = [c for c in desktop["calls"]() if " start " in f" {c} "]
    second = desktop["open"]()
    second.communicate(timeout=20)
    assert second.returncode == 0
    assert (desktop["run"] / "app-show").exists()
    assert [c for c in desktop["calls"]() if " start " in f" {c} "] == before
    assert first.poll() is None, "the second start closed the first"


def test_a_backend_that_cannot_start_closes_the_interface(desktop):
    """Left up, the boot screen would wait for ever and no pad leaves it."""
    p = desktop["open"](REFUSE="gamecore-backend.service")
    out = p.communicate(timeout=20)[0]
    assert p.returncode == 1
    assert "could not start its backend" in out
    assert desktop["active"]() == set()


def test_a_port_taken_by_another_program_is_said_and_starts_nothing(desktop):
    """The backend would restart for ever behind a boot screen no pad leaves."""
    with socket.create_server(("127.0.0.1", 0)) as other:
        port = other.getsockname()[1]
        (desktop["user"] / "gamecore-ui.service").write_text(f"Environment=GAMECORE_BACKEND_PORT={port}\n")
        p = desktop["open"]()
        out = p.communicate(timeout=20)[0]
    assert p.returncode == 1
    assert f"port {port}" in out
    assert desktop["active"]() == set()


def test_an_interface_restarted_by_an_update_is_not_a_closed_one(desktop):
    p = _opened(desktop)
    ui = desktop["units"] / "gamecore-ui.service"
    for _ in range(3):
        ui.unlink()
        time.sleep(0.03)
        ui.touch()
        time.sleep(0.3)
    assert p.poll() is None


def test_user_services_belong_to_the_time_it_is_open(desktop):
    user = desktop["user"]
    login = user / "default.target.wants"
    ours = ("gamecore-addon-rom-manager.service", "gamecore-rpcs3-smart-sync.timer", "embertv.service")
    for name in (*ours, "syncthing.service", "azahar-layout-toggle.service"):
        (user / name).write_text("[Service]\nExecStart=/usr/bin/true\n")
        (login / name).symlink_to(f"../{name}")
    p = _opened(desktop)
    assert set(ours) <= desktop["active"]()
    # Installed from the interface, while it is open.
    (user / "gamecore-addon-late.service").write_text("[Service]\n")
    (login / "gamecore-addon-late.service").symlink_to("../gamecore-addon-late.service")
    (desktop["units"] / "gamecore-addon-late.service").touch()
    _close(desktop, p)

    assert desktop["active"]() == set()
    # The owner's own, and a layout daemon that is not the pack's copy.
    assert {x.name for x in login.iterdir()} == {"syncthing.service", "azahar-layout-toggle.service"}


# ── what is installed, and changing one's mind ──────────────────────────────

CONSOLE_FILES = ("usr/share/xsessions/gamecore.desktop",
                 "etc/systemd/system/gamecore-rearm-console.service",
                 "etc/systemd/system/gamecore-wake.service",
                 "etc/udev/rules.d/90-gamecore-wake.rules",
                 "etc/systemd/logind.conf.d/90-gamecore.conf",
                 "etc/sudoers.d/gamecore-session", "etc/sudoers.d/gamecore-rest")


@pytest.fixture
def pc(tmp_path):
    (tmp_path / "home" / "player").mkdir(parents=True)
    state = tmp_path / "var" / "lib" / "gamecore"
    state.mkdir(parents=True)

    def install(mode: str | None) -> str:
        (state / "manifest.env").write_text("USER_NAME=player\n" + (f"CONSOLE_MODE={mode}\n" if mode else ""))
        r = subprocess.run(["bash", str(STEP), "player", "/opt/GameCore", "/userdata", "8765"],
                           env={**os.environ, "DESTDIR": str(tmp_path), "GAMECORE_USER_HOME": "/home/player"},
                           text=True, capture_output=True, timeout=60)
        assert r.returncode == 0, r.stderr
        return r.stdout

    return {"root": tmp_path, "install": install, "state": state,
            "user": tmp_path / "home/player/.config/systemd/user",
            "console": lambda: [f for f in CONSOLE_FILES if (tmp_path / f).exists()]}


def test_an_application_installs_none_of_the_console(pc):
    pc["install"]("0")
    assert pc["console"]() == []
    assert "GAMECORE_CONSOLE_MODE=0" in (pc["user"] / "gamecore-ui.service").read_text()
    # What an update checks before it replaces anything.
    for name in ("gamecore-session-migrate", "gamecore-restart", "gamecore-session-select"):
        assert (pc["root"] / "usr/local/bin" / name).is_file()
    assert (pc["root"] / "etc/sudoers.d/gamecore-update").is_file()


@pytest.mark.parametrize("mode", ["1", None])
def test_a_console_is_what_it_was(pc, mode):
    """None: a box installed before the setting existed, at its next update."""
    pc["install"](mode)
    assert pc["console"]() == list(CONSOLE_FILES)
    assert "GAMECORE_CONSOLE_MODE=1" in (pc["user"] / "gamecore-ui.service").read_text()


def test_a_console_becomes_an_application_and_back(pc):
    root = pc["root"]
    pc["install"]("1")
    sddm = root / "etc/sddm.conf.d"
    sddm.mkdir()
    (sddm / "zz-gamecore-autologin.conf").write_text("[Autologin]\nSession=gamecore\n")
    (sddm / "kde_settings.conf").write_text("[Theme]\n")
    (pc["state"] / "kde_settings.conf.pre-gamecore").write_text("[Autologin]\nUser=owner\n")
    boot = root / "etc/systemd/system/multi-user.target.wants"
    boot.mkdir(exist_ok=True)
    (boot / "gamecore-backend.service").symlink_to("/etc/systemd/system/gamecore-backend.service")
    # The kiosk of the first releases, on a box never moved to the console session.
    kiosk = root / "etc/systemd/system/graphical.target.wants/gamecore-ui.service"
    kiosk.symlink_to("../gamecore-ui.service")

    pc["install"]("0")
    assert pc["console"]() == []
    assert [p.name for p in sddm.iterdir()] == ["kde_settings.conf"]
    assert "User=owner" in (sddm / "kde_settings.conf").read_text()
    assert not list(boot.iterdir())
    assert not kiosk.is_symlink()

    # gamecore-app had moved this one: a console starts it at boot.
    (pc["user"] / "gamecore-session.target.wants" / "embertv.service").symlink_to("../embertv.service")
    pc["install"]("1")
    assert pc["console"]() == list(CONSOLE_FILES)
    assert (pc["user"] / "default.target.wants" / "embertv.service").is_symlink()
    assert [p.name for p in (pc["user"] / "gamecore-session.target.wants").iterdir()] == ["gamecore-ui.service"]


@pytest.mark.parametrize("mode, verb", [("0", "try-restart"), ("1", "restart")])
def test_an_update_does_not_open_a_closed_application(tmp_path, mode, verb):
    (tmp_path / "manifest.env").write_text(f"USER_NAME=player\nCONSOLE_MODE={mode}\n")
    _exe(tmp_path / "systemctl", f"""
        #!/bin/sh
        echo "$*" >> {tmp_path}/calls
        case "$*" in *is-active*) exit 3 ;; esac
    """)
    subprocess.run(["bash", str(RESTART)], check=True, timeout=30,
                   env={"PATH": f"{tmp_path}:/usr/bin:/bin", "GAMECORE_MANIFEST": str(tmp_path / "manifest.env")})
    calls = (tmp_path / "calls").read_text().splitlines()
    assert calls[0] == f"{verb} gamecore-backend.service"
    # Asked while it closes, its target is still up: only a running interface comes back.
    assert ("--user -M player@ try-restart gamecore-ui.service" in calls) is (mode == "0")


# ── the installer ───────────────────────────────────────────────────────────

def _fn(name: str) -> str:
    return re.search(rf"^{name}\(\) \{{.*?^\}}\n", ARCH.read_text(encoding="utf-8"), re.M | re.S).group(0)


@pytest.mark.parametrize("value, ok", [("1", True), ("0", True), ("off", False), ("", False), ("1; id", False)])
def test_the_setting_is_validated_like_the_others(value, ok):
    script = ('conf_bad() { echo "$*" >&2; exit 1; }; CONF=/dev/null; SCRIPT_DIR=/none; USER_NAME=player\n'
              "GAMECORE_PATH=/opt/GameCore; WEB_PORT=8765\n"
              + _fn("_conf_path") + _fn("_conf_tokens") + _fn("validate_conf") + "validate_conf")
    r = subprocess.run(["bash", "-c", script], env={"PATH": "/usr/bin:/bin", "CONSOLE_MODE": value},
                       capture_output=True, text=True, timeout=30)
    assert (r.returncode == 0) is ok
    assert ok or "CONSOLE_MODE" in r.stderr


@pytest.mark.parametrize("manifest, mode", [(None, ""), ("MODE=full\n", "1"), ("CONSOLE_MODE=1\n", "1"),
                                            ("CONSOLE_MODE=0\n", "0")])
def test_a_second_run_starts_from_the_present_choice(tmp_path, manifest, mode):
    path = tmp_path / "manifest.env"
    if manifest is not None:
        path.write_text(manifest)
    r = subprocess.run(["bash", "-c", f"set -e; MANIFEST={path}\n" + _fn("installed_console_mode")
                        + "installed_console_mode"], capture_output=True, text=True, check=True)
    assert r.stdout.strip() == mode


@pytest.mark.parametrize("was_enabled, given_back", [(False, True), (True, False)])
def test_leaving_console_mode_gives_back_only_our_services(tmp_path, was_enabled, given_back):
    """SSH that was on before GameCore must not be cut by unticking a box."""
    script = (f"MANIFEST_DIR={tmp_path}; MANIFEST={tmp_path}/m; PREV_CONSOLE_MODE=; ok() {{ :; }}; info() {{ :; }}\n"
              f'systemctl() {{ echo "$*" >> {tmp_path}/calls; [[ "$1" != is-enabled ]] || {str(was_enabled).lower()}; }}\n'
              + "".join(_fn(f) for f in ("manifest_set", "manifest_owned", "enable_service", "give_back_service"))
              + "enable_service sshd.service SSHD_ENABLED; give_back_service SSHD_ENABLED sshd.service")
    subprocess.run(["bash", "-c", script], check=True, timeout=30)
    calls = (tmp_path / "calls").read_text()
    assert ("disable --now sshd.service" in calls) is given_back


@pytest.mark.parametrize("before, recorded", [("", "0"), ("0", "0"), ("1", None)])
def test_a_service_already_on_is_the_owners_unless_a_console_was_here(tmp_path, before, recorded):
    script = (f"MANIFEST_DIR={tmp_path}; MANIFEST={tmp_path}/m; touch $MANIFEST; PREV_CONSOLE_MODE={before}\n"
              "systemctl() { :; }\n" + "".join(_fn(f) for f in ("manifest_set", "manifest_owned", "enable_service"))
              + "enable_service sshd.service SSHD_ENABLED")
    subprocess.run(["bash", "-c", script], check=True, timeout=30)
    assert (tmp_path / "m").read_text() == (f"SSHD_ENABLED={recorded}\n" if recorded else "")


@pytest.mark.parametrize("status, ok", [("P", True), ("NP", True), ("", True), ("L", False)])
def test_an_account_nobody_can_sign_in_to_is_refused(status, ok):
    """GameCore creates its own with no password: without auto-login that PC is shut."""
    script = ('die() { echo "$*" >&2; exit 1; }; console() { false; }; id() { :; }; USER_NAME=player\n'
              f'passwd() {{ echo "player {status} 2026-12-23"; }}\n' + _fn("check_application_user")
              + "check_application_user")
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
    assert (r.returncode == 0) is ok
    assert ok or "sudo passwd player" in r.stderr


def test_an_install_cut_short_does_not_forget_it_was_a_console():
    """The next run gives back what the console took only if the manifest still says console."""
    text = ARCH.read_text(encoding="utf-8")
    recorded = text.index('manifest_set CONSOLE_MODE   "$CONSOLE_MODE"\nbash "$GAMECORE_PATH/install/steps/setup-gamecore-session.sh"')
    assert recorded > text.index("pacman -Syu")
    assert '[[ -n "$PREV_CONSOLE_MODE" ]] || manifest_set CONSOLE_MODE' in text


def test_every_root_command_of_the_application_is_granted():
    granted = set(re.findall(r"/usr/bin/systemctl (?:start|stop) [\w.-]+", ARCH.read_text(encoding="utf-8")))
    used = re.findall(r"system_unit (start|stop) ([\w.-]+)", APP.read_text(encoding="utf-8"))
    assert len(used) == 6
    assert {f"/usr/bin/systemctl {verb} {unit}" for verb, unit in used} <= granted


def test_the_wizard_shows_the_present_choice_and_writes_it(monkeypatch):
    source = GUI.read_text(encoding="utf-8")
    fn = next(n for n in ast.parse(source).body
              if isinstance(n, ast.FunctionDef) and n.name == "installed_console_mode")
    scope: dict = {"subprocess": subprocess}
    exec(compile(ast.Module([fn], []), str(GUI), "exec"), scope)
    for env, wanted in (("GAMECORE_PATH=/opt/GameCore GAMECORE_CONSOLE_MODE=0\n", False),
                        ("GAMECORE_CONSOLE_MODE=1\n", True), ("\n", True)):
        monkeypatch.setattr(subprocess, "run",
                            lambda *a, _env=env, **k: subprocess.CompletedProcess(a, 0, _env, ""))
        assert scope["installed_console_mode"]() is wanted
    assert "CONSOLE_MODE={int(c['console'])}" in source
