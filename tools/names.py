"""Does what you said mean this name?

Speech-to-text writes names its own way: "note pad", "what's app", or "नोटपैड" when you speak Hindi.
So names are compared by spelling, and also by a rough skeleton of their consonants, which is the
same for both scripts: "Notepad" and "नोटपैड" both become "ntpt".
"""
from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher
from typing import Iterable, TypeVar

from stt.phrases import normalise

T = TypeVar("T")

SURE, MAYBE = 0.86, 0.72   # sure enough to act without the AI / close enough if the AI asked for it

_HINDI = {c: sound for sound, letters in {
    "k": "कखचछ", "g": "गघजझ", "t": "टठडढतथदध", "n": "नणमङञंँ", "p": "प", "f": "फ", "b": "बभ",
    "r": "रऋ", "l": "लळ", "v": "व", "s": "शषस", "y": "य"}.items() for c in letters}
_NUKTA = {"ज": "s", "ड": "r", "ढ": "r"}   # ज़ ड़ ढ़
_ENGLISH = [(re.compile(p), r) for p, r in (
    (r"^kn", "n"), (r"^wr", "r"), (r"tch", "k"), (r"dge?(?=e|$)", "g"), (r"ck", "k"), (r"ph", "f"), (r"gh", "g"), (r"x", "ks"),
    (r"ch", "k"), (r"c(?=[eiy])", "s"), (r"[cq]", "k"), (r"z", "s"), (r"j", "g"), (r"m", "n"), (r"d", "t"),
    (r"wh?(?=[aeiouh])", "v"), (r"(?<!^)y|[aeiouhw]", ""), (r"(.)\1+", r"\1"))]


def sound(word: str) -> str:
    """The consonants of one word, roughly as they sound."""
    if word.isascii():
        for pattern, r in _ENGLISH:
            word = pattern.sub(r, word)
        return word
    out, text = "", unicodedata.normalize("NFC", word)
    for i, c in enumerate(text):
        s = _HINDI.get(c, c if c.isascii() else "")
        if text[i + 1:i + 2] == "़":
            s = _NUKTA.get(c, s)
        if s and not (s == "y" and i) and out[-1:] != s:
            out += s
    return out


def closeness(said: str, name: str) -> float:
    """0 to 1: how likely `said` means `name`."""
    a, b = normalise(said).split(), normalise(name).split()
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if "".join(a) == "".join(b):
        return 0.98
    if set(a) <= set(b):
        return max(0.95 - 0.01 * (len(b) - len(a)), SURE)
    if " ".join(a).isascii():
        together = " ".join(a), " ".join(b)
        return 0.95 * SequenceMatcher(None, *together).ratio() if len(together[0]) > 3 else 0.0
    heard, written = [sound(w) for w in a], [sound(w) for w in b]
    if len("".join(heard)) < 2:
        return 0.0
    if "".join(heard) == "".join(written):
        return 0.93
    if len(b) <= 3 and set(heard) <= set(written):
        return max(0.91 - 0.01 * (len(b) - len(a)), SURE)
    return 0.9 * SequenceMatcher(None, "".join(heard), "".join(written)).ratio() if len("".join(heard)) > 3 else 0.0


def best(said: str, things: Iterable[tuple[str, T]], least: float = MAYBE) -> T | None:
    """The thing whose name fits best, or None if nothing is close enough. Shorter names win a draw."""
    scored = [(closeness(said, name), -len(name), n, thing) for n, (name, thing) in enumerate(things)]
    top = max(scored, key=lambda s: s[:2], default=None)
    return top[3] if top and top[0] >= least else None
