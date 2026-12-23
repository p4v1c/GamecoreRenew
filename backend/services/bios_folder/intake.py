"""The folder, its sub-folders and its zips, as a list of recognised files.

Zip members never reach their own path: each goes to a numbered file in the
work directory, and where it ends up is decided by what it is. Links are not
followed, and an archive that carries `..` or absolute paths loses those members.
"""
from __future__ import annotations

import errno
import os
import shutil
import stat
import zipfile
import zlib
from collections.abc import Callable
from pathlib import Path, PurePosixPath

from .identify import identify, is_junk, unsupported_archive

MAX_UNKNOWN_ROWS = 100         # a wrong folder must not bury the rest on the TV
MAX_DEPTH = 3                  # a zip in a zip in a zip; deeper is not a BIOS pack
MAX_FILES = 5000               # a Switch firmware is ~250 files
MAX_DIRECTORY = 4 << 20       # bytes of a zip's own list of members, all read in memory
MAX_FILE = 2 << 30             # a DSi NAND is 240 MB, a PS3 update 200 MB
MAX_EXPANDED = 4 << 30         # bytes one dropped archive may expand to, nested ones included
FREE_MARGIN = 1 << 30          # left on the disk, whatever an archive holds
README = "README.txt"

UNKNOWN, FAILED = "unknown", "failed"


def listing(folder: Path) -> list[tuple[str, int, int]]:
    """(relative path, size, mtime) of what was dropped, sorted. Links and
    hidden entries (a file manager's trash, this module's work) are left out."""
    out: list[tuple[str, int, int]] = []
    for root, dirs, names in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(names):
            path = Path(root, name)
            rel = path.relative_to(folder).as_posix()
            if name.startswith(".") or rel == README:
                continue
            try:
                st = path.lstat()
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode):
                out.append((rel, st.st_size, st.st_mtime_ns))
            if len(out) >= MAX_FILES:
                return out
    return out


class _Archive:
    """What one dropped archive may still take, and where its members land."""

    def __init__(self, work: Path) -> None:
        work.mkdir(parents=True)
        self.work, self.bytes, self.files = work, MAX_EXPANDED, 0

    def _extract(self, zf: zipfile.ZipFile, info: zipfile.ZipInfo) -> Path:
        self.files += 1
        if self.files > MAX_FILES:
            raise ValueError(f"It holds more than {MAX_FILES} files.")
        if shutil.disk_usage(self.work).free < info.file_size + FREE_MARGIN:
            raise OSError(errno.ENOSPC, "not enough free space to open it")
        dest = self.work / str(self.files)
        with zf.open(info) as src, dest.open("wb") as out:
            while chunk := src.read(1 << 20):
                self.bytes -= len(chunk)        # counted, because a header can lie
                if self.bytes < 0:
                    raise ValueError(f"It expands to more than {MAX_EXPANDED >> 30} GB.")
                out.write(chunk)
        return dest

    def expand(self, rel: str, path: Path) -> list[tuple[str, Path]]:
        members = []
        with path.open("rb") as fh:
            end = zipfile._EndRecData(fh)       # private, and the only look at it before all of it is read
        if end and end[zipfile._ECD_SIZE] > MAX_DIRECTORY:
            raise ValueError(f"It holds more than {MAX_FILES} files.")
        with zipfile.ZipFile(path) as zf:
            for info in zf.infolist():
                member = PurePosixPath(info.filename.replace("\\", "/"))
                if info.is_dir() or member.is_absolute() or ".." in member.parts:
                    continue
                if info.flag_bits & 1:
                    raise ValueError("It has a password. Make a zip without one, or drop the files themselves.")
                members.append((f"{rel}/{member}", self._extract(zf, info)))
        return members


def _recognise_one(rel: str, path: Path, archive: Callable[[], _Archive],
                   declared_zips: dict) -> tuple[list[dict], int]:
    """(recognised items, how many members were not), for one dropped file.
    Raises ValueError, in words for the player, on what cannot be opened."""
    found, missed = [], 0
    queue = [(rel, path, 0)]
    while queue:
        name, at, depth = queue.pop(0)
        size = at.stat().st_size
        with at.open("rb") as fh:
            head = fh.read(8)
        if hit := identify(name, at, size, declared_zips):
            found.append({"file": rel, "name": name, "path": at, "hit": hit})
        elif head.startswith(b"PK") and zipfile.is_zipfile(at):
            if depth >= MAX_DEPTH:
                raise ValueError("Zips nested too deep.")
            queue += [(r, p, depth + 1) for r, p in archive().expand(name, at)]
        elif depth == 0 and (kind := unsupported_archive(head)):
            raise ValueError(f"{kind} archives cannot be opened here. Make it a zip, or drop the files themselves.")
        elif not is_junk(name):
            missed += 1
    return found, missed


def recognise(folder: Path, files: list[tuple[str, int, int]], work: Path,
              declared_zips: dict[str, tuple[str, str]]) -> tuple[list[dict], list[dict]]:
    """(recognised, rows for the rest). A recognised item is {"file": the dropped
    file, "name": its path inside, "path": its bytes, "hit": identify()'s answer}."""
    found, rest = [], []
    for n, (rel, size, _mtime) in enumerate(files):
        made: list[_Archive] = []

        def archive(n: int = n, made: list[_Archive] = made) -> _Archive:
            if not made:
                made.append(_Archive(work / f"zip{n}"))
            return made[0]

        try:
            if size > MAX_FILE:
                raise ValueError(f"Too big for a system file (more than {MAX_FILE >> 30} GB).")
            items, missed = _recognise_one(rel, folder / rel, archive, declared_zips)
        except OSError as e:        # a full disk, a file another program holds: tried again later
            shutil.rmtree(work / f"zip{n}", ignore_errors=True)
            rest.append({"file": rel, "outcome": FAILED,
                         "reason": f"It could not be opened: {e.strerror or e}. GameCore will try again."})
            continue
        except (ValueError, zipfile.BadZipFile, RuntimeError, EOFError, zlib.error) as e:
            # RuntimeError: a compression Python lacks.
            shutil.rmtree(work / f"zip{n}", ignore_errors=True)
            reason = str(e) if type(e) is ValueError else "It could not be read. Copy it again."
            rest.append({"file": rel, "outcome": UNKNOWN, "reason": reason})
            continue
        found += items
        if missed and items:
            rest.append({"file": rel, "outcome": UNKNOWN,
                         "reason": f"{missed} other file{'s' * (missed > 1)} in it: not known to GameCore."})
        elif missed or (made and not items):
            rest.append({"file": rel, "outcome": UNKNOWN, "reason":
                         "Nothing in it is a BIOS, firmware or key file GameCore knows." if made
                         else "Not a BIOS, firmware or key file GameCore knows."})
    if len(rest) > MAX_UNKNOWN_ROWS:
        more = len(rest) - MAX_UNKNOWN_ROWS
        rest = rest[:MAX_UNKNOWN_ROWS] + [{"file": f"{more} more files", "outcome": UNKNOWN,
                                           "reason": "Not BIOS, firmware or key files GameCore knows."}]
    if len(files) >= MAX_FILES:
        rest.append({"file": "The bios folder", "outcome": UNKNOWN, "reason":
                     f"It holds more than {MAX_FILES} files. GameCore looked at the first {MAX_FILES} only."})
    return found, rest
