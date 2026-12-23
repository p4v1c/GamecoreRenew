"""What a file is, and for which system. Pure: it reads, it writes nothing.

Order matters. A known md5 is proof, so it wins. Files with no fixed hash
(console-unique keys, per-console firmware, dumps the table lacks) are
recognised by content, then by name AND size. Arcade sets are the exception:
a MAME set is its name, and its bytes change with every MAME version.

`identify()` returns a dict or None:
  system  GameCore pack id
  names   target names inside that system's BIOS directory; empty when the
          emulator scans its directory: the file keeps its own name
  label   what the file is, for the player
  kind    absent, or "pup" / "nca" (firmware the pack installs), or "unneeded"
          (recognised, no console here uses it; `reason` says why)
"""
from __future__ import annotations

import hashlib
import json
import re
import zipfile
from pathlib import Path, PurePosixPath

KNOWN: dict[str, dict] = json.loads(
    (Path(__file__).parent / "known_bios.json").read_text(encoding="utf-8"))["files"]

KIB = 1024
TEXT_MAX = 1 << 20          # key files are a few KB; anything bigger is not one
PS1_SIZE = 512 * KIB
PS2_SIZE = 4096 * KIB
IPL_SIZE = 2048 * KIB
DSI_NAND_MIN = 200 * KIB * KIB
DS_FIRMWARE_SIZES = (256 * KIB, 512 * KIB)      # DS and DS Lite; iQue DS
DSI_CONSOLE = 0x57

JUNK_EXT = {".txt", ".nfo", ".diz", ".md", ".url", ".htm", ".html", ".pdf", ".jpg", ".jpeg",
            ".png", ".gif", ".bmp", ".webp", ".sfv", ".md5", ".sha1", ".log", ".xml",
            ".json", ".ini", ".lnk", ".db", ".torrent"}
JUNK_NAMES = {"thumbs.db", ".ds_store", "desktop.ini"}
UNSUPPORTED_ARCHIVES = {b"7z\xbc\xaf\x27\x1c": "7z", b"Rar!\x1a\x07": "rar"}

# [ \t] and not \s: \s crosses lines, and a file of empty lines then takes hours.
_PROD_KEYS = re.compile(r"^[ \t]*(header_key|master_key_[0-9a-f]{2}|aes_kek_generation_source)[ \t]*=[ \t]*[0-9a-f]{32,64}[ \t]*$",
                        re.IGNORECASE | re.MULTILINE)
_TITLE_KEY = re.compile(r"^[0-9a-f]{32}\s*=\s*[0-9a-f]{32}$", re.IGNORECASE)
_WIIU_KEY = re.compile(r"^[0-9a-f]{32}\s*(#.*)?$", re.IGNORECASE)
_3DS_KEYS = re.compile(r"^[ \t]*(slot0x[0-9a-f]{2}key[xyn]|generatorconstant)[ \t]*=", re.IGNORECASE | re.MULTILINE)
_3DS_FILES = {"boot9.bin", "boot9_prot.bin", "boot11.bin"}
# `<id>.nca`, `<id>.cnmt.nca`, or a folder of that name holding `00`: dumps come both ways.
_NCA = re.compile(r"(?:.*/)?([0-9a-f]{32})(?:\.cnmt)?\.nca(?:/00)?", re.IGNORECASE)
_REGIONS = {"eur": "EUR", "pal": "EUR", "usa": "USA", "us": "USA", "ntsc-u": "USA",
            "jap": "JAP", "jpn": "JAP", "jp": "JAP", "ntsc-j": "JAP"}

_3DS_REASON = "Nintendo 3DS games need no key or system file here. They must be decrypted dumps."
_PS4_REASON = "PlayStation 4 games need no system file here: the ones that run are recompiled."
_PS3_PIECE = "A piece of an installed PS3 firmware. The whole update file (PS3UPDAT.PUP) is what installs."


def md5_of(path: Path) -> str:
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "md5").hexdigest()


def is_junk(rel: str) -> bool:
    """Readme, picture, OS litter: not worth a line on the TV."""
    p = PurePosixPath(rel)
    return (p.name.lower() in JUNK_NAMES or "__MACOSX" in p.parts
            or p.name.startswith("._") or p.suffix.lower() in JUNK_EXT)


def unsupported_archive(head: bytes) -> str:
    return next((kind for magic, kind in UNSUPPORTED_ARCHIVES.items() if head.startswith(magic)), "")


def nca_id(rel: str) -> str:
    """The content id a Switch firmware piece is named by, or ""."""
    m = _NCA.fullmatch(rel)
    return m[1].lower() if m else ""


def _hit(system: str, names: list[str], label: str, **extra) -> dict:
    return {"system": system, "names": names, "label": label, **extra}


def _unneeded(system: str, label: str, reason: str) -> dict:
    return _hit(system, [], label, kind="unneeded", reason=reason)


def _by_text(name: str, text: str) -> dict | None:
    if _PROD_KEYS.search(text):
        return _hit("switch", ["prod.keys"], "Switch console keys")
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if lines and all(_TITLE_KEY.match(ln) for ln in lines):
        return _hit("switch", ["title.keys"], "Switch title keys")
    if _3DS_KEYS.search(text):
        return _unneeded("azahar", "3DS keys", _3DS_REASON)
    keys = [ln for ln in lines if not ln.startswith("#")]
    # Any md5 or PS3 disc key looks like one: the name has to say it.
    if keys and "keys" in name and all(_WIIU_KEY.match(ln) for ln in keys):
        return _hit("cemu", ["keys.txt"], "Wii U title keys")
    return None


