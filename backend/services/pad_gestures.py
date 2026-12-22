"""Gestures made by holding a pad's buttons, fed evdev events by gamepad_monitor."""
import asyncio

from .gamepad_devices import EV_KEY, KEY_DOWN, KEY_RELEASE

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

    def __init__(self, fire):
        self._fire = fire                       # async callable, run on completion
        self._down: set[int] = set()
        self._task: asyncio.Task | None = None
        self._answering: asyncio.Task | None = None

    def feed(self, event) -> None:
        if event.type != EV_KEY or event.code not in CHORD_CODES:
            return
        if event.value == KEY_DOWN:
            self._down.add(event.code)
        elif event.value == KEY_RELEASE:
            self._down.discard(event.code)
        else:
            return                              # autorepeat: nothing changed hands

        if self._down == CHORD_CODES:
            if self._task is None or self._task.done():
                self._task = asyncio.create_task(self._hold())
        else:
            self.cancel()

    async def _hold(self) -> None:
        try:
            await asyncio.sleep(CHORD_HOLD_S)
        except asyncio.CancelledError:
            return
        # Re-read rather than trust the sleep: a release during it cancels the
        # task, but a cancellation that arrives late must not still fire.
        if self._down == CHORD_CODES:
            # Out of cancel()'s reach: letting go of the buttons is the end of
            # the gesture, not a request to stop half-way through its answer.
            self._answering, self._task = self._task, None
            await self._fire()

    def cancel(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self._task = None
