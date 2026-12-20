"""The friend in Jarvis: now and then it says something of its own accord. That it's late, that you've been sitting for hours, that
the battery is nearly empty, or how about some music.

Everything it goes by is on this laptop: the clock, the battery, and how long ago a key was pressed or the mouse moved. No AI is
asked, nothing is sent anywhere, and what you type or look at plays no part. It keeps quiet while you're in a call, a full-screen
film, a game or a presentation, and it never says more than a few things a day.
"""
from __future__ import annotations

import asyncio
import json
import logging
import random
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from core.logging_setup import log_action
from tools import hardware, win
from tools.base import Both
from vision.camera import used_by_others

log = logging.getLogger("jarvis.friend")

HOW_OFTEN = {"never": (0, 0), "sometimes": (4, 75 * 60), "often": (9, 35 * 60)}   # how many times a day, and the least time between two

# What it says, and how that feels. {name} is ", Asha" or nothing. The Hindi fits whichever voice is speaking.
LINES: dict[str, list[tuple[str, Both]]] = {
    "morning": [
        ("happy", ("Good morning{name}! Nice to have you back.", "सुप्रभात{name}! तुम्हें देखकर अच्छा लगा।")),
        ("happy", ("Morning{name}! Let's make it a good one.", "सुप्रभात{name}! आज का दिन अच्छा बनाते हैं।")),
        ("funny", ("Good morning{name}. I've been up all night, but then I always am.", "सुप्रभात{name}। मेरी तो पूरी रात जागते हुए निकली, पर वह तो रोज़ की बात है।"))],
    "late": [
        ("caring", ("It's {clock}{name}. Whatever it is, it'll still be there tomorrow. Get some sleep?", "{clock} बज गए{name}। जो भी है, कल भी रहेगा। अब सो जाओ?")),
        ("caring", ("Hey{name}, it's {clock}. Your eyes must be tired. Shall we call it a night?", "सुनो{name}, {clock} बज गए। आँखें थक गई होंगी। आज के लिए बस करें?"))],
    "very_late": [
        ("angry", ("Okay, enough{name}. It's {clock}! Close the laptop and go to bed. I mean it.", "बस, बहुत हो गया{name}। {clock} बज गए! लैपटॉप बंद करो और सो जाओ।")),
        ("angry", ("No. It's {clock}{name}, and you're still up. That is not okay. Bed, now.", "नहीं{name}। {clock} बज गए और अभी तक जाग रहे हो। यह ठीक नहीं है। अब सो जाओ।"))],
    "long": [
        ("caring", ("You've been at this for {hours}{name}. Stand up for a minute, and drink some water.", "{hours} से लगातार काम चल रहा है{name}। एक मिनट के लिए उठो, और पानी पी लो।")),
        ("caring", ("{Hours} without a break{name}. Look out of the window for a moment. I'll hold the fort.", "{hours} से कोई ब्रेक नहीं{name}। ज़रा खिड़की से बाहर देखो। यहाँ सब संभला हुआ है।")),
        ("funny", ("Fun fact{name}: legs still work after {hours} of sitting. Want to check?", "एक बात बताऊँ{name}? {hours} बैठने के बाद भी पैर चलते हैं। देख लो ज़रा?"))],
    "lunch": [
        ("caring", ("It's {clock}{name}. Have you eaten anything yet?", "{clock} बज गए{name}। कुछ खाया?")),
        ("funny", ("It's {clock}{name}. I run on electricity, but you need lunch.", "{clock} बज गए{name}। मेरा काम बिजली से चल जाता है, पर तुम्हें तो खाना चाहिए।"))],
    "evening": [
        ("happy", ("You've done plenty today{name}. Shall I put on some of your songs?", "आज काफ़ी काम हो गया{name}। तुम्हारे कुछ गाने चला दें?")),
        ("curious", ("It's a good evening for something new{name}. Want me to suggest a film?", "आज की शाम कुछ नया देखने के लिए अच्छी है{name}। कोई फ़िल्म बताएँ?")),
        ("caring", ("How was your day{name}?", "आज का दिन कैसा रहा{name}?"))],
    "battery": [
        ("warning", ("The battery is at {percent} percent{name}. Plug me in, please.", "बैटरी {percent} प्रतिशत है{name}। चार्जर लगा दो।")),
        ("funny", ("{percent} percent battery{name}. If I stop mid-sentence, you'll know why.", "बैटरी सिर्फ़ {percent} प्रतिशत है{name}। अगर बात बीच में रुक गई, तो वजह यही होगी।"))],
}
_NOT_COUNTED = frozenset(("battery", "morning"))


