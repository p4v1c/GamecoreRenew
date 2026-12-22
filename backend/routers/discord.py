"""Discord: its switch in Settings, and opening it from there."""
from fastapi import APIRouter
from pydantic import BaseModel

from ..services import discord

router = APIRouter(prefix="/discord", tags=["discord"])


@router.get("")
def get_discord() -> dict:
    return discord.state()


class DiscordConfig(BaseModel):
    enabled: bool


@router.post("/config")
async def set_config(cfg: DiscordConfig) -> dict:
    return await discord.set_enabled(cfg.enabled)


@router.post("/open")
async def open_discord() -> dict:
    """Answers once Discord is on the screen, or with why it is not."""
    return await discord.show()
