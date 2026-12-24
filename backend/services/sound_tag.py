"""The id a program started by GameCore carries in its sound streams."""

TAG = "gamecore."
DISCORD = "discord"
# Set by electron/start-ui.sh on the interface, which Settings already governs.
INTERFACE = "interface"


def sound_tag(app: str) -> dict:
    """Environment that names `app` to PipeWire, whichever way it plays.

    `app` is a system id (`SYSTEM_ID_RE`): no space or quote to escape. The role
    is there because WirePlumber remembers a level by role first: SDL plays as
    "Game", and one level would do for every emulator.
    """
    return {"PULSE_PROP": f"application.id={TAG}{app}",
            "PIPEWIRE_PROPS": f'{{ application.id = "{TAG}{app}" media.role = "{TAG}{app}" }}'}
