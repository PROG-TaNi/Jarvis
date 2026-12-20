"""Recordings: turning an audio file, or the sound of a video, into text.

The file is read a piece at a time, so a three-hour lecture takes no more memory than a ten-minute one. Each piece is
packed small (ten minutes = 2 MB) and goes to Groq. Its free plan allows every speech model 30 minutes of sound an hour
and 2 hours a day, and the model that hears your commands keeps a part of that for you. When it's used up, the rest
waits. This laptop could do it too, but needs about as long as the recording lasts, with the fan on, so it only does
that if you ask for it.
"""
from __future__ import annotations

import asyncio
import io
import logging
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable, Iterator

import numpy as np

from brain.limits import retry_after
from stt.engines import RATE

log = logging.getLogger("jarvis.stt")

SOUND = frozenset(".mp3 .m4a .m4b .wav .flac .aac .ogg .oga .opus .wma .amr .aiff .aif .mka .3gp".split())
FILM = frozenset(".mp4 .mkv .mov .avi .webm .m4v .mpg .mpeg .wmv".split())

PIECE_S = 600            # one request to Groq
_LAPTOP_PIECE_S = 30     # short, so a command of yours never has to wait long for its turn
_QUIET_S, _SEARCH_S = 0.2, 30   # a piece ends in the quietest fifth of a second of its last half minute
_SILENCE = 60            # nothing in it is louder than this, out of 32,767
_WAIT_S = 4200           # the longest wait for Groq's allowance; a longer one means that today's is used up
_HOUR, _DAY = 3600, 86400

Told = Callable[[str, float], None]   # what it is doing now, and how much is done (0 to 1)


class NoSound(Exception):
    """This file has no sound that can be read."""


@dataclass
class Heard:
    """What is said in a recording."""
    lines: list[tuple[float, str]] = field(default_factory=list)   # (second, words)
    language: str = ""
    seconds: float = 0.0      # how much of it was listened to
    stopped: str = ""         # why it didn't get to the end: "limit", "offline", "bad_key" or "down"

    @property
    def text(self) -> str:
        return " ".join(words for _, words in self.lines)

    def paragraphs(self, every_s: float = 60) -> str:
        """The text with the time in front of every minute or so: [12:30] ..."""
        out, start = [], float("-inf")
        for at, words in self.lines:
            if at - start >= every_s:
                out.append(f"[{clock(at)}] {words}")
                start = at
            else:
                out[-1] += f" {words}"
        return "\n\n".join(out)


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


# --- reading the file ------------------------------------------------------------------------

def length(file: Path) -> float:
    """How many seconds of sound there are. Raises NoSound."""
    import av

    try:
        with av.open(str(file)) as f:
            if not f.streams.audio:
                raise NoSound(file.name)
            track = f.streams.audio[0]
            if track.duration:
                return float(track.duration * track.time_base)
            if f.duration:
                return f.duration / av.time_base
            return max((float(p.pts * p.time_base) for p in f.demux(track) if p.pts is not None), default=0.0)   # it doesn't say
    except (av.FFmpegError, OSError, ValueError) as e:
        log.info("can't read the sound of a file: %s", type(e).__name__)
        raise NoSound(file.name) from e


def pieces(file: Path, seconds: float = PIECE_S) -> Iterator[tuple[float, np.ndarray]]:
    """(the second it starts, its sound as 16 kHz mono), cut where it's quiet, so no word is cut in two."""
    most, held, n, start = int(seconds * RATE), [], 0, 0
    for block in _decoded(file):
        held.append(block)
        n += len(block)
        while n >= most:
            sound = np.concatenate(held)
            cut = _quiet_place(sound, most - int(min(_SEARCH_S, seconds / 3) * RATE), most)
            yield start / RATE, sound[:cut]
            held, n, start = [sound[cut:]], n - cut, start + cut
    if n:
        yield start / RATE, np.concatenate(held)


