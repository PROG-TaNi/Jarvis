"""Wake word, voice detection and the listening thread, on synthetic speech."""
import time

import numpy as np
import pytest

from audio.chime import wake_chime
from audio.ears import Ears, SpeechStarted, Wake
from audio.speaker import RATE, to_rate
from audio.vad import Endpointer, SileroVad, Timeout, Utterance
from audio.wakeword import WakeWord


def steps(pcm, size=1280):
    for i in range(0, len(pcm) - size + 1, size):
        yield pcm[i:i + size]


# --- wake word ---------------------------------------------------------------

@pytest.fixture(scope="module")
def wake(wake_files):
    return WakeWord(*wake_files)


@pytest.mark.parametrize("text, lang, wakes", [
    ("Hey Jarvis", "en", True), ("हे जार्विस", "hi", True),
    ("Hey Travis", "en", False), ("Hey, how's it going?", "en", False), ("What's the weather like?", "en", False),
])
def test_wake_word(wake, say, room, text, lang, wakes):
    def heard() -> bool:
        wake.reset()
        pcm = np.concatenate([room(1.5), say(text, lang), room(1)])
        return max(wake.score(c) for c in steps(pcm)) >= 0.5

    # The made-up voice sounds a little different each time and mumbles the Hindi one in about 1 of 8 tries (measured 2026-12-20: 4 of 30).
    assert any(heard() for _ in range(3)) if wakes else not heard()


def test_scores_match_the_openwakeword_package(wake, wake_files, say, room):
    pytest.importorskip("openwakeword")
    from openwakeword.model import Model

    model, mel, emb = (str(f) for f in wake_files)
    theirs = Model(wakeword_models=[model], inference_framework="onnx", melspec_model_path=mel, embedding_model_path=emb)
    wake.reset()
    pcm = np.concatenate([room(3), say("Hey Jarvis"), room(1), say("What time is it?"), room(1)])
    a = np.array([wake.score(c) for c in steps(pcm)])
    b = np.array([next(iter(theirs.predict(c).values())) for c in steps(pcm)])
    assert a.max() > 0.9
    # The first 2 s differ because the package starts from random noise; after that they are the same model.
    np.testing.assert_allclose(a[28:], b[28:], atol=0.02)


# --- when you start and stop talking -------------------------------------------

class ScriptedVad:
    """Speech probability = the first sample of each window / 100."""

    def reset(self): ...

    def __call__(self, w):
        return w[0] / 100


def script(*parts):
    """script((seconds, probability), ...) -> audio whose probabilities follow the script."""
    return np.concatenate([np.full(round(s * 1000 / 32) * 512, int(p * 100), np.int16) for s, p in parts])


def run(end, pcm, size=1280, t0=100.0):
    for i in range(0, len(pcm), size):
        chunk = pcm[i:i + size]
        result = end.feed(chunk, t0 + (i + len(chunk)) / 16000)
        if result is not None:
            return result


def test_utterance_ends_after_silence_and_reports_when_you_stopped():
    end = Endpointer(ScriptedVad(), end_silence_ms=600, pre_roll_ms=300)
    end.begin(5, "follow_up")
    u = run(end, script((1, 0), (2, 0.9), (2, 0)))
    assert isinstance(u, Utterance) and u.after == "follow_up"
    assert u.speech_end == pytest.approx(103.0, abs=0.06)
    assert u.decided_at - u.speech_end == pytest.approx(0.6, abs=0.06)
    assert u.voiced_ms == pytest.approx(2000, abs=70)
    assert 2.2 < u.seconds < 2.7   # speech + a little before and after, not the whole silence


def test_short_pause_does_not_cut_you_off():
    end = Endpointer(ScriptedVad(), end_silence_ms=600)
    end.begin(5, "wake")
    u = run(end, script((0.5, 0), (0.6, 0.9), (0.4, 0), (0.6, 0.9), (1, 0)))
    assert u.voiced_ms == pytest.approx(1200, abs=70)


def test_cough_is_ignored_and_real_speech_still_heard():
    end = Endpointer(ScriptedVad(), min_speech_ms=200)
    end.begin(6, "wake")
    u = run(end, script((0.5, 0), (0.1, 0.9), (1, 0), (1, 0.9), (1, 0)))
    assert u.voiced_ms == pytest.approx(1000, abs=70)


