"""Removes Jarvis's own voice from what the microphone hears.

On laptop speakers Jarvis would otherwise drown out "Hey Jarvis" while it is
talking. But it knows exactly what it is playing, so an adaptive filter can learn
how that sounds at the microphone and subtract it. It runs only while Jarvis talks.

The filter is a partitioned-block frequency-domain Kalman filter (Enzner and Vary
2006; Kuech, Mabande and Enzner 2014). It learns within about a second, and slows
down by itself when you talk at the same time instead of "learning" your voice.
"""
from __future__ import annotations

import numpy as np

from audio.speaker import RATE as SPEAKER_RATE

MIC_RATE = 16000
BLOCK = 256             # 16 ms at 16 kHz
_SIZE = 2 * BLOCK
_KEEP = 0.998           # how steady the path from speaker to mic is assumed to be, per block


class EchoFilter:
    def __init__(self, seconds: float = 0.256, rate: int = 16000):
        self._parts = max(1, round(seconds * rate / BLOCK))
        self.reset()

    def reset(self) -> None:
        bins = BLOCK + 1
        self._played = np.zeros(_SIZE)                                # the last two blocks played
        self._spectra = np.zeros((self._parts, bins), complex)        # newest first
        self._path = np.zeros((self._parts, bins), complex)           # what the speaker sounds like at the mic
        self._doubt = np.full((self._parts, bins), 1.0)               # how unsure we are of that
        self._other = np.zeros(bins)                                  # power of everything that isn't echo

    def relearn(self) -> None:
        """The timing may have shifted a little: keep what was learned, but be ready to correct it."""
        self._doubt = np.maximum(self._doubt, np.abs(self._path) ** 2 + 1e-3)

    def process(self, played: np.ndarray, heard: np.ndarray) -> np.ndarray:
        """Both int16 and equally long (a multiple of BLOCK). Returns what was heard, minus the echo."""
        out = np.empty(len(heard))
        for i in range(0, len(heard), BLOCK):
            out[i:i + BLOCK] = self._block(played[i:i + BLOCK] / 32768.0, heard[i:i + BLOCK] / 32768.0)
        return (out * 32768.0).clip(-32768, 32767).astype(np.int16)

    def _block(self, played: np.ndarray, heard: np.ndarray) -> np.ndarray:
        self._played = np.concatenate([self._played[BLOCK:], played])
        self._spectra = np.roll(self._spectra, 1, axis=0)
        self._spectra[0] = x = np.fft.rfft(self._played)
        x = self._spectra

        echo = np.fft.irfft((self._path * x).sum(0))[BLOCK:]
        left = heard - echo
        error = np.fft.rfft(np.concatenate([np.zeros(BLOCK), left]))

        power = np.abs(x) ** 2
        uncertain = (self._doubt * power).sum(0)                      # echo we can't predict yet
        self._other = np.maximum(0.5 * self._other, np.abs(error) ** 2) if self._other.any() else np.abs(error) ** 2
        gain = self._doubt / (uncertain + 2 * self._other + 1e-10)
        path = self._path + gain * x.conj() * error
        shape = np.fft.irfft(path, axis=1)
        shape[:, BLOCK:] = 0                                          # keep it a real echo path: no wrap-around
        self._path = np.fft.rfft(shape, axis=1)
        self._doubt = (_KEEP ** 2 * (1 - 0.5 * gain * power) * self._doubt
                       + (1 - _KEEP ** 2) * np.abs(self._path) ** 2)
        return left


class EchoGuard:
    """Lines up what the speaker plays with what the mic hears, and runs the filter on it."""

    LEAD_S = 0.03   # give the filter each sound slightly before it can reach the mic, to allow for timing errors

    def __init__(self, speaker):
        self._speaker = speaker
        self._filter = EchoFilter()
        self._session = None
        self._at = 0

    def __call__(self, heard: np.ndarray, t_end: float) -> np.ndarray:
        """`t_end` is when the last sample was captured."""
        start = t_end - len(heard) / MIC_RATE + self.LEAD_S
        at = self._speaker.position(start)
        if at is None:
            self._session = None
            return heard
        if self._speaker.session != self._session:
            self._session, self._at = self._speaker.session, at
            self._filter.relearn()
        n = len(heard) * SPEAKER_RATE // MIC_RATE   # 80 ms is exactly 1280 samples at the mic, 1764 at the speaker
        played = self._speaker.played(self._at, n + 1)
        self._at += n   # from here on count samples: that is steadier than any clock
        played = np.interp(np.arange(len(heard)) * (SPEAKER_RATE / MIC_RATE), np.arange(n + 1), played)
        return self._filter.process(played, heard)
