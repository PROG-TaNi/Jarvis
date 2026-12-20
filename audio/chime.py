"""The short sound that says "I heard you, go ahead"."""
from __future__ import annotations

import numpy as np

from audio.speaker import RATE


def wake_chime(volume: float = 0.16) -> np.ndarray:
    """Two soft rising notes, about a fifth of a second."""

    def note(hz: float, seconds: float) -> np.ndarray:
        t = np.arange(int(RATE * seconds)) / RATE
        attack = np.minimum(t / 0.006, 1)
        return np.sin(2 * np.pi * hz * t) * attack * np.exp(-t * 22)

    wave = np.zeros(int(RATE * 0.22))
    for hz, at in ((660, 0.0), (990, 0.075)):
        n = note(hz, 0.145)
        start = int(at * RATE)
        wave[start:start + len(n)] += n[:len(wave) - start]
    return (wave * volume * 32767).clip(-32767, 32767).astype(np.int16)
