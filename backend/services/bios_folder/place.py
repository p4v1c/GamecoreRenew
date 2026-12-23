"""Each recognised file where its emulator reads it. The original stays.

Every dropped file ends as one row for the TV, `outcome` being one of:

  filed       written where the emulator reads it (or installed, for a firmware)
  replaced    written over a different file, which was set aside first
  same        already in place
  kept        a different file is there; the player decides (`replace`)
  waiting     its console is not installed
  unneeded    recognised, and no console here uses it
  failed      could not be written or installed; tried again later
  unknown     from intake.py
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath

from ...utils import atomic_copy
from .. import bios, configgen
from .identify import KNOWN, md5_of, nca_id
from .intake import FAILED

log = logging.getLogger(__name__)

FILED, REPLACED, SAME, KEPT = "filed", "replaced", "same", "kept"
WAITING, UNNEEDED = "waiting", "unneeded"

MIN_FIRMWARE_NCAS = 30        # a Switch firmware has 200+; a handful is game content
# The DSi NAND holds the DSiWare saves: an existing one is never replaced.
NEVER_REPLACE = {"dsi_nand.bin"}


@dataclass
class Pass:
    """One look at the folder: what it knows, and what it already wrote."""
    packs: dict
    live: set[str]
    home: Path
    set_aside: Path                                    # where replaced files go
    replace: set[str] = field(default_factory=set)     # dropped files the player chose
    filed: dict[str, str] = field(default_factory=dict)     # destination -> md5 put there
    written: dict[Path, str] = field(default_factory=dict)  # by this pass
    redo: bool = False              # this firmware's last install was cut short

    def pack_for(self, system_id: str):
        """The pack that reads this system's files, if its console is on the
        grid. An old tile (ryujinx, dolphin) serves the packs that replaced it."""
        pack = self.packs.get(system_id)
        if pack is None or not (system_id in self.live or any(
                system_id in p.superseded_by for p in self.packs.values() if p.id in self.live)):
            return None
        return pack


def declared_zips(packs: dict) -> dict[str, tuple[str, str]]:
    """Arcade sets the packs ask for, by file name: {"naomi.zip": ("naomi", "dc/naomi.zip")}."""
    return {PurePosixPath(spec["file"]).name.lower(): (pack.id, spec["file"])
            for pack in packs.values() if not pack.superseded_by
            for spec in (pack.data.get("bios") or {}).get("files", [])
            if spec["file"].endswith(".zip")}


def _refused(dest: Path, root: Path) -> str:
    """Why nothing may be written at `dest`, or ""."""
    if not dest.parent.resolve().is_relative_to(root.resolve()):
        return f"{dest} leads outside {root}."
    if dest.is_symlink() or (dest.exists() and not dest.is_file()):
        return f"{dest} is a link or a folder."
    return ""


def _write(src: Path, dest: Path, root: Path, system_id: str, chosen: bool, run: Pass) -> tuple[str, str]:
    new = md5_of(src)
    if run.written.get(dest, new) != new:
        return KEPT, "Another file in the folder already took this place."
    if dest.exists():
        old = md5_of(dest)
        # melonDS writes into its firmware: what was filed once is in place.
        if old == new or run.filed.get(str(dest)) == new:
            run.written[dest] = new
            return SAME, ""
        if dest.name in NEVER_REPLACE:
            return UNNEEDED, "The one already in place holds your DSiWare saves and was left alone."
        known = {md5: KNOWN.get(md5, {}).get("system") == system_id for md5 in (old, new)}
        if not (chosen or known[new] and not known[old]):
            return KEPT, "A different file is already there and was left alone."
        aside = run.set_aside / datetime.now().strftime("%Y%m%d-%H%M%S") / system_id / dest.relative_to(root)
        atomic_copy(dest, aside)
        atomic_copy(src, dest)
        run.filed[str(dest)] = run.written[dest] = new
        return REPLACED, f"The file it replaced is kept in {aside.parent}."
    atomic_copy(src, dest)
    run.filed[str(dest)] = run.written[dest] = new
    return FILED, ""


# Worst first: a file with two destinations gets one row.
_WORST = (FAILED, KEPT, REPLACED, FILED, SAME, UNNEEDED)


def _place_file(item: dict, pack, run: Pass) -> dict:
    hit = item["hit"]
    root = bios.directory(pack, run.home)
    results = []
    for name in hit["names"] or [PurePosixPath(item["name"]).name]:
        dest = root / name
        if reason := _refused(dest, root):
            results.append((FAILED, reason, dest))
            continue
        try:
            results.append((*_write(item["path"], dest, root, pack.id, item["file"] in run.replace, run), dest))
        except OSError as e:
            log.warning("bios folder: %s could not be written", dest, exc_info=True)
            results.append((FAILED, f"{dest} could not be written: {e.strerror or e}.", dest))
    outcome, reason, dest = min(results, key=lambda r: _WORST.index(r[0]))
    return {"outcome": outcome, "reason": " ".join(filter(None, (reason, hit.get("note", "")))),
            "dest": str(dest)}


def _install_firmware(files: dict[str, Path], pack, chosen: bool, run: Pass) -> dict:
    """The pack's own `install_firmware(files, home=, replace=)` -> (outcome, reason)."""
    hook = getattr(configgen.load_generator(pack), "install_firmware", None)
    if hook is None:
        return {"outcome": FAILED, "reason": "This console's pack cannot install a firmware."}
    try:
        outcome, reason = hook(files, home=run.home, replace=chosen or run.redo)
    except Exception:       # a pack's code, on a file nobody vouched for
        log.exception("bios folder: %s firmware", pack.id)
        outcome, reason = FAILED, "The firmware could not be installed. GameCore will try again."
    # A pack lists what proves its firmware last.
    proof = bios.check_pack(pack, run.home, hash_files=False)["files"][-1]["path"]
    return {"outcome": outcome, "reason": reason, "dest": proof}


