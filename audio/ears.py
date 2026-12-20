"""The listening thread.

It has two modes. Most of the time it only runs the wake-word model. After "Hey
Jarvis", or right after an answer, it records one utterance and hands it over,
then goes straight back to the wake word, so you can interrupt at any moment.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable

import numpy as np

from audio.vad import Endpointer

log = logging.getLogger("jarvis.ears")
_NEAR = 0.15   # a score this high that still didn't wake Jarvis is logged (the number only), to tune the threshold


@dataclass
class Wake:
    at: float
    score: float


@dataclass
class SpeechStarted:
    after: str


@dataclass
class _Listen:
    timeout_s: float
    after: str
    not_before: float


class Ears(threading.Thread):
    LEAD_IN_FRAMES = 15   # 1.2 s: enough to hold "Hey Jarvis"

    def __init__(self, mic, wake, endpointer: Endpointer, emit: Callable[[object], None], *,
                 listen_timeout_s: float = 6, masked: Callable[[], bool] = lambda: False,
                 without_echo: Callable[[np.ndarray, float], np.ndarray] = lambda frame, t: frame,
                 talking: Callable[[], bool] = lambda: False, threshold_while_talking: float | None = None):
        super().__init__(name="ears", daemon=True)
        self._mic, self._wake, self._end = mic, wake, endpointer
        self._emit = emit                # called from this thread; must not block
        self._timeout = listen_timeout_s
        self._masked = masked
        self._without_echo = without_echo
        self._talking = talking
        self._threshold_while_talking = threshold_while_talking or wake.threshold
        self._listening = False
        self._orders: queue.SimpleQueue[_Listen | str] = queue.SimpleQueue()
        self._quit = False
        self.last_frame: np.ndarray | None = None   # for the app's sound meter
        self._near = 0.0                             # the best score of a "Hey Jarvis" that fell short

    # --- called from other threads; applied at the next frame ---------------

    def listen(self, timeout_s: float, after: str = "follow_up", delay_s: float = 0.0) -> None:
        """Listen for one utterance without the wake word."""
        self._orders.put(_Listen(timeout_s, after, time.perf_counter() + delay_s))

    def rest(self) -> None:
        """Go back to waiting for the wake word."""
        self._orders.put("rest")

    def stop(self) -> None:
        self._quit = True

    @property
    def listening(self) -> bool:
        """Is it recording what you say, or about to?"""
        return self._listening or not self._orders.empty()

    # --- the thread ---------------------------------------------------------

    def run(self) -> None:
        recent: deque[np.ndarray] = deque(maxlen=self.LEAD_IN_FRAMES)
        not_before = 0.0
        errors = 0
        while not self._quit:
            item = self._mic.read(0.5)
            order = self._latest_order()
            if order == "rest":
                self._rest()
            elif isinstance(order, _Listen) and not self._listening:
                self._end.begin(order.timeout_s, order.after)
                self._listening, not_before = True, order.not_before
            if item is None:
                continue
            frame, t = item
            try:
                frame = self._without_echo(frame, t)
                self.last_frame = frame
                recent.append(frame)
                if self._listening:
                    if t >= not_before:
                        self._record(frame, t)
                else:
                    self._wait_for_name(frame, t, recent)
                errors = 0
            except Exception:  # noqa: BLE001  (if this thread dies, Jarvis is deaf)
                errors += 1
                log.exception("error while listening")
                self._rest()
                time.sleep(min(errors * 0.1, 2))

    def _latest_order(self) -> _Listen | str | None:
        order = None
        while True:
            try:
                order = self._orders.get_nowait()
            except queue.Empty:
                return order

    def _wait_for_name(self, frame: np.ndarray, t: float, recent: deque) -> None:
        score = self._wake.score(frame)
        needed = self._threshold_while_talking if self._talking() else self._wake.threshold
        if score < needed:
            if score >= _NEAR:
                self._near = max(self._near, score)
            elif self._near:
                log.info("almost woke (score %.2f, needs %.2f)", self._near, needed)
                self._near = 0.0
            return
        self._near = 0.0
        if self._masked():   # that was Jarvis saying its own name
            self._wake.reset()
            return
        self._end.begin(self._timeout, "wake", np.concatenate(recent))
        self._listening = True
        self._emit(Wake(t, score))

    def _record(self, frame: np.ndarray, t: float) -> None:
        was_speaking = self._end.speaking
        result = self._end.feed(frame, t)
        if self._end.speaking and not was_speaking:
            self._emit(SpeechStarted(self._end.after))
        if (draft := self._end.take_draft()) is not None:
            self._emit(draft)
        if result is not None:
            self._rest()
            self._emit(result)

    def _rest(self) -> None:
        self._listening = False
        self._wake.reset()
