"""Deciding when you start and stop talking.

SileroVad gives a speech probability for every 32 ms. Endpointer turns those into
one complete utterance: it waits for speech, keeps a little audio from just before
it, and finishes after a short silence. It only runs while Jarvis is listening.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np
import onnxruntime as ort

WINDOW = 512            # samples per probability (32 ms at 16 kHz)
WINDOW_MS = 32
_CONTEXT = 64
_TAIL = 6               # windows (~200 ms) kept after the last voice


class SileroVad:
    """Silero VAD v6, streaming: each window also sees the last 4 ms of the one before."""

    def __init__(self, model_file):
        so = ort.SessionOptions()
        so.intra_op_num_threads = so.inter_op_num_threads = 1
        self._s = ort.InferenceSession(str(model_file), sess_options=so, providers=["CPUExecutionProvider"])
        self.reset()

    def reset(self) -> None:
        self._h = np.zeros((1, 1, 128), np.float32)
        self._c = np.zeros((1, 1, 128), np.float32)
        self._ctx = np.zeros(_CONTEXT, np.float32)

    def __call__(self, window: np.ndarray) -> float:
        w = window.astype(np.float32) / 32768.0
        p, self._h, self._c = self._s.run(
            None, {"input": np.concatenate([self._ctx, w])[None], "h": self._h, "c": self._c})
        self._ctx = w[-_CONTEXT:]
        return float(np.ravel(p)[0])


@dataclass
class Utterance:
    audio: np.ndarray        # int16, 16 kHz mono; kept in memory only
    speech_end: float        # when you stopped talking (monotonic seconds)
    decided_at: float        # when Jarvis was sure you had finished
    voiced_ms: int           # how much of it was actually speech
    confidence: float        # average speech probability of the voiced parts, 0..1
    after: str = "wake"      # why Jarvis was listening: "wake", "again", "follow_up", "answer" or "dictation"
    key: tuple[int, int] = (0, 0)   # same as a Draft's key if that draft already holds all of this
    with_name: bool = False  # you didn't pause after "Hey Jarvis", so it is part of the recording

    @property
    def seconds(self) -> float:
        return len(self.audio) / 16000


@dataclass
class Draft:
    """What you've said so far, sent at the first hint of a pause: a head start for speech-to-text."""
    audio: np.ndarray
    key: tuple[int, int]


class Timeout:
    """Nobody said anything in time."""

    def __init__(self, after: str):
        self.after = after


