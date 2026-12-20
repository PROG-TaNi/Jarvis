import pytest

from core.config import load_config
from core.paths import ROOT

cfg = load_config(ROOT / "config.yaml", env_file=ROOT / "does-not-exist.env")
MODEL = cfg.file("tts.voices.en.model_file")


@pytest.mark.skipif(not MODEL.exists(), reason="Piper voice not downloaded yet")
def test_voice_loads_with_capped_threads():
    from tts.piper_loader import load_voice

    voice = load_voice(MODEL, threads=2)
    opts = voice.session.get_session_options()
    assert opts.intra_op_num_threads == 2
    assert opts.inter_op_num_threads == 1
    chunks = list(voice.synthesize("Test."))
    assert chunks and chunks[0].sample_rate == voice.config.sample_rate
    assert sum(len(c.audio_int16_array) for c in chunks) > 0


@pytest.mark.skipif(not MODEL.exists(), reason="Piper voice not downloaded yet")
def test_memory_is_given_back_after_a_long_sentence():
    import psutil

    from tts.piper_loader import load_voice

    voice = load_voice(MODEL, threads=2)
    list(voice.synthesize("Test."))
    used = lambda: psutil.Process().memory_full_info().uss / 1e6   # noqa: E731
    before = used()
    list(voice.synthesize("At sunset the light passes through far more atmosphere, scattering out the blue and leaving the "
                          "reds and oranges that dominate the whole sky for a few beautiful minutes before dark."))
    assert used() - before < 60   # it keeps about 200 MB more without the shrinking