def test_timeout_when_nobody_talks():
    end = Endpointer(ScriptedVad())
    end.begin(2, "follow_up")
    r = run(end, script((3, 0.1)))
    assert isinstance(r, Timeout) and r.after == "follow_up"


def test_very_long_speech_is_cut():
    end = Endpointer(ScriptedVad(), max_utterance_s=3)
    end.begin(5, "wake")
    assert run(end, script((10, 0.9))).seconds == pytest.approx(3, abs=0.2)


def test_lead_in_is_kept_only_when_you_carry_straight_on():
    lead = np.full(16000, 7, np.int16)
    end = Endpointer(ScriptedVad())
    end.begin(5, "wake", lead)
    assert run(end, script((1, 0.9), (1, 0))).audio[0] == 7
    end.begin(5, "wake", lead)
    assert run(end, script((1, 0), (1, 0.9), (1, 0))).audio[0] != 7


def test_real_vad_on_speech_and_chime(vad_file, say, room):
    vad = SileroVad(vad_file)
    end = Endpointer(vad)
    end.begin(5, "wake")
    u = run(end, np.concatenate([room(1), say("What's the weather like tomorrow?"), room(1.5)]))
    assert isinstance(u, Utterance) and u.voiced_ms > 800 and u.confidence > 0.8
    end.begin(2, "wake")   # Jarvis' own chime must not count as you talking
    chime = to_rate(wake_chime(), RATE, 16000)
    assert isinstance(run(end, np.concatenate([room(0.1), chime, room(3)])), Timeout)


# --- the thread ------------------------------------------------------------------

class Tape:
    """A microphone that plays a recording as fast as it is read."""

    def __init__(self, pcm):
        self._frames = list(steps(pcm))
        self._i = 0
        self.t = time.perf_counter()

    def read(self, timeout=0.5):
        if self._i >= len(self._frames):
            time.sleep(0.01)
            return None
        self._i += 1
        self.t += 0.08
        return self._frames[self._i - 1], self.t

    @property
    def done(self):
        return self._i >= len(self._frames)


def hear(pcm, wake, vad_file, *, masked=lambda: False, setup=None):
    events, tape = [], Tape(pcm)
    ears = Ears(tape, wake, Endpointer(SileroVad(vad_file)), events.append, listen_timeout_s=3, masked=masked)
    if setup:
        setup(ears)
    ears.start()
    deadline = time.time() + 30
    while not tape.done and time.time() < deadline:
        time.sleep(0.02)
    time.sleep(0.1)
    ears.stop()
    ears.join(2)
    return events


def test_hey_jarvis_then_a_command(wake, vad_file, say, room):
    wake.reset()
    events = hear(np.concatenate([room(1.5), say("Hey Jarvis"), room(1), say("What time is it?"), room(2)]), wake, vad_file)
    assert [type(e) for e in events] == [Wake, SpeechStarted, Utterance]
    assert events[-1].after == "wake"


def test_command_in_the_same_breath_keeps_its_first_word(wake, vad_file, say, room):
    wake.reset()
    speech = say("Hey Jarvis, what time is it?")
    events = hear(np.concatenate([room(1.5), speech, room(2)]), wake, vad_file)
    assert isinstance(events[-1], Utterance)
    assert events[-1].seconds >= len(speech) / 16000 - 0.1


def test_speech_without_the_wake_word_is_ignored(wake, vad_file, say, room):
    wake.reset()
    assert hear(np.concatenate([room(1), say("What time is it?"), room(1)]), wake, vad_file) == []


def test_jarvis_saying_its_own_name_does_not_wake_it(wake, vad_file, say, room):
    wake.reset()
    assert hear(np.concatenate([room(1.5), say("Hey Jarvis"), room(1)]), wake, vad_file, masked=lambda: True) == []


def test_follow_up_needs_no_wake_word(wake, vad_file, say, room):
    events = hear(np.concatenate([room(0.5), say("And tomorrow?"), room(2)]), wake, vad_file,
                  setup=lambda e: e.listen(5, "follow_up"))
    assert [type(e) for e in events] == [SpeechStarted, Utterance] and events[-1].after == "follow_up"


def test_silence_after_the_wake_word_times_out(wake, vad_file, say, room):
    wake.reset()
    events = hear(np.concatenate([room(1.5), say("Hey Jarvis"), room(4)]), wake, vad_file)
    assert isinstance(events[0], Wake) and isinstance(events[-1], Timeout)
    assert not any(isinstance(e, Utterance) for e in events)
