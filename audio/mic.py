"""Microphone input: a steady stream of 80 ms frames, 16 kHz mono int16.

Audio lives only in memory. Nothing here writes to disk.
"""
from __future__ import annotations

import logging
import queue
import time
import wave
from pathlib import Path

import numpy as np

log = logging.getLogger("jarvis.audio")

RATE = 16000
FRAME = 1280   # 80 ms
Frame = tuple[np.ndarray, float]   # samples, time the last sample was captured


class Mic:
    kind = "microphone"

    def __init__(self, device: str = "auto", raw: bool = True):
        self._device, self._raw = device, raw
        self._q: queue.Queue[Frame] = queue.Queue(maxsize=250)   # 20 s
        self._stream = None
        self._opened = self._last = time.perf_counter()
        self._sounded = 0.0
        self._raw_works = False
        self.name = "?"

    def open(self) -> None:
        import sounddevice as sd

        from audio.devices import choose, wasapi

        picked = choose("input", self._device)
        tries, raw = [], None
        if picked:
            if self._raw:
                raw = wasapi(raw=True)
                tries.append((*picked, raw))
            tries.append((*picked, wasapi()))
        tries.append((None, "Windows default", None))   # older Windows audio path: slower, works with anything
        error: Exception | None = None
        for index, name, extra in tries:
            try:
                stream = sd.InputStream(device=index, samplerate=RATE, channels=1, dtype="int16", blocksize=FRAME,
                                        latency="low", callback=self._on_audio, extra_settings=extra)
                stream.start()
            except Exception as e:  # noqa: BLE001
                error = e
                continue
            self._stream, self.name = stream, name
            self._opened = self._last = time.perf_counter()
            self._sounded = 0.0
            self._raw_works = raw is not None and extra is raw
            log.info("microphone: %s", name)
            return
        raise RuntimeError(f"no usable microphone: {error}")

    def close(self) -> None:
        stream, self._stream = self._stream, None
        if stream:
            try:
                stream.abort(ignore_errors=True)
                stream.close(ignore_errors=True)
            except Exception as e:  # noqa: BLE001  (the device may already be gone)
                log.debug("closing the mic: %s", e)

    def silent_for(self) -> float:
        """Seconds since the last frame arrived (a healthy mic sends one every 0.08 s, even in silence)."""
        return time.perf_counter() - self._last

    def dead_for(self) -> float:
        """Seconds of nothing but exact zeros. A raw mic always picks up some noise, so this means it is
        muted or blocked. (With noise processing on, zeros just mean a quiet room, so that returns 0.)"""
        return time.perf_counter() - max(self._sounded, self._opened) if self._raw_works else 0.0

    def hearing(self) -> bool:
        """Has any real sound arrived in the last second?"""
        return time.perf_counter() - self._sounded < 1

    def read(self, timeout: float = 0.5) -> Frame | None:
        try:
            return self._q.get(timeout=timeout)
        except queue.Empty:
            return None

    def _on_audio(self, data, frames, t, status) -> None:
        now = self._last = time.perf_counter()
        if data.any():
            self._sounded = now
        item = (data[:, 0].copy(), now)
        try:
            self._q.put_nowait(item)
        except queue.Full:   # nobody is listening: keep the newest audio
            try:
                self._q.get_nowait()
                self._q.put_nowait(item)
            except (queue.Empty, queue.Full):
                pass


class FileMic:
    """Plays WAV files into Jarvis instead of a real microphone, at real speed, for testing."""

    kind = "test audio"

    def __init__(self, files: list[Path], gap_s: float = 8.0, noise: float = 25.0):
        self._rng = np.random.default_rng(0)
        self._noise = noise
        parts = [np.zeros(RATE, np.int16)]
        for f in files:
            parts += [load_wav(f), np.zeros(int(gap_s * RATE), np.int16)]
        self._audio = np.concatenate(parts)
        self._pos = 0
        self._next: float | None = None
        self.name = ", ".join(Path(f).name for f in files)

    def open(self) -> None: ...

    def close(self) -> None: ...

    @property
    def finished(self) -> bool:
        return self._pos >= len(self._audio)

    def read(self, timeout: float = 0.5) -> Frame | None:
        now = time.perf_counter()
        self._next = self._next or now
        if self._next > now:
            time.sleep(self._next - now)
        t, self._next = self._next, self._next + FRAME / RATE
        chunk = self._audio[self._pos:self._pos + FRAME]
        self._pos += FRAME
        frame = self._rng.normal(0, self._noise, FRAME)   # a real room is never perfectly silent
        frame[:len(chunk)] += chunk
        return frame.clip(-32768, 32767).astype(np.int16), t


def load_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        if (w.getsampwidth(), w.getnchannels(), w.getframerate()) != (2, 1, RATE):
            raise ValueError(f"{path} must be a 16 kHz, mono, 16-bit WAV")
        return np.frombuffer(w.readframes(w.getnframes()), np.int16)
