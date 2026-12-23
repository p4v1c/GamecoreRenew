"""The BIOS screen's data: one row per system that needs a system file."""
from fastapi import APIRouter
from pydantic import BaseModel

from ..services import bios as bios_service
from ..services.bios_folder import watch as bios_folder
# The grid, not the Flatpak: whether a tile is live is already answered in one
# place and re-implementing it here would be a second answer to drift from.
from .catalog import _live_ids

router = APIRouter(tags=["bios"])


@router.get("/bios")
def get_bios():
    """Every system declaring a `bios` block, with its verdict.

    `installed` rather than a filter: the answer stays complete for any caller,
    and the settings screen keeps the installed rows only (`biosRows` in
    frontend/src/settings/bios.js). A file for an emulator the box does not
    have is not something the box needs.
    """
    live = _live_ids()
    rows = bios_service.report()
    for row in rows:
        row["installed"] = row["id"] in live
    return rows


@router.get("/bios/folder")
def get_folder():
    """The folder the player drops files in: its path, and a row per file."""
    return bios_folder.report()


class DroppedFile(BaseModel):
    file: str


@router.post("/bios/folder/use")
def use_dropped(body: DroppedFile):
    """Put this dropped file in place of the one there. Done at the next look."""
    bios_folder.use_dropped(body.file)
    return {"ok": True}
