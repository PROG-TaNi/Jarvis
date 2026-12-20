"""What you hear in Jarvis's voice: happy, caring, sorry, angry ..."""
import numpy as np
import pytest

from tts import feeling
from tts.feeling import CALM, FEELINGS, NAMES, SAMPLES, how, melody_of, of, put_into, take_tag, untag

RATE = 22050


@pytest.mark.parametrize("text, left, feels", [
    ("[caring] Oh no, that sounds rough.", "Oh no, that sounds rough.", "caring"), ("[Happy]: Yes!", "Yes!", "happy"), ("(sad) I'm sorry.", "I'm sorry.", "sorry"), ("[angry] बस करो!", "बस करो!", "angry"),
    ("[excited] We did it!", "We did it!", "happy"), ("Just words.", "Just words.", ""), ("[1] is a number", "[1] is a number", ""), ("I was happy (really)", "I was happy (really)", "")])
def test_the_ai_names_its_feeling_and_nobody_hears_the_word(text, left, feels):
    assert take_tag(text) == (left, feels)


def test_a_tag_never_ends_up_in_your_mail():
    assert untag("[caring] Dear Rohan,\n\nGet well soon.") == "Dear Rohan,\n\nGet well soon." and untag("Dear Rohan") == "Dear Rohan"


def test_without_a_tag_the_words_tell():
    assert of("Anything", "angry") == "angry" and of("It's three o'clock.", "calm") == "calm"
    assert of("I'm so sorry, that failed.") == "sorry" and of("It's three o'clock.") in ("", "calm")


def test_the_strength_goes_from_nothing_to_theatrical():
    for name in FEELINGS:
        none, half, full, more = (how(name, s) for s in (0, 0.5, 1.0, 1.5))
        assert none == CALM and full == FEELINGS[name]
        assert abs(half.pitch) <= abs(full.pitch) <= abs(more.pitch)
    assert how("calm") == CALM and how("") == CALM and how("unheard of") == CALM


def _voice(hz=180.0, seconds=1.6) -> np.ndarray:
    """Something like a vowel: a melody that rises and falls, with overtones."""
    t = np.arange(int(RATE * seconds)) / RATE
    f0 = hz * 2 ** (1.5 * np.sin(2 * np.pi * t / seconds) / 12)
    phase = 2 * np.pi * np.cumsum(f0) / RATE
    x = sum(np.sin(n * phase) / n for n in range(1, 12)) * np.minimum(1, np.minimum(t, seconds - t) * 20)
    return (x / np.abs(x).max() * 9000).astype(np.int16)


def _pitch(x) -> float:
    f0, voiced = melody_of(x.astype(np.float32) / 32768, RATE)
    return float(np.median(f0[voiced]))


def test_each_feeling_changes_the_voice_its_own_way():
    calm = _voice()
    heard = {name: put_into(calm, RATE, how(name)) for name in FEELINGS}
    level = lambda x: 20 * np.log10(np.sqrt(np.mean((x.astype(float) / 32768) ** 2)) + 1e-9)   # noqa: E731
    for name, x in heard.items():
        assert x.dtype == np.int16 and abs(len(x) - len(calm)) < RATE * 0.2 and np.abs(x.astype(int)).max() < 32768, name
    base = _pitch(calm)
    assert _pitch(heard["happy"]) > base * 1.15 and _pitch(heard["sorry"]) < base * 0.92
    assert level(heard["angry"]) > level(calm) + 2 > level(calm) - 2 > level(heard["sorry"])
    assert level(heard["caring"]) < level(calm)


def test_calm_is_left_exactly_as_it_was_and_silence_stays_silence():
    x = _voice()
    assert np.array_equal(put_into(x, RATE, CALM), x)
    assert len(put_into(np.zeros(0, np.int16), RATE, how("happy"))) == 0
    assert np.abs(put_into(np.zeros(RATE, np.int16), RATE, how("sorry")).astype(int)).max() < 200


def test_every_feeling_can_be_tried_in_the_app():
    assert set(SAMPLES) == set(FEELINGS) and NAMES[0] == "calm" and set(feeling._ALSO.values()) <= set(NAMES)
