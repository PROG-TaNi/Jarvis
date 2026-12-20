"""Feelings in Jarvis's voice: happy, joking, caring, sorry, angry, alarmed or curious. Worked out on this laptop, in any language.

The voices were recorded by people who read calmly. What makes speech sound happy or angry is mostly how it is said: how high,
how far the melody swings, how fast, how loud, how bright or soft, and how a sentence ends. Piper is asked for the pace. The rest
is done here afterwards: the voice is taken apart into single beats of the vocal cords and put together again with another melody
(PSOLA), so the words stay as clear as they were.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace

import numpy as np

from core.look import mood_of


@dataclass(frozen=True)
class Feeling:
    pitch: float = 0.0     # semitones higher or lower
    melody: float = 1.0    # how far the voice swings up and down
    pace: float = 1.0      # more than 1 is slower
    smile: float = 1.0     # more than 1: spread lips, a brighter and younger sound. Less than 1: rounder
    loud: float = 0.0      # dB
    edge: float = 0.0      # dB above about 2 kHz: a tense voice has more up there, a soft one less
    punch: float = 0.0     # how much harder the stressed syllables hit
    breath: float = 0.0    # a little air in the voice
    tilt: float = 0.0      # semitones from the beginning of a sentence to its end
    end: float = 0.0       # semitones on the last syllables
    tremble: float = 0.0   # semitones
    pause: float = 1.0     # between sentences
    lively: float = 1.0    # how much Piper varies sounds and their lengths


CALM = Feeling()
FEELINGS = {
    "happy": Feeling(pitch=4.2, melody=1.9, pace=0.87, smile=1.06, loud=2.0, edge=3.0, punch=0.35, end=2.0, pause=0.6, lively=1.25),
    "funny": Feeling(pitch=2.4, melody=2.1, pace=0.96, smile=1.05, loud=0.5, edge=1.5, punch=0.3, end=4.5, pause=1.3, lively=1.35),
    "caring": Feeling(pitch=-1.0, melody=0.85, pace=1.26, smile=0.98, loud=-5.0, edge=-6.0, breath=0.06, tilt=-1.0, end=1.2, pause=2.0, lively=0.8),
    "sorry": Feeling(pitch=-3.2, melody=0.45, pace=1.36, smile=0.96, loud=-6.0, edge=-7.5, breath=0.07, tilt=-1.8, end=-1.5, tremble=0.25, pause=2.8, lively=0.55),
    "angry": Feeling(pitch=1.6, melody=1.75, pace=0.84, smile=0.965, loud=6.0, edge=8.0, punch=1.0, tilt=-1.5, end=-5.0, pause=1.5, lively=0.9),
    "warning": Feeling(pitch=3.6, melody=1.25, pace=0.78, loud=4.5, edge=5.5, punch=0.6, end=-1.5, pause=0.5, lively=0.9),
    "curious": Feeling(pitch=1.6, melody=1.6, pace=1.06, smile=1.02, edge=0.5, tilt=1.2, end=5.5, pause=1.5, lively=1.15),
}
NAMES = ("calm", *FEELINGS)
SAMPLES = {   # to try them out in the app
    "happy": "Yes! You did it. I knew you would!", "funny": "I'd tell you a joke about time travel, but you didn't like it.",
    "caring": "Hey. It's okay. Take a slow breath, I'm right here with you.", "sorry": "I'm so sorry. That was my mistake, and I feel bad about it.",
    "angry": "No! That is not okay. You promised me you would sleep!", "warning": "Stop! Don't open that file. It looks dangerous.",
    "curious": "Wait, really? How did you find that out?"}

# what the AI may write for them
_ALSO = {"excited": "happy", "joyful": "happy", "proud": "happy", "cheerful": "happy", "joking": "funny", "playful": "funny", "teasing": "funny", "amused": "funny",
         "sad": "sorry", "apologetic": "sorry", "disappointed": "sorry", "warm": "caring", "gentle": "caring", "worried": "caring", "concerned": "caring", "loving": "caring",
         "annoyed": "angry", "strict": "angry", "firm": "angry", "furious": "angry", "frustrated": "angry", "urgent": "warning", "alarmed": "warning", "serious": "warning", "careful": "warning",
         "surprised": "curious", "interested": "curious", "thoughtful": "curious", "neutral": "calm", "normal": "calm", "relaxed": "calm"}
_TAG = re.compile(rf"\s*[\[(](?:{'|'.join((*NAMES, *_ALSO))})[\])]:?\s*", re.I)


def take_tag(text: str) -> tuple[str, str]:
    """"[caring] Oh no!" -> ("Oh no!", "caring"). Without a tag: (text, "")."""
    found = _TAG.findall(text)
    if not found:
        return text, ""
    word = found[0].strip(" []():\n\t").lower()
    return _TAG.sub(" ", text).strip(), _ALSO.get(word, word)


def untag(text: str) -> str:
    """Without the word for a feeling that it begins with, if there is one."""
    m = _TAG.match(text)
    return text[m.end():] if m else text


def of(text: str, named: str = "") -> str:
    """The feeling to say this with: the one the AI named, or else what the words themselves suggest."""
    return named if named in NAMES else mood_of(text)


def how(feeling: str, strength: float = 1.0) -> Feeling:
    """`strength`: 0 = always calm, 1 = clear, more = theatrical."""
    f = FEELINGS.get(feeling)
    if f is None or strength <= 0:
        return CALM
    return f if strength == 1 else replace(f, **{k: base + (getattr(f, k) - base) * strength for k, base in vars(CALM).items()})


# --- the voice itself ----------------------------------------------------------------------------------------------------

_HOP_S, _WINDOW_S = 0.010, 0.042
_LOWEST, _HIGHEST = 75.0, 480.0


def melody_of(x: np.ndarray, rate: int) -> tuple[np.ndarray, np.ndarray]:
    """The pitch every 10 ms, and where there is one. From the autocorrelation, first roughly, and then close to the voice's usual pitch."""
    hop, size = int(rate * _HOP_S), int(rate * _WINDOW_S)
    padded = np.pad(x, (size // 2, size // 2 + hop))
    frames = np.lib.stride_tricks.sliding_window_view(padded, size)[::hop][:len(x) // hop + 1]
    window = np.hanning(size)
    n = 2 ** int(np.ceil(np.log2(size * 2)))
    frames = (frames - frames.mean(1, keepdims=True)) * window
    loud = np.sqrt((frames ** 2).mean(1))
    r = np.fft.irfft(np.abs(np.fft.rfft(frames, n)) ** 2)[:, :size]
    own = np.fft.irfft(np.abs(np.fft.rfft(window, n)) ** 2)[:size]
    r = r / (r[:, :1] + 1e-9) / (own / own[0] + 1e-3)

    def search(low: float, high: float):
        first, last = int(rate / high), min(int(rate / low), size * 3 // 4)
        lags = np.arange(first, last)
        part = r[:, first:last] - 0.06 * np.log2(lags / first)   # in doubt the shorter period: twice as long fits just as well
        best = part.argmax(1)
        return rate / lags[best], r[np.arange(len(r)), first + best]

    f0, sure = search(_LOWEST, _HIGHEST)
    voiced = (sure > 0.5) & (loud > 0.06 * loud.max())
    if voiced.sum() > 5:
        usual = float(np.median(f0[voiced]))
        f0, sure = search(max(_LOWEST, usual * 0.58), min(_HIGHEST, usual * 1.85))
        voiced = (sure > 0.42) & (loud > 0.05 * loud.max())
    if len(f0) > 5:
        around = np.lib.stride_tricks.sliding_window_view(np.pad(f0, 2, mode="edge"), 5)
        f0 = np.median(around, axis=1)
        voiced = np.lib.stride_tricks.sliding_window_view(np.pad(voiced, 1, mode="edge"), 3).sum(1) >= 2
    return f0, voiced


def _beats(x: np.ndarray, rate: int, f0: np.ndarray, voiced: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Where each beat of the vocal cords is, and evenly spaced places where there are none."""
    hop, n = int(rate * _HOP_S), len(x)
    k = max(3, rate // 2200)
    smooth = np.convolve(x, np.hanning(k + 2)[1:-1] / np.hanning(k + 2).sum(), "same")
    if -smooth.min() > smooth.max():
        smooth = -smooth
    gap = int(rate * 0.005)
    marks, beating, t, was, usual = [0], [False], 0, False, len(f0) - 1
    while True:
        frame = min(int(t / hop + 0.5), usual)
        now = bool(voiced[frame])
        if not now:
            t += gap
        else:
            period = rate / f0[frame]
            if was:
                a, b = int(t + 0.78 * period), int(t + 1.22 * period) + 1
            else:   # the first one of a voiced stretch: the biggest within a period
                a, b = t + gap // 2, int(t + gap // 2 + period) + 1
            if b >= n:
                break
            t = a + int(smooth[a:b].argmax())
        if t >= n - 1:
            break
        marks.append(t)
        beating.append(now)
        was = now
    marks.append(n - 1)
    beating.append(False)
    return np.asarray(marks), np.asarray(beating)


def _new_melody(f0: np.ndarray, voiced: np.ndarray, f: Feeling) -> np.ndarray:
    """How many times higher the pitch gets, every 10 ms."""
    at = np.flatnonzero(voiced)
    if len(at) < 4:
        return np.ones(len(f0))
    steps = 12 * np.log2(np.interp(np.arange(len(f0)), at, f0[at]))
    steps = np.convolve(np.pad(steps, 2, mode="edge"), np.ones(5) / 5, "valid")
    usual = float(np.median(steps[at]))
    way = np.clip((np.arange(len(f0)) - at[0]) / max(at[-1] - at[0], 1), 0, 1)
    swing = (steps - usual) * f.melody
    last = np.clip(1 - (at[-1] - np.arange(len(f0))) * _HOP_S / 0.32, 0, 1) ** 1.5
    new = usual + f.pitch + 9 * np.tanh(swing / 9) + f.tilt * (way - 0.5) * 2 + f.end * last
    if f.tremble:
        new = new + f.tremble * np.sin(2 * np.pi * 5.3 * np.arange(len(f0)) * _HOP_S)
    return 2 ** (np.clip(new - steps, -10, 12) / 12)


def _retune(x: np.ndarray, rate: int, f0: np.ndarray, voiced: np.ndarray, f: Feeling) -> np.ndarray:
    """The same sounds, as long as before, with another melody."""
    hop, n = int(rate * _HOP_S), len(x)
    higher = _new_melody(f0, voiced, f)
    marks, beating = _beats(x, rate, f0, voiced)
    left = np.diff(marks, prepend=marks[0] - 1)
    right = np.diff(marks, append=marks[-1] + 1)
    out, weight = np.zeros(n + 2 * rate // 50 + 2), np.full(n + 2 * rate // 50 + 2, 1e-4)
    where = np.arange(n, dtype=np.float64)
    i, t = 0, 0.0
    while t < n - 1:
        while i + 1 < len(marks) and abs(marks[i + 1] - t) <= abs(marks[i] - t):
            i += 1
        here, a, b = int(marks[i]), int(left[i]), int(right[i])
        if not beating[i]:
            a, b = min(a, here), min(b, n - 1 - here)
        to = int(round(t))
        a, b = min(a, to), b
        if a + b >= 2:
            k = np.arange(-a, b + 1)
            window = np.where(k < 0, 0.5 + 0.5 * np.cos(np.pi * k / max(a, 1)), 0.5 + 0.5 * np.cos(np.pi * k / max(b, 1)))
            if beating[i] and f.smile != 1:
                grain = np.interp(here + k * f.smile, where, x, left=0, right=0)
            else:
                grain = x[np.clip(here + k, 0, n - 1)]
            end = min(to + b + 1, len(out))
            out[to - a:end] += (grain * window)[:end - to + a]
            weight[to - a:end] += window[:end - to + a]
        if beating[i]:
            t += max(b if beating[min(i + 1, len(marks) - 1)] else left[i], 8) / higher[min(int(t / hop + 0.5), len(higher) - 1)]
        else:
            t = float(marks[i + 1]) if i + 1 < len(marks) and marks[i + 1] > t else t + rate * 0.005
    return (out / np.maximum(weight, 0.35))[:n]


def _colour(x: np.ndarray, rate: int, edge: float) -> np.ndarray:
    """Brighter or softer, from about 1.5 kHz up."""
    n = len(x) + rate // 10
    spectrum, hz = np.fft.rfft(x, n), np.fft.rfftfreq(n, 1 / rate)
    share = np.clip(np.log2(np.maximum(hz, 1) / 1300) / 1.2, 0, 1)
    if edge > 0:
        share = share * np.clip(1.6 - np.log2(np.maximum(hz, 1) / 5000), 0.25, 1)   # not the hiss on top
    return np.fft.irfft(spectrum * 10 ** (edge * share / 20), n)[:len(x)]


def _envelope(x: np.ndarray, rate: int, seconds: float) -> np.ndarray:
    k = max(8, int(rate * seconds)) | 1
    total = np.cumsum(np.concatenate([[0.0], np.pad(np.asarray(x, np.float64) ** 2, k // 2)]))
    return np.sqrt(np.maximum(total[k:] - total[:-k], 0) / k)[:len(x)]


def put_into(pcm: np.ndarray, rate: int, f: Feeling) -> np.ndarray:
    """Speech with this feeling in it. As long as before: the pace has to come from Piper."""
    if f == CALM or len(pcm) < rate // 10:
        return pcm
    x = pcm.astype(np.float64) / 32768
    f0, voiced = melody_of(x, rate)
    if voiced.sum() >= 4:
        y = _retune(x, rate, f0, voiced, f)
    else:
        y = x
    if f.edge:
        y = _colour(y, rate, f.edge)
    level = _envelope(y, rate, 0.045)
    talking = level > 0.1 * level.max()
    usual = float(np.sqrt((level[talking] ** 2).mean())) if talking.any() else 1.0
    if f.breath:
        air = np.random.default_rng(len(x)).normal(0, 1, len(x))
        air = _colour(air, rate, 9.0) - np.convolve(air, np.ones(9) / 9, "same")
        y = y + air * level * f.breath
    if f.punch:
        y = y * np.clip(np.maximum(level, 1e-4) / usual, 0.25, 2.2) ** f.punch
    before = float(np.sqrt((x[talking] ** 2).mean())) if talking.any() else 1.0
    after = float(np.sqrt((y[talking] ** 2).mean())) if talking.any() else 1.0
    y = y * before / max(after, 1e-6) * 10 ** (f.loud / 20)
    return (np.where(np.abs(y) < 0.6, y, np.sign(y) * (0.6 + 0.38 * np.tanh((np.abs(y) - 0.6) / 0.38))) * 32767).astype(np.int16)   # never clips hard