def _row(item: dict, pack, result: dict) -> dict:
    return {"file": item["file"], "label": item["hit"]["label"], "system": item["hit"]["system"],
            "system_label": pack.data["label"] if pack else "", **result}


def _firmware_name(item: dict) -> str:
    """The archive or the folder the piece came in: one firmware, one row."""
    if item["file"].lower().endswith(".zip"):
        return item["file"]
    folder = PurePosixPath(item["file"]).parent
    if folder.suffix.lower() == ".nca":         # `<id>.nca/00`
        folder = folder.parent
    return str(folder).removeprefix(".") or "Switch firmware files"


def _place_switch_firmware(name: str, items: list[dict], run: Pass) -> dict:
    pieces = {nca_id(item["name"]): item["path"] for item in items}
    shown = {**items[0], "file": name}
    pack = run.pack_for("switch")
    if len(pieces) < MIN_FIRMWARE_NCAS:
        return _row(shown, pack, {"outcome": "unknown", "reason":
                    f"{len(pieces)} .nca files: too few for a Switch firmware."})
    if pack is None:
        return _row(shown, run.packs.get("switch"), {"outcome": WAITING, "reason": ""})
    return _row(shown, pack, _install_firmware(pieces, pack, name in run.replace, run))


def place_all(found: list[dict], run: Pass, installing=lambda system_id: None) -> list[dict]:
    """A row per recognised file. `installing(system_id)` is told before a
    firmware install, which can take minutes, and `installing("")` after it."""
    rows, ncas = [], {}
    for item in found:
        if item["hit"].get("kind") == "nca":
            ncas.setdefault(_firmware_name(item), []).append(item)
    # What the player chose goes first: the others find its place taken. Firmwares
    # before files: a game that starts puts the look off, and files already in
    # place would not be announced.
    if ncas:
        installing("switch")
        rows += [_place_switch_firmware(name, ncas[name], run)
                 for name in sorted(ncas, key=lambda name: name not in run.replace)]
        installing("")
    for item in sorted(found, key=lambda i: (i["hit"].get("kind") != "pup", i["file"] not in run.replace)):
        hit = item["hit"]
        kind = hit.get("kind")
        pack = run.pack_for(hit["system"])
        if kind == "nca":
            continue
        if kind == "unneeded":
            rows.append(_row(item, None, {"outcome": UNNEEDED, "reason": hit["reason"]}))
        elif pack is None:
            rows.append(_row(item, run.packs.get(hit["system"]), {"outcome": WAITING, "reason": ""}))
        elif kind == "pup":
            installing(pack.id)
            rows.append(_row(item, pack, _install_firmware(
                {"PS3UPDAT.PUP": item["path"]}, pack, item["file"] in run.replace, run)))
            installing("")
        else:
            rows.append(_row(item, pack, _place_file(item, pack, run)))
    return rows

