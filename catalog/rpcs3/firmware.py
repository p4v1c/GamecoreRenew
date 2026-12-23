"""The PS3 firmware its owner dropped, installed by RPCS3 with no window.

Headless, `--installfw` asks nothing (rpcs3.cpp: a headless_application installs,
then returns) and ends with code 0 whatever happened: its files say if it worked.
"""
from __future__ import annotations

import logging
import os
import re
import shutil
import struct
import subprocess
from pathlib import Path

log = logging.getLogger(__name__)

TIMEOUT_S = 1800            # seconds on a PC; a cut install is done again
VERSION_ENTRY = 0x100       # the PUP's own version text
VERSION_FILE = "vsh/etc/version.txt"
_HEADER = struct.Struct(">8sQQQQQ")     # magic, package, image, files, header size, data size
_ENTRY = struct.Struct(">QQQQ")         # id, offset, size, padding


def _pup_version(pup: Path) -> str:
    """"4.90" out of the PUP. Raises ValueError on a file that is not whole."""
    with pup.open("rb") as fh:
        try:
            magic, _package, _image, count, header, data = _HEADER.unpack(fh.read(_HEADER.size))
            if not magic.startswith(b"SCEUF") or header + data != pup.stat().st_size or count > 100:
                raise ValueError
            for _ in range(count):
                entry, offset, size, _pad = _ENTRY.unpack(fh.read(_ENTRY.size))
                if entry == VERSION_ENTRY and size < 64:
                    fh.seek(offset)
                    return f"{float(fh.read(size).decode('ascii').strip()):.2f}"
        except (struct.error, ValueError, UnicodeDecodeError) as e:
            raise ValueError("The PlayStation 3 update is not whole. Copy it again.") from e
    raise ValueError("The PlayStation 3 update does not say its version.")


def _installed_version(dev_flash: Path) -> str:
    """"4.90" out of `release:04.9000:`, "" when no whole firmware is there."""
    if not (dev_flash / "sys/external/liblv2.sprx").is_file():
        return ""
    try:
        text = (dev_flash / VERSION_FILE).read_text(errors="replace")
    except OSError:
        return ""
    found = re.search(r"release:(\d+\.\d+)", text)
    return f"{float(found[1]):.2f}" if found else "unknown"


def install(pup: Path, *, app_id: str, config_dir: Path, replace: bool) -> tuple[str, str]:
    """Returns (outcome, reason)."""
    try:
        version = _pup_version(pup)
    except ValueError as e:
        return "failed", str(e)
    dev_flash = config_dir / "dev_flash"
    there = _installed_version(dev_flash)
    if there == version and not replace:
        return "same", ""
    if there and not replace:
        return "kept", f"Firmware {there} is installed and was left alone. This one is {version}."
    # Its own folder is the one place its sandbox surely sees.
    inside = config_dir.parent.parent / "cache" / "gamecore" / "PS3UPDAT.PUP"
    inside.parent.mkdir(parents=True, exist_ok=True)
    # No display at all: should RPCS3 want a window, it fails instead of waiting for a click.
    env = {k: v for k, v in os.environ.items() if k not in ("DISPLAY", "WAYLAND_DISPLAY")}
    try:
        shutil.copyfile(pup, inside)
        done = subprocess.run(
            ["flatpak", "run", "--die-with-parent", "--nosocket=x11", "--nosocket=fallback-x11", "--nosocket=wayland",
             app_id, "--headless", "--installfw", str(inside)],
            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=TIMEOUT_S)
        log.info("rpcs3 --installfw: code %s, %s", done.returncode, done.stdout[-500:].decode(errors="replace"))
        done.check_returncode()
    except (OSError, subprocess.SubprocessError) as e:
        log.warning("rpcs3 --installfw: %s", e)
        if isinstance(e, subprocess.SubprocessError):
            # Cut in the middle: without its version it does not pass for whole.
            (dev_flash / VERSION_FILE).unlink(missing_ok=True)
        return "failed", "RPCS3 could not install it. GameCore will try again."
    finally:
        inside.unlink(missing_ok=True)
    if _installed_version(dev_flash) != version:
        return "failed", "RPCS3 did not install it. GameCore will try again."
    return ("replaced" if there else "filed"), ""