def _decoded(file: Path) -> Iterator[np.ndarray]:
    import av

    with av.open(str(file)) as f:
        to_mono = av.AudioResampler(format="s16", layout="mono", rate=RATE)
        for packet in f.demux(f.streams.audio[0]):
            try:
                frames = packet.decode()
            except av.error.InvalidDataError:   # a damaged spot
                continue
            for frame in frames:
                for out in to_mono.resample(frame):
                    yield out.to_ndarray().reshape(-1)
        for out in to_mono.resample(None):
            yield out.to_ndarray().reshape(-1)


def _loudness(sound: np.ndarray) -> np.ndarray:
    """One number for every fifth of a second."""
    size = int(_QUIET_S * RATE)
    blocks = sound[:len(sound) // size * size].reshape(-1, size).astype(np.float32)
    return np.sqrt((blocks ** 2).mean(axis=1))


def _quiet_place(sound: np.ndarray, start: int, end: int) -> int:
    size = int(_QUIET_S * RATE)
    return start + int(_loudness(sound[start:end]).argmin()) * size + size // 2


def is_silent(sound: np.ndarray) -> bool:
    loud = _loudness(sound)
    return not len(loud) or float(loud.max()) < _SILENCE


def packed(sound: np.ndarray) -> bytes:
    """As a small Ogg Opus file."""
    import av

    buf = io.BytesIO()
    with av.open(buf, "w", format="ogg") as f:
        track = f.add_stream("libopus", rate=RATE, layout="mono")
        track.bit_rate = 24000
        for i in range(0, len(sound), RATE):
            frame = av.AudioFrame.from_ndarray(np.ascontiguousarray(sound[None, i:i + RATE]), format="s16", layout="mono")
            frame.sample_rate, frame.pts = RATE, i
            f.mux(track.encode(frame))
        f.mux(track.encode(None))
    return buf.getvalue()


# --- from sound to text ------------------------------------------------------------------------

class Listener:
    """Keeps to the free limits by itself. They are per speech model, and count seconds of sound."""

    def __init__(self, cfg, engines, local=None, *, now: Callable[[], float] = time.time,
                 sleep: Callable[[float], Awaitable[None]] = asyncio.sleep, is_online=None):
        from brain.clients import online

        self._engines, self._local = list(engines), local
        self._hour = float(cfg.get("stt.groq.sound_per_hour_s", 1800))
        self._day = float(cfg.get("stt.groq.sound_per_day_s", 7200))
        self._keep = float(cfg.get("stt.groq.keep_for_commands_s", 600))
        self._languages = list(cfg.get("assistant.languages", ["en"]))
        self._now, self._sleep, self._online = now, sleep, is_online or online
        self._used: dict[str, deque[tuple[float, float]]] = {e.model: deque() for e in self._engines}
        self._resting: dict[str, float] = {}   # until when Groq wants a model to be left alone
        self.remembered: dict[tuple, Heard] = {}   # the last few recordings, so a second question costs nothing

    @property
    def ready(self) -> bool:
        return any(e.ready for e in self._engines)

    @property
    def laptop_ready(self) -> bool:
        return bool(self._local and self._local.ready)

    def known(self, file: Path) -> Heard | None:
        return self.remembered.get(_mark(file))

    def free_s(self) -> float:
        """How many seconds of recordings Groq would take right now, for free."""
        return sum(max(0.0, self._room(e, self._now())) for e in self._engines)

    def _room(self, engine, at: float) -> float:
        if not engine.ready or self._resting.get(engine.model, 0) > at:
            return 0.0
        used = self._used[engine.model]
        keep = self._keep if engine is self._engines[0] else 0   # the first one also hears your commands
        return min(self._hour - keep - sum(s for t, s in used if t > at - _HOUR),
                   self._day - 2 * keep - sum(s for t, s in used if t > at - _DAY))

    def _wait_for(self, seconds: float) -> float | None:
        """How long until some model has room for this much. None if that isn't today."""
        now = self._now()
        times = {now, *self._resting.values(), *(t + _HOUR + 5 for used in self._used.values() for t, _ in used)}
        return next((t - now for t in sorted(times) if now <= t <= now + _WAIT_S and any(self._room(e, t) >= seconds for e in self._engines)), None)

    async def listen(self, file: Path, seconds: float, tell: Told = lambda doing, done: None, on_laptop: bool = False) -> Heard:
        """The words of the whole recording, or of as much of it as was possible (see Heard.stopped)."""
        heard, parts = Heard(), pieces(file, _LAPTOP_PIECE_S if on_laptop else PIECE_S)
        as_language = None
        while True:
            try:
                piece = await asyncio.to_thread(next, parts, None)
            except Exception as e:  # noqa: BLE001
                if heard.seconds:
                    log.warning("the rest of the recording can't be read: %s", type(e).__name__)
                    break
                raise NoSound(file.name) from e
            if piece is None:
                break
            start, sound = piece
            took = len(sound) / RATE
            tell(f"Listening to {clock(start)} of {clock(seconds)}", min(0.99, start / max(seconds, 1)))
            if not await asyncio.to_thread(is_silent, sound):
                if on_laptop:
                    said = await self._local.transcribe(sound, as_language)
                    lines, language = [(0.0, said.text)] if said.text else [], said.language
                else:
                    lines, language, heard.stopped = await self._ask_groq(sound, took, as_language, lambda t: tell(t, min(0.99, start / max(seconds, 1))))
                    if heard.stopped:
                        break
                if language in ("ur", "urdu") and "hi" in self._languages and as_language is None:
                    as_language = "hi"   # spoken Hindi is often taken for Urdu, which has another alphabet
                    if on_laptop:
                        said = await self._local.transcribe(sound, "hi")
                        lines = [(0.0, said.text)] if said.text else []
                    else:
                        lines, _, heard.stopped = await self._ask_groq(sound, took, "hi", lambda t: None)
                        if heard.stopped:
                            break
                    language = "hi"
                heard.language = heard.language or language
                heard.lines += [(start + at, words) for at, words in lines]
            heard.seconds = start + took
        if heard.lines and not heard.stopped:
            self.remembered[_mark(file)] = heard
            while len(self.remembered) > 5:
                del self.remembered[next(iter(self.remembered))]
        return heard

    async def _ask_groq(self, sound: np.ndarray, seconds: float, language: str | None, tell: Callable[[str], None]) -> tuple[list, str, str]:
        """-> (lines, language, why it didn't work)"""
        small, hiccups = await asyncio.to_thread(packed, sound), 0
        counted = max(10.0, seconds)   # Groq counts at least ten
        while True:
            wait = self._wait_for(counted)
            if wait is None:
                return [], "", "limit"
            if wait > 0:
                log.info("waiting %.0f s for Groq's free allowance of sound", wait)
                tell(f"Groq's free limit is used up. Going on at {time.strftime('%H:%M', time.localtime(self._now() + wait))}")
                await self._sleep(wait)
                continue
            # The other models first, so the one that hears your commands stays free for them.
            engine = next(e for e in reversed(self._engines) if self._room(e, self._now()) >= counted)
            self._used[engine.model].append((self._now(), counted))
            try:
                lines, heard_in = await engine.recording(small, language)
                return lines, heard_in, ""
            except Exception as e:  # noqa: BLE001
                why = await self._note(engine, e)
                if why in ("offline", "down"):
                    hiccups += 1
                    if hiccups > 2:
                        return [], "", why
                    await self._sleep(5)
                elif why == "bad_key":
                    return [], "", why

    async def _note(self, engine, e: Exception) -> str:
        from openai import APIConnectionError, APIStatusError

        status = e.status_code if isinstance(e, APIStatusError) else None
        log.info("Groq speech-to-text (%s) couldn't do a recording: %s", engine.model, f"HTTP {status}" if status else type(e).__name__)
        if status == 429:   # more was used than is known here, e.g. before a restart
            self._resting[engine.model] = self._now() + max(30.0, retry_after(e) or 0)
            return "limit"
        if status == 401:
            return "bad_key"
        if status in (403, 404):
            self._resting[engine.model] = self._now() + _DAY
            return "limit"
        if isinstance(e, (APIConnectionError, TimeoutError)) and not await self._online():
            return "offline"
        return "down"


def _mark(file: Path) -> tuple:
    """Changes when the file does."""
    s = file.stat()
    return str(file).lower(), s.st_mtime_ns, s.st_size