def _ds_firmware(dsi: bool, size: int) -> dict | None:
    if dsi or size == 128 * KIB:
        return _hit("melonds", ["dsi_firmware.bin"], "Nintendo DSi or 3DS firmware",
                    note="It has no DS menu: for DS local multiplayer, add the firmware of a DS or DS Lite (256 KB).")
    if size in DS_FIRMWARE_SIZES:
        return _hit("melonds", ["firmware.bin"], "Nintendo DS firmware")
    return None


def _ds_file(stem: str, size: int, head: bytes) -> dict | None:
    # GBATEK, firmware header: "MAC" at 08h, console type at 1Dh.
    if head[8:11] == b"MAC" and size in (128 * KIB, *DS_FIRMWARE_SIZES):
        return _ds_firmware(head[0x1D] == DSI_CONSOLE, size)
    dsi = "dsi" in stem
    if "firm" in stem and size in (128 * KIB, *DS_FIRMWARE_SIZES):
        return _ds_firmware(dsi, size)
    if "nand" in stem and size >= DSI_NAND_MIN:
        return _hit("melonds", ["dsi_nand.bin"], "Nintendo DSi NAND")
    arm = "7" if "7" in stem else "9" if "9" in stem else ""
    if not arm or ("bios" not in stem and "nds" not in stem):
        return None
    if dsi and size == 64 * KIB:
        return _hit("melonds", [f"dsi_bios{arm}.bin"], f"Nintendo DSi ARM{arm} BIOS")
    if not dsi and size == (16 * KIB if arm == "7" else 4 * KIB):
        return _hit("melonds", [f"bios{arm}.bin"], f"Nintendo DS ARM{arm} BIOS")
    return None


def _gamecube_ipl(rel: str, stem: str, size: int, head: bytes) -> dict | None:
    if size != IPL_SIZE or not (stem == "ipl" or b"ArtX Inc" in head):
        return None
    folder = next((_REGIONS[p.lower()] for p in PurePosixPath(rel).parts[:-1] if p.lower() in _REGIONS), "")
    if b"PAL " in head and b"MPAL" not in head:
        regions = ["EUR"]
    else:                       # an NTSC IPL does not say which side of the Pacific
        regions = [folder] if folder else ["USA", "JAP"]
    return _hit("gamecube", [f"GC/{r}/IPL.bin" for r in regions], f"GameCube IPL ({', '.join(regions)})")


def _by_content_or_name(rel: str, size: int, head: bytes, data_has) -> dict | None:
    name = PurePosixPath(rel).name.lower()
    stem = name.rsplit(".", 1)[0]
    if size == PS1_SIZE and data_has(b"Sony Computer Entertainment Inc"):
        return _hit("duckstation", [], "PlayStation BIOS")
    if size == PS2_SIZE and data_has(b"ROMVER") and data_has(b"RESET"):
        return _hit("pcsx2", [], "PlayStation 2 BIOS")
    if hit := _gamecube_ipl(rel, stem, size, head) or _ds_file(stem, size, head):
        return hit
    if name in ("dsp_rom.bin", "dsp_coef.bin"):
        return _hit("gamecube", [f"GC/{name}"], "GameCube DSP ROM")
    if name in _3DS_FILES:
        return _unneeded("azahar", "3DS boot ROM", _3DS_REASON)
    if "gba" in stem and size == 16 * KIB:
        return _hit("gba", ["gba_bios.bin"], "Game Boy Advance BIOS")
    if size == 256 and ("sgb" in stem or "dmg" in stem or stem.startswith("gb")):
        target = "sgb_bios.bin" if "sgb" in stem else "gb_bios.bin"
        return _hit("gb", [target], "Game Boy boot ROM")
    if size == 2304 and ("cgb" in stem or "gbc" in stem):
        return _hit("gbc", ["gbc_bios.bin"], "Game Boy Color boot ROM")
    return None


def identify(rel: str, path: Path, size: int, declared_zips: dict[str, tuple[str, str]]) -> dict | None:
    """Recognise one file. `rel` is its path inside the folder or the archive;
    `declared_zips` maps an arcade set's file name to (pack id, target name)."""
    # Hashed only when a known file has that size: a PS3 update is 200 MB.
    if size in _KNOWN_SIZES and (entry := KNOWN.get(md5_of(path))):
        return _hit(entry["system"], entry["names"], PurePosixPath(entry["names"][0]).name)
    with path.open("rb") as fh:
        head = fh.read(4096)
    if head.startswith(b"SCEUF"):
        return _hit("rpcs3", [], "PlayStation 3 firmware", kind="pup")
    if head.startswith(b"\x4f\x15\x3d\x1d"):
        return _unneeded("shadps4", "PlayStation 4 module", _PS4_REASON)
    if head.startswith(b"SCE\0"):
        return _unneeded("rpcs3", "PlayStation 3 module", _PS3_PIECE)
    if nca_id(rel):
        return _hit("switch", [], "Switch firmware", kind="nca")
    zip_ = declared_zips.get(PurePosixPath(rel).name.lower())
    if zip_ and zipfile.is_zipfile(path):       # it looks for the end: half a copy has none
        return _hit(zip_[0], [zip_[1]], f"Arcade BIOS set {PurePosixPath(zip_[1]).name}")
    if size <= TEXT_MAX and b"\0" not in head:
        try:
            if hit := _by_text(PurePosixPath(rel).name.lower(), path.read_text(encoding="utf-8-sig")):
                return hit
        except UnicodeDecodeError:
            pass

    def data_has(needle: bytes) -> bool:
        return size <= PS2_SIZE and needle in path.read_bytes()

    return _by_content_or_name(rel, size, head, data_has)


_KNOWN_SIZES = {entry["size"] for entry in KNOWN.values()}
