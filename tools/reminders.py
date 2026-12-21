"""Reminders for another day: "remind me tomorrow at 9 to call Rohan".

They are kept in data/reminders.json, so they outlast a restart, and they are shared with your phones: a reminder set on the
phone rings here, and one set here rings on the phone too, even when this laptop is off.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

from tools.base import Both, Problem, Result, short, tool
from tools.names import SURE, closeness

log = logging.getLogger("jarvis.reminders")

_MOST = 200
_LATE_S = 15 * 60   # one that was due while Jarvis was off still rings if it's at most this late


class Reminders:
    """Entries: {"id", "text", "due" (seconds since 1970), "done", "by" (the device it was set on), "at"}."""

    def __init__(self, file: Path, ring: Callable[[dict], None] = lambda item: None, clock: Callable[[], float] = time.time):
        self._file, self._ring, self._clock = file, ring, clock
        self.listeners: list[Callable[[], None]] = []
        self._handles: dict[str, asyncio.TimerHandle] = {}
        self._items = self._read()

    def _read(self) -> list[dict]:
        try:
            return [{"id": str(i["id"]), "text": str(i["text"]), "due": float(i["due"]), "done": bool(i.get("done")), "by": str(i.get("by") or "laptop"),
                     "at": float(i.get("at") or 0)} for i in json.loads(self._file.read_text(encoding="utf-8"))]
        except FileNotFoundError:
            return []
        except (OSError, ValueError, TypeError, KeyError) as e:
            log.warning("the reminders can't be read: %s", type(e).__name__)
            return []

    def all(self) -> list[dict]:
        return sorted((dict(i) for i in self._items), key=lambda i: i["due"])

    def coming(self) -> list[dict]:
        return [i for i in self.all() if not i["done"]]

    def save(self, text: str, due: float, id: str = "", by: str = "laptop", done: bool = False) -> dict:
        text = " ".join(str(text).split())[:300]
        if not text:
            raise ValueError("what should I remind you of?")
        old = next((i for i in self._items if id and i["id"] == id), None)
        if old is None:
            if len(self._items) >= _MOST:
                self._items = [i for i in self._items if not i["done"]][-_MOST + 1:]
            old = {"id": id or f"r{int(self._clock() * 1000)}{len(self._items)}"}
            self._items.append(old)
        old.update(text=text, due=float(due), done=bool(done), by=by, at=self._clock())
        self._write()
        return dict(old)

    def remove(self, ids) -> None:
        self._items = [i for i in self._items if i["id"] not in set(ids)]
        self._write()

    def _write(self) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        temp = self._file.with_suffix(".tmp")
        temp.write_text(json.dumps(self._items, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(temp, self._file)
        self.plan()
        for listener in self.listeners:
            listener()

    def find(self, said: str) -> list[dict]:
        scored = sorted(((closeness(said, i["text"]), i) for i in self.coming()), key=lambda s: -s[0])
        return [i for score, i in scored if score >= SURE * 0.8]

    # --- ringing -------------------------------------------------------------------------------------------

    def plan(self) -> None:
        """(Re)schedule the bells. Needs a running event loop; without one, nothing rings (tests, the app)."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        for handle in self._handles.values():
            handle.cancel()
        self._handles.clear()
        now = self._clock()
        for i in self.coming():
            wait = i["due"] - now
            if wait < -_LATE_S:
                continue
            if wait < 24 * 3600 * 20:   # asyncio can't wait for ever; a longer one is planned when Jarvis next starts
                self._handles[i["id"]] = loop.call_later(max(0.0, wait), self._due, i["id"])

    def _due(self, id: str) -> None:
        self._handles.pop(id, None)
        item = next((i for i in self._items if i["id"] == id and not i["done"]), None)
        if item is None:
            return
        item["done"] = True
        self._write()
        self._ring(dict(item))


def spoken_when(due: float, now: float | None = None) -> Both:
    when, today = datetime.fromtimestamp(due), datetime.fromtimestamp(now or time.time()).date()
    clock = f"{when.hour % 12 or 12}{f':{when:%M}' if when.minute else ''} {'AM' if when.hour < 12 else 'PM'}"
    days = (when.date() - today).days
    day = ("today", "आज") if days == 0 else ("tomorrow", "कल") if days == 1 else (f"on {when:%A} {when.day} {when:%B}", f"{when.day} {when:%B} को")
    return f"{day[0]} at {clock}", f"{day[1]} {clock} बजे"


def when_of(text: str) -> float:
    """"2026-12-22 09:00" (what the AI is asked to write) -> seconds since 1970."""
    text = text.strip().replace("T", " ")
    for pattern, size, hour in (("%Y-%m-%d %H:%M", 16, 0), ("%Y-%m-%d", 10, 9)):   # only a day: nine in the morning
        try:
            return datetime.strptime(text[:size], pattern).replace(hour=hour or datetime.strptime(text[:size], pattern).hour).timestamp()
        except ValueError:
            continue
    raise Problem("I didn't get when that should be", "समझ नहीं आया कि कब याद दिलाना है")


def ring_words(item: dict) -> Both:
    return f"Reminder: {item['text']}", f"याद दिलाना था: {item['text']}"


@tool("Remind the user of something at a day and time, also days ahead. It rings on the laptop and their phones.", final=True, private=("what",),
      wanted=r"remind|reminder|don'?t let me forget|yaad|याद|रिमाइंड", ask=("Set a reminder?", "रिमाइंडर लगाऊँ?"),
      what="what to remind them of, in a few words, e.g. \"call Rohan\"", when="the local date and time it's for, as YYYY-MM-DD HH:MM")
def remind(ctx, what: str, when: str) -> Result:
    due = when_of(when)
    if due < time.time() - 60:
        raise Problem("that time has already passed", "वह समय तो निकल चुका है")
    item = ctx.reminders.save(what, due, by=ctx.remote or "laptop")
    words = spoken_when(item["due"])
    return Result((f"Okay, I'll remind you {words[0]}.", f"ठीक है, {words[1]} याद दिलाया जाएगा।"), data=f"Reminder set for {when}: {short(what, 80)}")


@tool("The user's coming reminders, or cancel one.", final=True, private=("which",), ask=("Cancel the reminder?", "रिमाइंडर हटा दूँ?"),
      action="list or cancel", which="for cancel: which one, in a few words, or: all")
def reminders(ctx, action: str = "list", which: str = "") -> Result:
    coming = ctx.reminders.coming()
    if action.lower().startswith("cancel"):
        gone = coming if which.strip().lower() in ("all", "everything", "sab", "सब") else ctx.reminders.find(which)[:1]
        if not gone:
            raise Problem("I can't find that reminder", "वह रिमाइंडर नहीं मिला")
        ctx.reminders.remove(i["id"] for i in gone)
        return Result(("Cancelled." if len(gone) == 1 else f"{len(gone)} reminders cancelled.", "हटा दिया।"))
    if not coming:
        return Result(("There are no reminders.", "कोई रिमाइंडर नहीं है।"))
    return Result(data="Coming reminders:\n" + "\n".join(f"- {spoken_when(i['due'])[0]}: {i['text']} (set on the {i['by']})" for i in coming[:30]))