class Endpointer:
    def __init__(self, vad, *, threshold: float = 0.5, end_silence_ms: int = 600, min_speech_ms: int = 200,
                 pre_roll_ms: int = 300, max_utterance_s: float = 20, early_ms: int = 0, dictation_silence_ms: int = 900,
                 rate: int = 16000):
        self._vad = vad
        self._on = threshold
        self._off = max(threshold - 0.15, 0.01)   # a little lower, so quiet word endings don't count as silence
        self._normal_end = max(1, round(end_silence_ms / WINDOW_MS))
        self._dictation_end = max(1, round(dictation_silence_ms / WINDOW_MS))
        self._min_windows = max(1, round(min_speech_ms / WINDOW_MS))
        self._pre_windows = max(1, round(pre_roll_ms / WINDOW_MS))
        self._max_windows = int(max_utterance_s * 1000 / WINDOW_MS)
        self._early_windows = max(_TAIL, round(early_ms / WINDOW_MS)) if early_ms else 0
        self._rate = rate
        self._serial = 0
        self.begin(0, "wake")

    @classmethod
    def from_config(cls, cfg, vad) -> "Endpointer":
        v = cfg.get("vad")
        return cls(vad, threshold=float(v["threshold"]), end_silence_ms=int(v["end_silence_ms"]),
                   min_speech_ms=int(v["min_speech_ms"]), pre_roll_ms=int(v["pre_roll_ms"]),
                   max_utterance_s=float(v["max_utterance_s"]), early_ms=int(v.get("early_ms", 0)),
                   dictation_silence_ms=int(v.get("dictation_silence_ms", 900)), rate=int(cfg.get("audio.sample_rate", 16000)))

    def begin(self, timeout_s: float, after: str, lead_in: np.ndarray | None = None) -> None:
        """Start waiting for speech.

        `lead_in` is audio from before now (it holds "Hey Jarvis"). It is used only when you carry
        straight on without a pause, so the first word of the command is never clipped.
        """
        self._vad.reset()
        self._serial += 1
        self._draft: Draft | None = None
        self.after = after
        self._end_windows = self._dictation_end if after == "dictation" else self._normal_end
        self._timeout_windows = max(1, round(timeout_s * 1000 / WINDOW_MS))
        self._lead_in = lead_in
        self._rest = np.zeros(0, np.int16)
        self._pre: deque[np.ndarray] = deque(maxlen=self._pre_windows)
        self._waited = 0
        self._run = 0
        self._speech: list[np.ndarray] | None = None

    @property
    def speaking(self) -> bool:
        """True once speech has started."""
        return self._speech is not None

    def take_draft(self) -> Draft | None:
        draft, self._draft = self._draft, None
        return draft

    def feed(self, frame: np.ndarray, t_end: float) -> Utterance | Timeout | None:
        """Feed the next audio (any length). `t_end` is when its last sample was captured."""
        data = np.concatenate([self._rest, frame])
        n = len(data) // WINDOW
        self._rest = data[n * WINDOW:]
        for i in range(n):
            t = t_end - (len(data) - (i + 1) * WINDOW) / self._rate
            done = self._window(data[i * WINDOW:(i + 1) * WINDOW], t)
            if done is not None:
                return done
        return None

    def _window(self, w: np.ndarray, t: float) -> Utterance | Timeout | None:
        p = self._vad(w)
        if self._speech is None:
            return self._waiting(w, p, t)
        self._speech.append(w)
        if p >= self._on:
            self._voiced.append(p)
            self._silence = 0
            self._last_voice, self._voice_len = t, len(self._speech)
        elif p < self._off or self._silence:
            self._silence += 1
        if self._silence == self._early_windows > 0 and len(self._voiced) >= self._min_windows:
            self._draft = Draft(self._cut(), (self._serial, self._voice_len))
        full = len(self._speech) >= self._max_windows
        if self._silence < self._end_windows and not full:
            return None
        if len(self._voiced) < self._min_windows:   # a cough or a click: keep waiting for real speech
            self._pre.extend(self._speech)
            self._waited += len(self._speech)
            self._speech, self._run, self._lead_in = None, 0, None
            return Timeout(self.after) if self._waited >= self._timeout_windows else None
        return Utterance(self._cut(), self._last_voice, t, len(self._voiced) * WINDOW_MS,
                         float(np.mean(self._voiced)), self.after, (self._serial, self._voice_len), self._used_lead)

    def _cut(self) -> np.ndarray:
        """The speech, with just a little of the silence that follows it."""
        return np.concatenate(([self._lead_in] if self._used_lead else []) + self._speech[:self._voice_len + _TAIL])

    def _waiting(self, w: np.ndarray, p: float, t: float) -> Timeout | None:
        self._waited += 1
        self._pre.append(w)
        self._run = self._run + 1 if p >= self._on else 0
        if self._run >= 2:   # two windows in a row, so a single blip doesn't count
            # Talking within ~250 ms of "Hey Jarvis" means there was no pause: keep the lead-in.
            self._used_lead = self._lead_in is not None and self._waited <= 8
            self._speech = list(self._pre)
            self._voiced = [p, p]
            self._silence = 0
            self._last_voice, self._voice_len = t, len(self._speech)
            return None
        return Timeout(self.after) if self._waited >= self._timeout_windows else None
