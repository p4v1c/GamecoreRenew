"""Caddy's admin API: closed to the box's other accounts, still open to GameCore's own scripts."""
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def _read(path: str) -> str:
    return (REPO / path).read_text(encoding="utf-8")


def test_only_the_caddy_account_reaches_the_admin_api():
    """On its default, 127.0.0.1:2019, any program read the CA key and loaded its own configuration."""
    options = _read("install/system/Caddyfile").split("\n{\n", 1)[1].split("\n}\n", 1)[0]
    assert re.findall(r"^\tadmin (.+)$", options, re.M) == ["unix//run/caddy/admin.socket"]


def test_the_scripts_ask_the_admin_api_where_the_caddyfile_puts_it():
    """Without --config, `caddy trust` and `untrust` ask 127.0.0.1:2019, where nobody answers."""
    calls = re.findall(r"^[^#\n]*\bcaddy (?:un)?trust\b(?!' failed)(.*)", _read("install/arch.sh") + _read("install/uninstall.sh"), re.M)
    assert calls and all(c.startswith(" --config /etc/caddy/Caddyfile") for c in calls), calls


def test_the_command_an_update_prints_writes_the_file_and_restarts(tmp_path):
    """`reload` asks the new address, where the running Caddy does not listen, and a
    `sudo sed … > file` opens the file without sudo."""
    live, shipped = tmp_path / "live", tmp_path / "install/system/Caddyfile"
    shipped.parent.mkdir(parents=True)
    shipped.write_text("new 127.0.0.1:8765\n")
    live.write_text("old 127.0.0.1:9000\n")
    source = _read("update/linux.sh")
    start = source.index("if [[ -f /etc/caddy/Caddyfile")
    block = source[start:source.index("\nfi\n", start) + 4].replace("/etc/caddy/Caddyfile", str(live))
    note = subprocess.run(["bash", "-c", block], env={"GAMECORE_PATH": str(tmp_path), "PATH": "/usr/bin:/bin"},
                          capture_output=True, text=True, check=True).stdout
    command = "\n".join(line.removeprefix("[update]").strip() for line in note.splitlines() if line.startswith("[update]         "))
    # Read-only for all but `sudo tee`, as root's file is to the shell that runs the command.
    live.chmod(0o444)
    fake = f'sudo() {{ case $1 in systemctl) echo "$@";; tee) chmod 644 {live}; "$@";; *) "$@";; esac; }}\n'
    ran = subprocess.run(["bash", "-c", fake + command], capture_output=True, text=True)
    assert ran.stdout.split() == ["systemctl", "restart", "caddy"], ran.stderr
    assert live.read_text() == "new 127.0.0.1:9000\n"