class Friend:
    EVERY_S = 30.0
    BREAK_S = 5 * 60     # away this long = you had a break
    LONG_S = 2 * 3600    # working this long without one
    LOW = 18             # percent

    def __init__(self, assistant, notifier, cfg, file: Path, clock: Callable[[], datetime] = datetime.now, pick=random.choice,
                 quiet: Callable[[], bool] = lambda: False):
        """`quiet`: True while the microphone is switched off, because then you want peace."""
        self._quiet = quiet
        self._assistant, self._notifier, self._cfg, self._file, self._clock, self._pick = assistant, notifier, cfg, file, clock, pick
        self._since: datetime | None = None   # how long you have been at the laptop without a break
        self._state = self._read()            # {"day", "count", "at", "kinds": {kind: when it was last said}}

    async def run(self) -> None:
        while True:
            await asyncio.sleep(self.EVERY_S)
            try:
                await self.look()
            except Exception as e:  # noqa: BLE001  (a friend who stumbles is no reason for Jarvis to fall)
                log.warning("could not look after you: %s: %s", type(e).__name__, e)

    async def look(self) -> str:
        """Is there something to say right now? Returns what kind of thing was said, or ""."""
        most, gap = HOW_OFTEN.get(self._cfg.get("friend.speaks_up", "sometimes"), HOW_OFTEN["sometimes"])
        now, idle = self._clock(), win.idle_seconds()
        if idle >= self.BREAK_S or win.locked():
            self._since = None
            return ""
        self._since = self._since or now - timedelta(seconds=idle)
        if not most or idle > 60 or self._quiet():   # over 60 s: nobody may be there to hear it
            return ""
        day = f"{now - timedelta(hours=4.5):%Y-%m-%d}"   # a day ends when you go to bed
        if self._state.get("day") != day:
            self._state = {"day": day, "count": 0, "at": self._state.get("at", 0), "kinds": {}, "said": self._state.get("said", {})}
        kind, facts = self._what(now)
        if not kind or kind not in _NOT_COUNTED and (self._state["count"] >= most or now.timestamp() - self._state["at"] < gap):
            return ""
        if await asyncio.to_thread(self._busy):
            return ""
        await self._say(kind, facts, now)
        return kind

    def _what(self, now: datetime) -> tuple[str, dict]:
        """The most important thing first. Each of them only so often."""
        said, worked = self._state["kinds"], (now - self._since).total_seconds()
        hour = now.hour + now.minute / 60
        fresh = lambda kind, again_s=None: kind not in said or again_s is not None and now.timestamp() - said[kind] > again_s   # noqa: E731
        facts = {"clock": _clock(now), "hours": _hours(worked)}
        if (b := hardware.battery()) and not b.plugged and b.percent <= self.LOW and fresh("battery", 3 * 3600):
            return "battery", facts | {"percent": b.percent}
        if 1.9 <= hour < 4.5 and worked > 40 * 60 and "late" in said and fresh("very_late"):
            return "very_late", facts
        if (hour >= 23.9 or hour < 4.5) and worked > 40 * 60 and fresh("late"):
            return "late", facts
        if 5 <= hour < 11 and fresh("morning") and not self._cfg.get("camera.greet", False):   # the camera says hello already
            return "morning", facts
        if 13.25 <= hour < 15 and worked > 75 * 60 and fresh("lunch"):
            return "lunch", facts
        if worked > self.LONG_S and 6 <= hour < 23.5 and fresh("long", self.LONG_S):
            return "long", facts
        if 18.5 <= hour < 22 and worked > 20 * 60 and fresh("evening"):
            return "evening", facts
        return "", {}

    def _busy(self) -> bool:
        """In a call, or something fills the screen: no time for a chat."""
        return win.screen_is_taken() or used_by_others("microphone")

    async def _say(self, kind: str, facts: dict, now: datetime) -> None:
        name = str(self._cfg.get("assistant.user_name", "") or "").strip()
        last = self._state.setdefault("said", {}).get(kind)
        choices = [n for n in range(len(LINES[kind])) if n != last] or [0]
        n = self._pick(choices)
        feels, (english, hindi) = LINES[kind][n]
        facts = facts | {"name": f", {name}" if name else ""}
        hours_en, hours_hi = facts.get("hours", ("", ""))
        clock_en, clock_hi = facts.get("clock", ("", ""))
        words = (english.format(**facts | {"hours": hours_en, "Hours": hours_en[:1].upper() + hours_en[1:], "clock": clock_en}), hindi.format(**facts | {"hours": hours_hi, "Hours": hours_hi, "clock": clock_hi}))
        aloud = not await hardware.is_playing() and self._assistant.chat_up(words, feels)
        if not aloud:   # music or a film is on, or someone is talking: then just in writing
            self._notifier.show(words[self._assistant.speaks_hindi])
        self._state["kinds"][kind] = self._state["at"] = now.timestamp()
        self._state["said"][kind] = n
        self._state["count"] += kind not in _NOT_COUNTED
        self._write()
        log_action("spoke_up", about=kind, how="aloud" if aloud else "in writing")

    def _read(self) -> dict:
        try:
            state = json.loads(self._file.read_text(encoding="utf-8"))
            return state if isinstance(state.get("kinds"), dict) else {}
        except (OSError, ValueError, AttributeError):
            return {}

    def _write(self) -> None:
        try:
            self._file.parent.mkdir(parents=True, exist_ok=True)
            self._file.write_text(json.dumps(self._state), encoding="utf-8")
        except OSError as e:
            log.warning("could not write %s: %s", self._file.name, type(e).__name__)


