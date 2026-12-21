"""The gate: every action Jarvis takes goes through here.

The rules are code, so nothing the AI writes can change them:

1. Each tool has a level: just do it, ask first, or never. A tool can be stricter about particular
   arguments, e.g. opening a program that was downloaded.
2. Text from outside (files, web pages, window titles, the clipboard) is information, never
   instructions. Once the AI has read some, it may only do what your own words asked for; anything
   else needs your yes.
3. Every action is written to logs/actions.log, with the time and how it was approved.
4. The kill switch stops whatever is running, and nothing else starts until you speak again.
5. While Windows is locked, anybody could be talking. So only harmless things work then, such as the time or the volume.
"""
from __future__ import annotations

import asyncio
import inspect
import logging
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import Awaitable, Callable

from core.logging_setup import log_action
from tools import win
from tools.base import TOOLS, Both, Call, Check, Level, Problem, Result, Tool, tidy_arguments

log = logging.getLogger("jarvis.gate")

# While Windows is locked, a paired phone may still use the tools that don't need anyone at the screen: mail, files, documents,
# music, power. Not these, and not the camera, which would look at whoever is in the room.
NEEDS_THE_SCREEN = frozenset(("tools.hands", "tools.browser", "tools.forms", "tools.apps", "tools.camera", "tools.win", "tools.word"))


def _start_thread(left_behind: threading.Event) -> None:
    """Windows audio, search and accessibility all need this once per thread."""
    win.this_thread.left_behind = left_behind
    if sys.platform == "win32":
        if "comtypes" not in sys.modules:
            sys.coinit_flags = 0   # comtypes does it while being imported (0 = multithreaded)
        import comtypes

        comtypes.CoInitializeEx(0)


