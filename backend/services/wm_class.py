"""WM_CLASS matching shared by every place that looks for a game's window."""
from __future__ import annotations

import fnmatch


def class_matches(cls, patterns) -> bool:
    """WM_CLASS against pack patterns, case-insensitive; shell globs allowed.

    Wine names a game's window after its executable ("fifa22.exe"), so a pack
    that cannot know the game in advance declares "*.exe".
    """
    if not cls:
        return False
    pats = [p.lower() for p in patterns]
    return any(fnmatch.fnmatchcase(c.lower(), p) for c in cls for p in pats)