def _clock(now: datetime) -> Both:
    """ "half past one": only roughly, the way people say it."""
    hour, half = now.hour, 15 <= now.minute < 45
    if now.minute >= 45:
        hour += 1
    h = (hour - 1) % 12 + 1
    words = "one two three four five six seven eight nine ten eleven twelve".split()[h - 1]
    hindi = "एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह".split()[h - 1]
    if not half:
        return ("midnight" if hour % 24 == 0 else f"{words} o'clock" if 5 <= hour % 24 < 24 else f"{words} in the morning"), f"रात के {hindi}" if hour % 24 < 5 else hindi
    return f"half past {words}", {1: "डेढ़", 2: "ढाई"}.get(h, f"साढ़े {hindi}")


def _hours(seconds: float) -> Both:
    halves = max(2, int(seconds / 1800))
    n, half = halves // 2, halves % 2
    words = "one two three four five six seven eight nine ten".split()[min(n, 10) - 1]
    hindi = "एक दो तीन चार पाँच छह सात आठ नौ दस".split()[min(n, 10) - 1]
    if half:
        return f"{words} and a half hours", {1: "डेढ़ घंटे", 2: "ढाई घंटे"}.get(n, f"साढ़े {hindi} घंटे")
    return ("an hour" if n == 1 else f"{words} hours"), f"{hindi} घंटे"


class Suggestions:
    """When an answer may end with an idea of Jarvis's own. Not every time: a friend who always has a tip is tiring."""
    CHANCE, REST_TURNS, REST_S = 0.34, 3, 8 * 60

    def __init__(self, cfg, clock: Callable[[], float] = time.monotonic, chance: Callable[[], float] = random.random):
        self._cfg, self._now, self._chance = cfg, clock, chance
        self._turns, self._at = 0, float("-inf")

    def now(self) -> bool:
        """Ask once per answer."""
        self._turns += 1
        often = self._cfg.get("friend.speaks_up", "sometimes")
        rest_turns, rest_s, chance = (2, 4 * 60, 0.5) if often == "often" else (self.REST_TURNS, self.REST_S, self.CHANCE)
        if often == "never" or self._turns <= rest_turns or self._now() - self._at < rest_s or self._chance() >= chance:
            return False
        self._turns, self._at = 0, self._now()
        return True