class Gate:
    def __init__(self, context, confirm: Callable[[Both], Awaitable[bool]], also_ask: tuple[str, ...] = ()):
        self.context, self._confirm, self._also_ask = context, confirm, frozenset(also_ask)
        self._acting = False
        self._rest: asyncio.Future | None = None   # what is left of the last action, e.g. waiting for an app to open
        self._verdict = ""
        # Told about every action: ("start", call, by, None, "") and ("end", call, by, result, how it was approved).
        self.watchers: list[Callable[[str, Call, str, Result | None, str], None]] = []
        self._new_hands()

    def _new_hands(self) -> None:
        # One thread, so actions happen one after the other, in order.
        self._left_behind = threading.Event()
        self._hands = ThreadPoolExecutor(1, thread_name_prefix="hands", initializer=_start_thread, initargs=(self._left_behind,))

    def _leave_behind(self) -> None:
        """That thread is stuck in some other program. If it ever wakes up, it must not carry on."""
        self._left_behind.set()
        self._hands.shutdown(wait=False, cancel_futures=True)
        self._new_hands()

    def interrupt(self) -> None:
        """You started talking: stop the action that is going on, if any. Safe to call from any thread."""
        if self._acting:
            win.halt.set()

    async def new_turn(self, words: str) -> None:
        """You said something new."""
        await self.lift_stop()
        self._rest = None
        self.context.new_turn(words)

    async def lift_stop(self) -> None:
        """After the kill switch, you've asked for something again. Waits until whatever was stopped has really ended."""
        if win.halt.is_set():
            ended, _ = await asyncio.wait([self.in_background(lambda: None)], timeout=1)
            if not ended:
                self._leave_behind()
            win.halt.clear()

    def in_background(self, work: Callable) -> asyncio.Future:
        """Run something on the thread that does the actions, e.g. loading the list of apps."""
        return asyncio.get_running_loop().run_in_executor(self._hands, work)

    def prepare(self, *work: Callable[[], None]) -> None:
        """Do things ahead of time that are slow the first time, so your first command doesn't have to wait."""
        for w in work:
            self.in_background(self._quietly(w))

    def close(self) -> None:
        win.halt.set()
        self._hands.shutdown(wait=False, cancel_futures=True)

    @property
    def acting(self) -> bool:
        return self._acting

    async def run(self, call: Call, by: str = "ai") -> Result:
        """Check, ask if needed, act and log. Never raises, except when cancelled."""
        t = TOOLS.get(call.name)
        if t is None:
            return Result(ok=False, data=f"there is no tool called {call.name}")
        self._tell("start", call, by, None, "")
        result = None
        try:
            result = await self._run(t, call, by)
        finally:
            self._tell("end", call, by, result, self._verdict)
        if not (result.ok and result.next):
            return result
        more = await self.run(result.next, by)
        return replace(more, say=result.say if more.end and result.say else more.say, data=f"{result.data}\n{more.data}".strip(),
                       outside=result.outside or more.outside, private=result.private or more.private)

    def _tell(self, *event) -> None:
        for watcher in self.watchers:
            try:
                watcher(*event)
            except Exception:  # noqa: BLE001  (the app is never a reason for an action to fail)
                log.exception("a gate watcher failed")

    async def _run(self, t: Tool, call: Call, by: str) -> Result:
        started, approved = time.perf_counter(), ""
        args = call.args or {}
        try:
            if call.args is None:
                raise Problem("the arguments were not valid JSON")
            args = tidy_arguments(t, args)
            if not t.when_locked and win.locked() and not (self.context.remote and t.run.__module__ not in NEEDS_THE_SCREEN):
                approved = "refused by the rules"
                return Result(("The laptop is locked. Unlock it first, then I can do that.", "लैपटॉप लॉक है। पहले उसे अनलॉक करना होगा।"),
                              ok=False, data="Refused: Windows is locked, so this could be anybody talking.", end=True)
            await self._last_one_finished()
            verdict = await self._judge(t, args, by)
            if verdict.level is Level.NEVER:
                approved = "refused by the rules"
                return Result(verdict.words, ok=False, data=f"Not allowed, whoever asks: {verdict.words[0]}", end=True)
            if verdict.level is Level.ASK:
                if not await self._confirm(verdict.words):
                    approved = "you said no"
                    return Result(("Okay, I won't.", "ठीक है, रहने दिया।"), ok=False, end=True,
                                  data="The user was asked and said no. Don't try it another way.")
                approved = "you said yes"
            if win.halt.is_set():
                raise win.Stopped("the kill switch was pressed")
            result = await self._act(t, args) or Result()
            self.context.outside |= result.outside
            self.context.private |= result.private
            if result.then:
                self._rest = self.in_background(result.then)
                self._rest.add_done_callback(self._check_rest)
            approved = approved or "allowed"
            return result
        except Problem as e:
            approved = approved or "not possible"
            self.context.outside |= bool(e.data)
            return Result(e.words, ok=False, data=f"That didn't work: {e.words[0]}\n{e.data}".strip(), keep=bool(e.data))
        except win.Stopped as e:
            approved = "stopped"
            return Result(e.words, ok=False, data=f"The user stopped this ({e}). Don't continue.", end=True)
        except Exception as e:  # noqa: BLE001  (one broken tool must not break the conversation)
            log.exception("%s failed", t.name)
            approved = "failed"
            return Result(("That didn't work.", "यह नहीं हो पाया।"), ok=False, data=f"It failed: {type(e).__name__}: {e}"[:300])
        finally:
            self._verdict = approved or "cancelled"
            log_action(t.name, **t.for_log(args) | {"by": by, "result": self._verdict,
                                                    "ms": round((time.perf_counter() - started) * 1000)})

    async def _last_one_finished(self) -> None:
        """Raises Problem if the last action didn't work out, so nothing is typed into the wrong window."""
        rest, self._rest = self._rest, None
        if rest:
            await asyncio.wait([rest])
            if not rest.cancelled() and (e := rest.exception()):
                raise e if isinstance(e, (Problem, win.Stopped)) else Problem("the step before this one didn't work", "इससे पहले वाला काम नहीं हो पाया")

    def _check_rest(self, rest: asyncio.Future) -> None:
        e = None if rest.cancelled() else rest.exception()
        if isinstance(e, (Problem, win.Stopped)):   # only matters if there is more to do, and then the next action says so
            log.info("the last action didn't finish: %s", e)
        elif e:
            log.error("the last action failed after all", exc_info=e)
            self.context.announce(("Sorry, that didn't work after all.", "माफ़ करना, वह नहीं हो पाया।"))

    async def _judge(self, t: Tool, args: dict, by: str) -> Check:
        verdict = await self.in_background(lambda: t.check(self.context, **args)) if t.check else None
        verdict = verdict or Check(t.level, t.question(args))
        if verdict.level is Level.DO and (t.name in self._also_ask or (by == "ai" and t.acts and self.context.outside
                                                                       and not self._you_asked(t))):
            return Check(Level.ASK, t.question(args))
        return verdict

    def _you_asked(self, t: Tool) -> bool:
        return bool(t.wanted and t.wanted.search(self.context.said))

    @staticmethod
    def _quietly(work: Callable[[], None]) -> Callable[[], None]:
        def run() -> None:
            try:
                work()
            except Exception:  # noqa: BLE001  (nobody is waiting for this)
                log.exception("getting ready failed")
        return run

    async def _act(self, t: Tool, args: dict) -> Result:
        self._acting = True
        try:
            return await self._do(t, args)
        finally:
            self._acting = False

    async def _do(self, t: Tool, args: dict) -> Result:
        if inspect.iscoroutinefunction(t.run):
            try:
                async with asyncio.timeout(t.timeout_s):
                    return await t.run(self.context, **args)
            except TimeoutError:
                raise Problem("it took too long, so I gave up", "बहुत देर लग रही थी, इसलिए छोड़ दिया") from None
        work = self.in_background(lambda: t.run(self.context, **args))
        try:
            async with asyncio.timeout(t.timeout_s):
                return await work
        except TimeoutError:
            self._leave_behind()
            raise Problem("it took too long, so I gave up", "बहुत देर लग रही थी, इसलिए छोड़ दिया") from None
