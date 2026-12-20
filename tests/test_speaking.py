"""Text clean-up, sentence cutting, the speaker's callback and the voice thread. Nothing is played aloud."""
import asyncio
import time
from types import SimpleNamespace

import numpy as np
import pytest

from audio.speaker import RATE, MuteSpeaker, Speaker, to_rate
from tts.mouth import Mouth
from tts.text import SentenceStream, clean, language_of


def stream(text, size=3):
    """Feed text a few characters at a time, the way an AI streams it."""
    s = SentenceStream()
    out = []
    for i in range(0, len(text), size):
        out += s.feed(text[i:i + size])
    return out + s.flush()


# --- text --------------------------------------------------------------------------

@pytest.mark.parametrize("text, lang, spoken", [
    ("**Bold** and `code` and [a link](https://x.com/y).", "en", "Bold and code and a link."),
    ("Go to https://www.example.com/a/b?c=1 now", "en", "Go to example.com now"),
    ("It's ₹1,200 or $5.", "en", "It's 1,200 rupees or 5 dollars."),
    ("₹500 लगेंगे।", "hi", "500 रुपये लगेंगे।"),
    ("₹2 crore", "en", "2 crore rupees"),
    ("25°C today, 5-6 days", "en", "25 degrees Celsius today, 5 to 6 days"),
    ("25°C, 5-6 दिन", "hi", "25 डिग्री, 5 से 6 दिन"),
    ("Dr. Rao and Mrs. Shah", "en", "Doctor Rao and Missus Shah"),
    ("Well… maybe. Who knows...", "en", "Well, maybe. Who knows."),
    ("Nice! 🎉👍🏽 😀", "en", "Nice!"),
    ("2026-12-13 and 98765-43210", "en", "2026-12-13 and 98765-43210"),
    ("C++ and C# and snake_case", "en", "C++ and C# and snake_case"),
    ("ज़रूर, मैं ठीक हूँ।", "hi", "ज़रूर, मैं ठीक हूँ।"),
    ("About 430 000 people, or 1\u202f200\u202f000 in 2024 300 times", "en", "About 430000 people, or 1200000 in 2024 300 times"),
    ("Alibag—about a two‑hour drive—", "en", "Alibag, about a two-hour drive,"),
    ("1\u2009250\u2009000 rupees", "en", "1250000 rupees"),
    ("🎉", "en", ""), ("...", "en", ""), ("  ", "en", ""),
])
def test_clean(text, lang, spoken):
    import unicodedata
    assert clean(text, lang) == unicodedata.normalize("NFC", spoken)


def test_language_of():
    assert language_of("Hello there") == "en"
    assert language_of("नमस्ते, कैसे हो?") == "hi"
    assert language_of("YouTube खोल रहा हूँ।") == "hi"
    assert language_of("42.", default="hi") == "hi"


@pytest.mark.parametrize("text, pieces", [
    ("Hi there. How are you?", ["Hi there.", "How are you?"]),
    ("It costs 3.5 dollars. Cheap!", ["It costs 3.5 dollars.", "Cheap!"]),
    ("Dr. Rao is here at 5 p.m. today. Good.", ["Dr. Rao is here at 5 p.m. today.", "Good."]),
    ("ठीक है। अभी करता हूँ।", ["ठीक है।", "अभी करता हूँ।"]),
    ("Visit example.com for more", ["Visit example.com for more"]),
    ('He said "stop." Then left.', ['He said "stop."', "Then left."]),
    ("One line\nAnother line", ["One line", "Another line"]),
    ("It bounces more.That's why. I use Node.js too.", ["It bounces more.", "That's why.", "I use Node.js too."]),
    ("", []), ("   \n ", []),
])
@pytest.mark.parametrize("size", [1, 3, 500])
def test_sentences(text, pieces, size):
    assert stream(text, size) == pieces


@pytest.mark.parametrize("size", [1, 500])
def test_long_first_sentence_is_cut_at_a_comma(size):
    text = "Honestly, that depends on the weather, but I would say Goa in December is hard to beat. The rest, of course, stays whole."
    got = stream(text, size)
    assert got == ["Honestly, that depends on the weather,", "but I would say Goa in December is hard to beat.",
                   "The rest, of course, stays whole."]
    text = "At sunset the light passes through more atmosphere, scattering the blue out of sight, and leaving red. Pretty, no?"
    got = stream(text, size)   # the first comma comes a little late, but that still beats waiting for the whole sentence
    assert got == ["At sunset the light passes through more atmosphere,", "scattering the blue out of sight, and leaving red.",
                   "Pretty, no?"]


def test_first_sentence_is_available_before_the_rest_arrives():
    s = SentenceStream()
    assert s.feed("It's four o'clock. And") == ["It's four o'clock."]


# --- speaker ---------------------------------------------------------------------------

class FakeStream:
    active = True

    def start(self): ...

    def stop(self, **kw): ...


def pull(speaker, frames):
    """Do what PortAudio does: ask for the next frames."""
    out = np.zeros((frames, 1), np.int16)
    speaker._fill(out, frames, SimpleNamespace(outputBufferDacTime=0.05, currentTime=0.0), None)
    return out[:, 0]


@pytest.fixture
def speaker():
    s = Speaker()
    s._stream = FakeStream()
    return s


