"""Gestures made by holding a pad's buttons, fed evdev events by gamepad_monitor."""
import asyncio

from .gamepad_devices import EV_KEY, GUIDE_CODES, KEY_DOWN, KEY_RELEASE

# BTN_SELECT and BTN_START. Held together, they are the second way out of a
# game — see ChordWatcher for why a pad needs one.
BTN_SELECT = 0x13A
BTN_START = 0x13B
CHORD_CODES = frozenset({BTN_SELECT, BTN_START})

# How long Start+Select must be held before it counts.
#
# Long enough that an emulator's own use of the two buttons cannot reach it by
# accident, short enough that somebody trying to get out does not conclude it
# is not working and let go. Both are live buttons inside a game, which is the
# whole reason this is a hold and not a chord tapped once.
CHORD_HOLD_S = 1.0

# Well past a tap, and under the double press's 1 s window: the hold is
# answered before a second press could still pair with it.
GUIDE_HOLD_S = 0.8


class ChordWatcher:
    """Start+Select, held together, as a second way back to the interface.

    Some pads report no guide button at all — neither BTN_MODE nor
    KEY_HOMEPAGE reaches the kernel — and on those the double-press gesture
    does not exist, which leaves a player with no way out of a game whatsoever.
    This is that way out.

    Held rather than tapped, because Start and Select are both live buttons
    inside a game and a tapped chord is something an emulator's own bindings
    can produce by accident; a full second of both is not. And *because* it is
    held, it needs a timer: evdev speaks only when something changes, so
    nothing else would ever come back to ask whether the second had passed.

    Per device, so the chord means one pad's two buttons — not Start on one
    pad and Select on another in a two-player living room.
    """

    codes = CHORD_CODES

    def __init__(self, fire):
        self._fire = fire                       # async callable, run on completion
        self._down: set[int] = set()
        self._task: asyncio.Task | None = None
        self._answering: asyncio.Task | None = None

    def _held(self) -> bool:
        return self._down == CHORD_CODES

    def _hold_secs(self) -> float:
        return CHORD_HOLD_S

    def feed(self, event) -> None:
        if event.type != EV_KEY or event.code not in self.codes:
            return
        if event.value == KEY_DOWN:
            self._down.add(event.code)
        elif event.value == KEY_RELEASE:
            self._down.discard(event.code)
        else:
            return                              # autorepeat: nothing changed hands

        if not self._held():
            self.cancel()
        elif event.value == KEY_DOWN and (self._task is None or self._task.done()):
            self._task = asyncio.create_task(self._hold())

    async def _hold(self) -> None:
        try:
            await asyncio.sleep(self._hold_secs())
        except asyncio.CancelledError:
            return
        # Re-read rather than trust the sleep: a release during it cancels the
        # task, but a cancellation that arrives late must not still fire.
        if self._held():
            # Out of cancel()'s reach: letting go of the buttons is the end of
            # the gesture, not a request to stop half-way through its answer.
            self._answering, self._task = self._task, None
            await self._fire()

    def cancel(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self._task = None


class GuideHold(ChordWatcher):
    """The guide button, held: Discord, and back (services/discord.py).

    Any one of its codes is enough, because a pad may report the button on two.
    """

    codes = GUIDE_CODES

    def _held(self) -> bool:
        return bool(self._down)

    def _hold_secs(self) -> float:
        return GUIDE_HOLD_S
