"""Working out whether you are at the laptop, with as little camera as possible.

Touching the keyboard, mouse or touchpad means you're here, so while you work the camera stays off. Only when you
haven't touched anything for a while does Jarvis take a glance. Seeing your face ends the glance, usually within a second.

Everything here is plain logic. It is told the time, how long nothing was touched, and what the camera saw.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Sight(Enum):
    """What one look through the camera showed."""
    SOMEONE = "someone"      # a face, but not (or not yet) known to be yours
    YOU = "you"
    NOBODY = "nobody"
    UNCLEAR = "unclear"      # too dark, the cover is closed, or another program has the camera


@dataclass(frozen=True)
class Plan:
    look: bool = False       # is the camera needed now?
    wait_s: float = 2.0      # when to think again
    who: bool = False        # should the face be compared with yours?
    event: str = ""          # "leaving" (about to lock), "left" (lock now), "back" (you are here again)
    away_s: float = 0.0      # with "back": how long you were gone


class Presence:
    GLANCE_S = 15.0          # start looking this long before the limit
    WARN_S = 8.0             # say "about to lock" this long before the limit
    RECOGNISE_S = 8.0        # someone sat down: how long to try to tell who it is
    GREET_AFTER_S = 120.0    # shorter absences don't get a "welcome back"
    ASLEEP_S = 60.0          # a gap this long between two looks at the clock means the laptop was asleep

    def __init__(self, now: float, limit_s: float = 60.0):
        self.limit_s = limit_s
        self.lock = False            # lock Windows when you've left
        self.greet = False           # greet you when you're back
        self.look_for_return_s = 600.0   # after you left, keep looking this long; later, the first touch will do
        self.here = False            # nobody has been seen yet, so the first time counts as coming back
        self._last_here = now
        self._left_at: float | None = None       # None = since before Jarvis was started
        self._came_back_at: float | None = None  # someone is back, but it isn't clear yet who
        self._warned = False
        self._last_step = now

    @property
    def on(self) -> bool:
        return self.lock or self.greet

    def step(self, now: float, idle_s: float, locked: bool, sight: Sight | None = None) -> Plan:
        """Call this again after `wait_s`, or with what the camera saw if `look` was set."""
        slept, self._last_step = now - self._last_step > self.ASLEEP_S + 10, now
        if slept and self.here:
            self._leave(self._last_here)
        touched = now - idle_s
        return self._while_here(now, touched, locked, sight) if self.here else self._while_away(now, touched, locked, sight)

    def seen(self, now: float) -> None:
        """You're here: something else noticed, such as hand control."""
        self.here, self._last_here, self._last_step, self._came_back_at, self._warned = True, now, now, None, False

    def _leave(self, at: float) -> None:
        self.here, self._left_at, self._came_back_at = False, at, None

    def _while_here(self, now: float, touched: float, locked: bool, sight: Sight | None) -> Plan:
        if sight in (Sight.SOMEONE, Sight.YOU):
            self._last_here = now
        elif sight is Sight.UNCLEAR:
            self._last_here = now   # it can't tell, and locking you out by mistake is worse than not locking
        self._last_here = max(self._last_here, touched)
        quiet = now - self._last_here
        glance_at = max(self.limit_s - self.GLANCE_S, self.limit_s / 3)
        if quiet < glance_at:
            self._warned = False
            return Plan(wait_s=min(glance_at - quiet + 0.1, 20.0))
        if quiet >= self.limit_s:
            self._leave(self._last_here)
            return Plan(wait_s=1.0, event="left" if self.lock and not locked else "")
        if locked:   # already locked, so there is nothing to look for
            return Plan(wait_s=2.0)
        warn = self.lock and not self._warned and self.limit_s - quiet <= self.WARN_S
        self._warned |= warn
        return Plan(look=True, wait_s=1.0, event="leaving" if warn else "")

    def _while_away(self, now: float, touched: float, locked: bool, sight: Sight | None) -> Plan:
        away_since = self._left_at if self._left_at is not None else float("-inf")
        is_touched = touched > max(away_since, self._last_here) + 0.5 or self._left_at is None and now - touched < 10
        if not self.greet:   # nobody to greet: a touch is all it takes to be back
            if is_touched or sight in (Sight.SOMEONE, Sight.YOU):
                return self._back(now, "")
            return Plan(wait_s=1.5)
        if sight is Sight.YOU:
            return self._back(now, "back" if now - away_since >= self.GREET_AFTER_S else "", now - away_since)
        if self._came_back_at is None and (is_touched or sight is Sight.SOMEONE):
            self._came_back_at = now
        if self._came_back_at is not None:
            if now - away_since < self.GREET_AFTER_S or now - self._came_back_at > self.RECOGNISE_S or sight is Sight.UNCLEAR:
                # Only a short absence, or a stranger, or too dark to tell: nothing to say.
                return self._back(now, "")
            return Plan(look=True, wait_s=0.5, who=True)
        if self._left_at is not None and now - self._left_at < self.look_for_return_s and sight is not Sight.UNCLEAR:
            return Plan(look=True, wait_s=1.5, who=True)
        return Plan(wait_s=1.0)

    def _back(self, now: float, event: str, away_s: float = 0.0) -> Plan:
        self.seen(now)
        return Plan(wait_s=2.0, event=event, away_s=away_s)


class LookAway:
    """Pauses what's playing when you look away, and goes on when you look back."""

    AWAY_S, BACK_S = 3.0, 0.6
    GIVE_UP_S = 300.0   # you're not coming back soon, so stop watching
    CATCH_UP_S = 2.0    # right after a pause, the player may still say that it's playing

    def __init__(self):
        self._since: float | None = None     # since when you've been looking away, or back
        self._paused_at: float | None = None

    @property
    def paused(self) -> bool:
        """Did Jarvis pause it?"""
        return self._paused_at is not None

    def step(self, now: float, facing: bool | None, playing: bool) -> str:
        """facing: None = it can't tell. Returns "pause", "play" or ""."""
        if self.paused and (playing and now - self._paused_at > self.CATCH_UP_S or now - self._paused_at > self.GIVE_UP_S):
            self._paused_at = None   # you pressed play yourself, or left
        wanted = facing is True if self.paused else facing is False and playing
        if not wanted:
            self._since = None
            return ""
        self._since = now if self._since is None else self._since
        if now - self._since < (self.BACK_S if self.paused else self.AWAY_S):
            return ""
        self._since = None
        if self.paused:
            self._paused_at = None
            return "play"
        self._paused_at = now
        return "pause"