def test_speaker_plays_clips_back_to_back(speaker):
    started = []
    speaker.play(np.full(300, 1, np.int16), on_start=lambda: started.append("a"))
    speaker.play(np.full(300, 2, np.int16), on_start=lambda: started.append("b"))
    out = pull(speaker, 400)
    assert started == ["a", "b"]
    assert list(out[:300]) == [1] * 300 and list(out[300:]) == [2] * 100
    assert speaker.first_at is not None and speaker.busy
    assert list(pull(speaker, 400)[200:]) == [0] * 200


def test_clear_fades_out_within_ten_milliseconds(speaker):
    speaker.play(np.full(RATE * 5, 10000, np.int16))
    pull(speaker, 1000)
    speaker.clear()
    out = pull(speaker, 1000)
    assert out[0] == 10000 and np.all(np.diff(out[:220].astype(int)) <= 0) and not out[220:].any()


def test_speaker_stops_itself_when_idle(speaker):
    import sounddevice as sd
    speaker.play(np.ones(10, np.int16))
    pull(speaker, 100)
    speaker._ends_at = time.perf_counter() - 5
    with pytest.raises(sd.CallbackStop):
        pull(speaker, 100)


def test_masked_while_saying_its_own_name(speaker):
    speaker.play(np.ones(100, np.int16), mask=True)
    assert not speaker.masked
    pull(speaker, 100)
    assert speaker.masked


def test_to_rate():
    assert len(to_rate(np.ones(22050, np.int16), 22050, 16000)) == 16000


# --- voice thread ------------------------------------------------------------------------

class FakeVoice:
    """One second of sound per word, after a short delay."""
    config = SimpleNamespace(noise_scale=0.667, noise_w_scale=0.8)

    def __init__(self, seconds_per_word=0.1):
        self.spoken, self._s = [], seconds_per_word

    def synthesize(self, text, options=None):
        self.spoken.append(text)
        time.sleep(0.02)
        n = int(len(text.split()) * self._s * RATE)
        yield SimpleNamespace(audio_int16_array=np.ones(n, np.int16), sample_rate=RATE)


@pytest.fixture
def mouth(cfg):
    m = Mouth(cfg, MuteSpeaker())
    m._voices = {"en": FakeVoice(), "hi": FakeVoice()}
    m._thread.start()
    yield m
    m.close()


async def test_speaks_in_order_with_the_right_voice(mouth):
    s = mouth.begin()
    for text in ("Hello there.", "नमस्ते दोस्त।", "🎉"):
        s.say(text)
    await asyncio.wait_for(s.finished(), 5)
    assert mouth._voices["en"].spoken == ["Hello there."] and mouth._voices["hi"].spoken == ["नमस्ते दोस्त।"]
    assert s.heard == "Hello there. नमस्ते दोस्त।" and s.first_sound_at


async def test_stop_is_immediate_and_final(mouth):
    s = mouth.begin()
    for i in range(5):
        s.say(f"Sentence number {i} with several more words in it.")
    await asyncio.sleep(0.3)
    t = time.perf_counter()
    mouth.stop()
    assert time.perf_counter() - t < 0.05 and not mouth.speaker.busy
    s.say("This must never be heard.")
    await asyncio.wait_for(s.finished(), 1)
    await asyncio.sleep(0.1)
    assert s.heard.startswith("Sentence number 0") and "number 4" not in s.heard
    assert not mouth.speaker.busy and "This must never be heard." not in mouth._voices["en"].spoken


async def test_a_failed_sentence_does_not_silence_the_next(mouth):
    good = mouth._voices["en"]

    class Broken:
        config = FakeVoice.config

        def synthesize(self, *a):
            raise RuntimeError("boom")

    mouth._voices["en"] = Broken()
    s = mouth.begin()
    s.say("Bad.")
    await asyncio.wait_for(s.finished(), 2)
    mouth._voices["en"] = good
    s.say("Good.")
    await asyncio.wait_for(s.finished(), 2)
    assert good.spoken == ["Good."]


async def test_a_feeling_changes_how_it_is_said_but_not_the_words(mouth, monkeypatch):
    from tts import feeling

    put, options = [], []
    monkeypatch.setattr(feeling, "put_into", lambda pcm, rate, f: put.append(f) or pcm)
    voice = mouth._voices["en"]
    plain = voice.synthesize
    voice.synthesize = lambda text, o=None: options.append(o) or plain(text, o)
    s = mouth.begin()
    s.say("Take your time.", "calm"), s.say("Take your time.", "caring"), s.say("Take your time.", "happy")
    await asyncio.wait_for(s.finished(), 5)
    calm, caring, happy = (o.length_scale for o in options)
    assert happy < calm < caring and voice.spoken == ["Take your time."] * 3 and put == [feeling.CALM, feeling.FEELINGS["caring"], feeling.FEELINGS["happy"]]
    mouth.strength = 0.0   # switched off in the settings
    s.say("Take your time.", "angry")
    await asyncio.wait_for(s.finished(), 5)
    assert put[-1] == feeling.CALM and options[-1].length_scale == calm


async def test_real_voices_load_and_speak(cfg):
    if not cfg.file("tts.voices.hi.model_file").exists():
        pytest.skip("voices not downloaded")
    m = Mouth(cfg, MuteSpeaker())
    m.load()
    s = m.begin()
    s.say("It's quarter past four.")
    s.say("अभी चार बजे हैं।")
    await asyncio.wait_for(s.finished(), 20)
    assert 2 < m.speaker.played_s < 6
    m.close()
