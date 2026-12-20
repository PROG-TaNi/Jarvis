"""Shared test helpers. No test here uses the network, the microphone, the speakers or the real desktop."""
import sys

sys.coinit_flags = 0   # for comtypes, as in Jarvis itself

import numpy as np
import pytest

from core.config import apply_thread_limits, load_config
from core.paths import ROOT

CFG = load_config(ROOT / "config.yaml", env_file=ROOT / "does-not-exist.env")
apply_thread_limits(CFG)

from tests.fake_pc import FakePC
from tools import win
from tools.context import Context


@pytest.fixture(autouse=True)
def pc(tmp_path, monkeypatch):
    """Every test gets a pretend laptop, so nothing can reach the real one."""
    pc = FakePC(tmp_path / "home")
    pc.install(monkeypatch)
    win.halt.clear()
    yield pc
    win.halt.clear()


@pytest.fixture
def ctx(cfg, pc, tmp_path):
    ctx = Context(cfg, tmp_path / "data")
    ctx.apps.load()
    return ctx


@pytest.fixture(scope="session")
def cfg():
    return CFG


def _need(*files):
    missing = [f.name for f in files if not f.exists()]
    if missing:
        pytest.skip(f"models not downloaded: {', '.join(missing)}")


# The person talking to Jarvis in the tests. Always the same voices, whichever voice Jarvis itself uses.
_SPEAKERS = {"en": ROOT / "models" / "piper" / "en_GB-alan-medium.onnx", "hi": ROOT / "models" / "piper" / "hi_IN-pratham-medium.onnx"}


@pytest.fixture(scope="session")
def say(cfg):
    """say("text", "en") -> int16 speech at 16 kHz, made by Piper, with the silence trimmed."""
    from audio.speaker import to_rate
    from tts.piper_loader import load_voice

    voices = {}

    def make(text: str, lang: str = "en") -> np.ndarray:
        if lang not in voices:
            path = _SPEAKERS[lang] if _SPEAKERS[lang].exists() else cfg.file(f"tts.voices.{lang}.model_file")
            _need(path)
            voices[lang] = load_voice(path, 2)
        chunks = list(voices[lang].synthesize(text))
        pcm = to_rate(np.concatenate([c.audio_int16_array for c in chunks]), chunks[0].sample_rate, 16000)
        loud = np.flatnonzero(np.abs(pcm) > 300)
        return pcm[loud[0]:loud[-1] + 1]

    return make


@pytest.fixture
def room():
    """room(seconds) -> the soft noise of a quiet room."""
    rng = np.random.default_rng(7)
    return lambda seconds, level=25: rng.normal(0, level, int(seconds * 16000)).astype(np.int16)


@pytest.fixture(scope="session")
def wake_files(cfg):
    files = [cfg.file(f"wake_word.{k}") for k in ("model_file", "melspec_file", "embedding_file")]
    _need(*files)
    return files


@pytest.fixture(scope="session")
def vad_file(cfg):
    _need(cfg.file("vad.model_file"))
    return cfg.file("vad.model_file")
