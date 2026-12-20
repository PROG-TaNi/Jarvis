"""Wake word: openWakeWord's "Hey Jarvis" model, run directly with onnxruntime.

These are the same three ONNX models and the same streaming steps as the
openwakeword package (tests/test_hearing.py checks that the scores match), but
without importing that package: it pulls in scikit-learn and SciPy, which Jarvis
never uses and which cost about 90 MB of RAM all day long.

This is the only model that runs all the time, on one thread, and everything it
hears stays on this laptop.
"""
from __future__ import annotations

import numpy as np
import onnxruntime as ort

_MEL_WINDOW = 76   # mel frames (10 ms each) behind one embedding
_WARMUP = 5        # scores right after a reset are unreliable


def _session(path) -> ort.InferenceSession:
    so = ort.SessionOptions()
    so.intra_op_num_threads = so.inter_op_num_threads = 1
    return ort.InferenceSession(str(path), sess_options=so, providers=["CPUExecutionProvider"])


class WakeWord:
    CHUNK = 1280   # samples per step: 80 ms at 16 kHz

    def __init__(self, model_file, melspec_file, embedding_file, threshold: float = 0.5):
        self.threshold = threshold
        self._mel = _session(melspec_file)
        self._emb = _session(embedding_file)
        self._clf = _session(model_file)
        inp = self._clf.get_inputs()[0]
        self._clf_in, self._steps = inp.name, int(inp.shape[1])
        self._blank = self._background_features()
        self.reset()

    @classmethod
    def from_config(cls, cfg) -> "WakeWord":
        return cls(cfg.file("wake_word.model_file"), cfg.file("wake_word.melspec_file"),
                   cfg.file("wake_word.embedding_file"), float(cfg.get("wake_word.threshold", 0.5)))

    def _melspec(self, samples: np.ndarray) -> np.ndarray:
        out = self._mel.run(None, {"input": samples.astype(np.float32)[None]})[0]
        return (out.reshape(-1, out.shape[-1]) / 10 + 2).astype(np.float32)

    def _embed(self, windows: np.ndarray) -> np.ndarray:
        return self._emb.run(None, {"input_1": windows[..., None]})[0].reshape(len(windows), -1)

    def _background_features(self) -> np.ndarray:
        """What "nothing yet" looks like: features of soft noise, computed once so reset() is instant."""
        noise = np.random.default_rng(0).integers(-1000, 1000, 16000 * 3).astype(np.int16)
        mel = self._melspec(noise)
        starts = range(0, len(mel) - _MEL_WINDOW + 1, 8)
        windows = np.stack([mel[i:i + _MEL_WINDOW] for i in starts][-self._steps:])
        return self._embed(windows)

    def reset(self) -> None:
        """Forget everything heard so far."""
        self._raw = np.zeros(0, np.int16)
        self._mels = np.ones((_MEL_WINDOW, 32), np.float32)
        self._feats = self._blank.copy()
        self._seen = 0

    def score(self, chunk: np.ndarray) -> float:
        """Feed the next 80 ms (int16, 16 kHz); returns 0..1."""
        raw = np.concatenate([self._raw, chunk])
        self._raw = raw[-480:]   # the mel model needs 30 ms of overlap between steps
        self._mels = np.vstack([self._mels, self._melspec(raw)])[-_MEL_WINDOW:]
        self._feats = np.vstack([self._feats[1:], self._embed(self._mels[None])])
        self._seen += 1
        s = float(self._clf.run(None, {self._clf_in: self._feats[None].astype(np.float32)})[0].reshape(-1)[0])
        return 0.0 if self._seen <= _WARMUP else s

    def heard(self, chunk: np.ndarray) -> bool:
        return self.score(chunk) >= self.threshold
