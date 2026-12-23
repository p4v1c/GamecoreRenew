"""MAME's command files (`.cmd`): MAME's own command line, in the ROM folder.

`-autoboot_script` there runs a Lua script, whatever its file is called, and Lua
starts programs. The text of `-autoboot_command` can leave its quotes and do the
same. An upload never runs a program, so only a game and its media pass.
Stdlib only: the ROM scanner imports it.
"""
import re
from pathlib import Path

SUFFIX = ".cmd"
# The size of MAME's own buffer for the line.
_MAX_BYTES = 4096
# The game's media, and where the ROMs are.
_OPTION = re.compile(r"-(rp|rompath|bios|ramsize|(cart|cartridge|card|memc|memcard|cass|cassette|cdrm|cdrom"
                     r"|disc|flop|floppydisk|hard|harddisk|quik|quickload|rom|romimage)\d*)", re.IGNORECASE)


def refused(path: Path) -> bool:
    """A command file that asks for more than a game. False for any other file."""
    if path.suffix.lower() != SUFFIX:
        return False
    try:
        with path.open("rb") as f:
            line = f.read(_MAX_BYTES + 1)
    except OSError:
        return True
    # MAME splits on spaces and quotes; every quote counts as one here, so that no option hides.
    words = line.decode("latin-1").replace('"', " ").split()
    return len(line) > _MAX_BYTES or any(
        w[0] == "-" and len(w) > 1 and not _OPTION.fullmatch(w) for w in words)
