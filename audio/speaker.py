"""Speaker output that starts at once and can be cut off at once.

Opening a speaker on Windows takes about a second; starting one that is already
open takes a few milliseconds. So the stream is opened at launch and left
stopped (no CPU, no battery) until there is something to play.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable

import numpy as np

log = logging.getLogger("jarvis.audio")

RATE = 22050        # both Piper voices use this
_LINGER_S = 1.0     # keep running this long after the last sound, so sentences flow
_FADE = 220         # 10 ms fade when cut off, instead of a click
_MASK_TAIL_S = 0.6


@dataclass
class _Clip:
    pcm: np.ndarray
    on_start: Callable[[], None] | None = None
    mask: bool = False   # Jarvis says its own name here: ignore the wake word meanwhile
    pos: int = 0


def to_rate(pcm: np.ndarray, rate: int, target: int = RATE) -> np.ndarray:
    if rate == target or not len(pcm):
        return pcm
    at = np.arange(0, len(pcm), rate / target)
    return np.interp(at, np.arange(len(pcm)), pcm.astype(np.float32)).astype(np.int16)


class Speaker:
    kind = "speaker"

    def __init__(self, device: str = "auto"):
        self._device = device
        self._lock = threading.Lock()        # the clips and times below
        self._control = threading.RLock()    # opening, starting and stopping the stream
        self._clips: deque[_Clip] = deque()
        self._stream = None
        self._finishing = False
        self._first_at: float | None = None
        self._ends_at = 0.0
        self._mask_until = 0.0
        self._recent = np.zeros(RATE * 2, np.int16)   # what was played lately, for echo cancellation
        self._count = 0                               # samples played since the stream last started
        self._zero_at: float | None = None            # when the first of them reached the speaker
        self.session = 0                              # changes whenever that timing starts afresh
        self.name = "?"

    # --- stream -----------------------------------------------------------

    def open(self) -> None:
        import sounddevice as sd

        from audio.devices import choose, wasapi

        picked = choose("output", self._device)
        tries = [(picked[0], picked[1], wasapi())] if picked else []
        tries.append((None, "Windows default", None))
        error: Exception | None = None
        with self._control:
            for index, name, extra in tries:
                try:
                    self._stream = sd.OutputStream(device=index, samplerate=RATE, channels=1, dtype="int16",
                                                   latency=0.06, callback=self._fill, extra_settings=extra)
                except Exception as e:  # noqa: BLE001
                    error = e
                    continue
                self.name = name
                log.info("speaker: %s", name)
                break
            else:
                raise RuntimeError(f"no usable speaker: {error}")
            if self._clips:   # reopened in the middle of a sentence: carry on
                self._start()

    def close(self) -> None:
        with self._control:
            stream, self._stream = self._stream, None
            if stream:
                try:
                    stream.abort(ignore_errors=True)
                    stream.close(ignore_errors=True)
                except Exception as e:  # noqa: BLE001
                    log.debug("closing the speaker: %s", e)

    def _start(self) -> None:
        with self._control:
            if self._stream is None:
                return
            try:
                if self._finishing or not self._stream.active:
                    self._stream.stop(ignore_errors=True)   # PortAudio needs this before a restart
                    self._finishing = False
                    self._restart_clock()
                    self._stream.start()
            except Exception as e:  # noqa: BLE001
                log.warning("the speaker did not start: %s", e)

    # --- playing ----------------------------------------------------------

    def play(self, pcm: np.ndarray, rate: int = RATE, on_start: Callable[[], None] | None = None,
             mask: bool = False) -> None:
        """Queue int16 mono audio to play after whatever is already queued."""
        if not len(pcm) or self._stream is None:
            return
        with self._lock:
            self._clips.append(_Clip(to_rate(pcm, rate), on_start, mask))
        self._start()

    def clear(self) -> None:
        """Go quiet now."""
        with self._lock:
            if self._clips:
                clip = self._clips[0]
                tail = clip.pcm[clip.pos:clip.pos + _FADE]
                self._clips.clear()
                if clip.pos and len(tail):
                    fade = (tail * np.linspace(1, 0, len(tail))).astype(np.int16)
                    self._clips.append(_Clip(fade, mask=clip.mask))

    # --- what was played, for echo cancellation -----------------------------

    def _restart_clock(self) -> None:
        self._count, self._zero_at = 0, None
        self.session += 1

    def position(self, t: float) -> int | None:
        """Which sample was (or will be) leaving the speaker at time t. None if the speaker isn't running."""
        with self._lock:
            if self._zero_at is None or self._finishing:
                return None
            return round((t - self._zero_at) * RATE)

    def played(self, start: int, n: int) -> np.ndarray:
        """n samples of what was played, from sample number start. Silence where there was nothing."""
        out = np.zeros(n, np.int16)
        with self._lock:
            size = len(self._recent)
            a, b = max(start, 0, self._count - size), min(start + n, self._count)
            if b > a:
                out[a - start:b - start] = np.take(self._recent, np.arange(a, b), mode="wrap")
        return out

    @property
    def busy(self) -> bool:
        with self._lock:
            return bool(self._clips) or time.perf_counter() < self._ends_at

    @property
    def masked(self) -> bool:
        """True while Jarvis is saying its own name, which would otherwise wake it up."""
        return time.perf_counter() < self._mask_until

    def mark(self) -> None:
        """Start timing: first_at becomes the moment the next sound reaches the speaker."""
        with self._lock:
            self._first_at = None

    @property
    def first_at(self) -> float | None:
        return self._first_at

    def _fill(self, out, frames, t, status) -> None:
        """PortAudio asks for the next few milliseconds of audio."""
        now = time.perf_counter()
        delay = min(max(t.outputBufferDacTime - t.currentTime, 0.0), 0.5)
        started, n = [], 0
        with self._lock:
            while n < frames and self._clips:
                clip = self._clips[0]
                if clip.pos == 0 and clip.on_start:
                    started.append(clip.on_start)
                take = min(frames - n, len(clip.pcm) - clip.pos)
                out[n:n + take, 0] = clip.pcm[clip.pos:clip.pos + take]
                clip.pos += take
                n += take
                if clip.mask:
                    self._mask_until = now + delay + n / RATE + _MASK_TAIL_S
                if clip.pos >= len(clip.pcm):
                    self._clips.popleft()
            if n:
                if self._first_at is None:
                    self._first_at = now + delay
                self._ends_at = now + delay + n / RATE
            idle = n == 0 and now - self._ends_at > _LINGER_S
            if idle:
                self._finishing = True
            out[n:] = 0
            if status and status.output_underflow:   # a gap we didn't make: the timing no longer holds
                self._restart_clock()
            if self._zero_at is None:
                self._zero_at = now + delay
            np.put(self._recent, np.arange(self._count, self._count + frames), out[:, 0], mode="wrap")
            self._count += frames
        for cb in started:
            cb()
        if idle:
            import sounddevice as sd

            raise sd.CallbackStop


