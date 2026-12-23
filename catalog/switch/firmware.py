"""The Switch firmware its owner dropped, installed without Ryujinx's menu.

The work is only files, done here as Ryujinx's ContentManager.InstallFromZip
does it: every `<id>.nca` becomes the file `<id>.nca/00` of `registered`, which
holds one version at a time.
"""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

REGISTERED = Path("bis/system/Contents/registered")


def _is_whole(content_id: str, path: Path) -> bool:
    """A content id is the first half of its file's SHA-256."""
    with path.open("rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest().startswith(content_id)


def _installed(registered: Path) -> set[str]:
    try:
        return {p.name.split(".")[0].lower() for p in registered.iterdir()}
    except OSError:
        return set()


def install(files: dict[str, Path], ryujinx: Path, replace: bool) -> tuple[str, str]:
    """`files`: content id -> its bytes. Returns (outcome, reason)."""
    registered = ryujinx / REGISTERED
    there = _installed(registered)
    if there == set(files) and not replace:
        return "same", ""
    # Fewer pieces of this same one: it was filed before its copy was over.
    if there and not replace and not there < set(files):
        return "kept", "Another firmware is installed and was left alone."
    damaged = sum(not _is_whole(i, p) for i, p in files.items())
    if damaged:
        return "failed", f"{damaged} of its {len(files)} files are damaged. Copy the firmware again."
    work = registered.with_name("gamecore")         # the same disk: a move, not a copy
    shutil.rmtree(work, ignore_errors=True)
    old = work / "old"
    try:
        for content_id, path in files.items():
            target = work / "new" / f"{content_id}.nca" / "00"
            target.parent.mkdir(parents=True)
            shutil.copyfile(path, target)
        if registered.exists():
            registered.rename(old)
        try:
            (work / "new").rename(registered)
        except OSError:
            if old.exists():
                old.rename(registered)
            raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return ("replaced" if there else "filed"), ""
