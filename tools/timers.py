"""Timers. They live in memory, so they end when Jarvis is closed."""
from __future__ import annotations

import asyncio
import itertools
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Literal

from tools.base import Both, Problem, Result, tool
from tools.names import SURE, closeness


@dataclass
class Timer:
    number: int
    seconds: float
    label: str
    ends: float
    handle: asyncio.TimerHandle | None = field(default=None, repr=False)


class Timers:
    def __init__(self, announce: Callable[[Both], None], clock: Callable[[], float] = time.monotonic):
        self._announce, self._clock = announce, clock
        self._running: dict[int, Timer] = {}
        self._numbers = itertools.count(1)

    def set(self, seconds: float, label: str = "") -> Timer:
        t = Timer(next(self._numbers), seconds, label, self._clock() + seconds)
        t.handle = asyncio.get_running_loop().call_later(seconds, self._done, t)
        self._running[t.number] = t
        return t

    def _done(self, t: Timer) -> None:
        self._running.pop(t.number, None)
        self._announce((f"Time's up: {t.label}." if t.label else f"Your {spoken(t.seconds)[0]} timer is up.",
                        f"समय हो गया: {t.label}।" if t.label else f"{spoken(t.seconds)[1]} का टाइमर पूरा हो गया।"))

    def left(self) -> list[tuple[Timer, float]]:
        """The running timers and their remaining seconds, the next one to ring first."""
        return sorted(((t, max(0.0, t.ends - self._clock())) for t in self._running.values()), key=lambda x: x[1])

    def stop(self, number: int) -> Timer | None:
        """Stop one timer, e.g. from the app's x button."""
        t = self._running.pop(number, None)
        if t and t.handle:
            t.handle.cancel()
        return t

    def cancel(self, label: str = "") -> list[Timer]:
        gone = [t for t, _ in self.left() if not label or closeness(label, t.label) >= SURE]
        for t in gone:
            t.handle.cancel()
            del self._running[t.number]
        return gone


def spoken(seconds: float) -> Both:
    """90 -> ("1 minute 30 second", "1 मिनट 30 सेकंड"), as used in front of a noun: "a 10 minute timer"."""
    h, rest = divmod(round(seconds), 3600)
    m, s = divmod(rest, 60)
    english = " ".join(f"{n} {unit}" for n, unit in ((h, "hour"), (m, "minute"), (s, "second")) if n)
    hindi = " ".join(f"{n} {unit}" for n, unit in ((h, "घंटे"), (m, "मिनट"), (s, "सेकंड")) if n)
    return english or "0 second", hindi or "0 सेकंड"


def _plural(seconds: float) -> str:
    return re.sub(r"\b((?!1 )\d+ (?:hour|minute|second))\b", r"\1s", spoken(seconds)[0])


@tool("The time, or the date.", acts=False, final=True, when_locked=True)
def clock(ctx, about: Literal["time", "date"] = "time") -> Result:
    now = datetime.now()
    if about == "date":
        days, months = "सोमवार मंगलवार बुधवार गुरुवार शुक्रवार शनिवार रविवार".split(), \
            "जनवरी फ़रवरी मार्च अप्रैल मई जून जुलाई अगस्त सितंबर अक्टूबर नवंबर दिसंबर".split()
        return Result((f"It's {now:%A}, {now.day} {now:%B}.", f"आज {days[now.weekday()]} है, {now.day} {months[now.month - 1]}।"))
    hour, part = now.hour % 12 or 12, "सुबह" if 4 <= now.hour < 12 else "दोपहर" if 12 <= now.hour < 16 else "शाम" if 16 <= now.hour < 20 else "रात"
    if now.minute:
        return Result((f"It's {hour}:{now:%M %p}.", f"{part} के {hour} बजकर {now.minute} मिनट हुए हैं।"))
    return Result((f"It's {hour} o'clock.", f"{part} के {hour} बजे हैं।" if hour > 1 else f"{part} का 1 बजा है।"))


@tool("Set, cancel or check timers. Also for \"remind me in 20 minutes to ...\".", final=True, when_locked=True, private=("label",),
      wanted=r"timer|alarm|remind|minute|hour|second|wake me|cancel|टाइमर|अलार्म|मिनट|घंट|सेकंड|याद",
      ask=("Set a timer?", "टाइमर लगाऊँ?"), label="what it's for, e.g. \"pasta\" or \"call mum\"")
async def timer(ctx, action: Literal["set", "cancel", "check"], hours: float = 0, minutes: float = 0, seconds: float = 0, label: str = "") -> Result:
    if action == "set":
        length = hours * 3600 + minutes * 60 + seconds
        if not 1 <= length <= 24 * 3600:
            raise Problem("a timer can be one second to 24 hours long", "टाइमर एक सेकंड से 24 घंटे तक का हो सकता है")
        ctx.timers.set(length, label)
        return Result((f"{spoken(length)[0].capitalize()} timer set{f' for {label}' if label else ''}.",
                       f"{spoken(length)[1]} का टाइमर लग गया{f', {label} के लिए' if label else ''}।"))
    running = ctx.timers.left()
    if not running:
        return Result(("No timer is running.", "कोई टाइमर नहीं चल रहा।"))
    if action == "cancel":
        gone = ctx.timers.cancel(label)
        if not gone:
            raise Problem(f"there's no timer called {label}", f"{label} नाम का टाइमर नहीं है")
        return Result(("Timer cancelled." if len(gone) == 1 else f"{len(gone)} timers cancelled.",
                       "टाइमर बंद कर दिया।" if len(gone) == 1 else f"{len(gone)} टाइमर बंद कर दिए।"))
    parts = [(f"{_plural(left)} left{f' for {t.label}' if t.label else ''}", f"{spoken(left)[1]} बाक़ी{f', {t.label}' if t.label else ''}")
             for t, left in running]
    return Result((", and ".join(p[0] for p in parts) + ".", ", और ".join(p[1] for p in parts) + "।"))