class MuteSpeaker:
    """Takes the same time as a real speaker but makes no sound: for tests and --mute."""

    kind = "muted speaker"
    name = "muted"
    session = 0

    def position(self, t: float) -> None:
        return None   # makes no sound, so there is no echo

    def __init__(self):
        self._ends_at = 0.0
        self._mask_until = 0.0
        self._timers: list[threading.Timer] = []
        self.first_at: float | None = None
        self.played_s = 0.0

    def open(self) -> None: ...

    def close(self) -> None:
        self.clear()

    def play(self, pcm, rate=RATE, on_start=None, mask=False) -> None:
        now = time.perf_counter()
        starts = max(now, self._ends_at)
        seconds = len(pcm) / rate
        self._ends_at = starts + seconds
        self.played_s += seconds
        if self.first_at is None:
            self.first_at = starts + 0.05   # what the real speaker adds
        if mask:
            self._mask_until = self._ends_at + _MASK_TAIL_S
        if on_start:
            timer = threading.Timer(starts - now, on_start)
            timer.daemon = True
            self._timers = [x for x in self._timers if x.is_alive()] + [timer]
            timer.start()

    def clear(self) -> None:
        self._ends_at = 0.0
        for timer in self._timers:
            timer.cancel()
        self._timers = []

    def mark(self) -> None:
        self.first_at = None

    @property
    def busy(self) -> bool:
        return time.perf_counter() < self._ends_at

    @property
    def masked(self) -> bool:
        return time.perf_counter() < self._mask_until
