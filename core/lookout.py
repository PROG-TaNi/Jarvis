"""What Jarvis does about what it sees: lock the laptop when you leave, say hello when you're back, pause a film while you
look away, and tell you when hand control ends or the camera has a problem.

The camera thread (vision/eyes.py) only reports what happens. All of it is dealt with here, on Jarvis's event loop.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import time
from typing import Callable

from core.lines import welcome
from core.logging_setup import log_action
from tools import hardware, win
from vision.camera import WHY
from vision.eyes import as_sentence

log = logging.getLogger("jarvis.lookout")


class Lookout:
    QUIET_S = 120.0               # no second hello within this time
    PLAYING_S = 3.0               # how often to ask Windows whether something is playing
    SAME_PROBLEM_S = 6 * 3600.0   # don't go on about a closed camera cover

    def __init__(self, eyes, assistant, notifier, hub=None, clock: Callable[[], float] = time.monotonic):
        """Make this on the event loop, before the eyes start."""
        self._eyes, self._assistant, self._notifier, self._hub, self._clock = eyes, assistant, notifier, hub, clock
        self._loop = asyncio.get_running_loop()
        self._greeted_at = clock()   # starting up came with a hello
        self._told: dict[str, float] = {}
        self._working: set[asyncio.Task] = set()
        eyes.plugged = _plugged
        eyes.listeners.append(self._heard)

    def _heard(self, event: str, data: dict) -> None:
        """Called on the camera's thread."""
        try:
            self._loop.call_soon_threadsafe(self._handle, event, data)
        except RuntimeError:   # Jarvis is closing
            pass

    def _handle(self, event: str, data: dict) -> None:
        try:
            getattr(self, f"_on_{event}")(**data)
        except Exception:  # noqa: BLE001
            log.exception("could not deal with %r from the camera", event)

    # --- are you there? ---------------------------------------------------------------------------------------

    def _on_leaving(self, away_s: float = 0) -> None:
        self._notifier.show("I don't see you any more, so I'll lock the laptop in a few seconds. Touch the mouse or look at the camera to stop that.")

    def _on_left(self, away_s: float = 0) -> None:
        hardware.lock()
        log_action("power", action="lock", by="camera", result="done")

    def _on_back(self, away_s: float) -> None:
        now, name = self._clock(), str(self._assistant.context.cfg.get("assistant.user_name", "") or "").strip()
        if now - self._greeted_at >= self.QUIET_S and self._assistant.greet(welcome(away_s, name)):
            self._greeted_at = now
            log_action("greeted", by="camera")

    # --- looking away -------------------------------------------------------------------------------------------

    def _on_pause(self) -> None:
        self._later(self._media("pause"))

    def _on_play(self) -> None:
        self._later(self._media("play"))

    async def _media(self, order: str) -> None:
        done = await hardware.media(order)
        log_action("media", action=order, by="camera", result="done" if done else "failed")

    async def run(self) -> None:
        """While "pause when I look away" is on, keep asking Windows whether anything is playing."""
        while True:
            playing = False
            if self._eyes.is_on("pause") and not win.locked():
                try:
                    playing = await hardware.is_playing()
                except Exception as e:  # noqa: BLE001
                    log.debug("can't tell whether something is playing: %s", e)
            if playing != self._eyes.playing:
                self._eyes.playing = playing
            await asyncio.sleep(self.PLAYING_S)

    # --- hand control ----------------------------------------------------------------------------------------------

    def _on_hands_on(self) -> None: ...   # whoever switched it on hears about it already

    def _on_hands_off(self, why: str) -> None:
        log_action("hand_control", on=False, why=why, by="you" if why in ("palm", "stopped") else "camera")
        if why == "palm" and not self._assistant.greet(("Hand control is off.", "हैंड कंट्रोल बंद।")):
            self._notifier.show("Hand control is off.")
        elif why == "no hand":
            self._notifier.show("Hand control is off, because I haven't seen a hand for a while.")

    # --- the camera itself --------------------------------------------------------------------------------------------

    def _on_problem(self, why: str) -> None:
        """Some feature can't work right now. A video call isn't worth a message, and you don't need to hear the rest twice."""
        now = self._clock()
        if why != "busy" and now - self._told.get(why, float("-inf")) > self.SAME_PROBLEM_S:
            self._told[why] = now
            self._notifier.show(as_sentence(WHY[why][0]))

    def _on_status(self, status: dict) -> None:
        if self._hub:
            self._hub.send({"type": "camera", "item": status})

    def _on_frame(self, jpeg: bytes, **seen) -> None:
        if self._hub:
            self._hub.send({"type": "frame", "jpeg": base64.b64encode(jpeg).decode(), **seen})

    def _later(self, work) -> None:
        task = asyncio.ensure_future(work)
        self._working.add(task)
        task.add_done_callback(self._done)

    def _done(self, task: asyncio.Task) -> None:
        self._working.discard(task)
        if not task.cancelled() and (e := task.exception()):
            log.warning("that didn't work: %s: %s", type(e).__name__, e)


def _plugged() -> bool:
    battery = hardware.battery()
    return battery is None or battery.plugged
