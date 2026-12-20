"""Getting an answer ready to be spoken: cutting it into sentences as it streams in, and
turning symbols and leftover formatting into something a voice can read."""
from __future__ import annotations

import re
import unicodedata


def language_of(text: str, default: str = "en") -> str:
    """Which voice should read this? Hindi if a fair share of it is in Devanagari."""
    hindi = sum("ऀ" <= c <= "ॿ" for c in text)
    latin = sum(c.isascii() and c.isalpha() for c in text)
    if not hindi and not latin:   # just a number: keep the voice that was already talking
        return default
    return "hi" if hindi * 3 >= latin else "en"


_TITLES = {"Dr": "Doctor", "Mr": "Mister", "Mrs": "Missus", "Ms": "Miz", "Prof": "Professor"}
_WORDS = {
    "en": {"rupees": "rupees", "dollars": "dollars", "celsius": " degrees Celsius", "degrees": " degrees", "to": " to ", "at": " at ", "dot": " dot "},
    "hi": {"rupees": "रुपये", "dollars": "डॉलर", "celsius": " डिग्री", "degrees": " डिग्री", "to": " से ", "at": " ऐट ", "dot": " डॉट "},
}
_MONEY = r"\s?(\d[\d,]*(?:\.\d+)?)(\s?(?:lakh|crore|thousand|million|billion|लाख|करोड़|हज़ार|हजार)\b)?"


_INDIAN = re.compile(r"(?<![\d,.])\d{1,2}(?:,\d{2})+,\d{3}(?![\d,])")   # 1,27,520


def _in_lakhs(m: re.Match) -> str:
    """The English voice only knows 127,520, and would say "one, twenty-seven thousand ..."."""
    n, out = int(m[0].replace(",", "")), []
    for size, word in ((10_000_000, "crore"), (100_000, "lakh"), (1000, "thousand"), (1, "")):
        many, n = divmod(n, size)
        if many:
            out.append(f"{many} {word}".strip())
    return " ".join(out)


def clean(text: str, language: str = "en") -> str:
    """Plain words to speak, or "" if there is nothing to say."""
    say = _WORDS[language if language in _WORDS else "en"]
    text = unicodedata.normalize("NFC", text).replace("\u2010", "-").replace("\u2011", "-")
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)                 # [label](link)
    text = re.sub(r"https?://(?:www\.)?([^\s/]+)\S*", r"\1", text)       # just the site's name
    text = re.sub(r"(?m)^\s*(?:[-*•]|#{1,6})\s+", "", text)              # list bullets, headings
    text = re.sub(r"([\w.+-]+)@([\w-]+(?:\.[\w-]+)+)", lambda m: f"{m[1]}{say['at']}{m[2].replace('.', say['dot'])}", text)   # a mail address
    text = re.sub(r"\b(Dr|Mrs|Mr|Ms|Prof)\.", lambda m: _TITLES[m[1]], text)
    text = re.sub("₹" + _MONEY, rf"\1\2 {say['rupees']}", text)
    text = re.sub(r"\$" + _MONEY, rf"\1\2 {say['dollars']}", text)
    if language != "hi":
        text = _INDIAN.sub(_in_lakhs, text)
    text = re.sub(r"\s?°\s?C\b", say["celsius"], text).replace("°", say["degrees"])
    text = re.sub(r"\b\d{1,3}(?:\s\d{3})+\b", lambda m: "".join(m[0].split()), text)   # 430 000
    text = re.sub(r"(?<![\d-])(\d{1,3})\s?[-–]\s?(\d{1,3})(?![\d-])", rf"\1{say['to']}\2", text)   # 5-6 days
    text = re.sub(r"\s*(?:…|\.{3,}|[—–])\s*(?=\S)", ", ", text)         # a pause in the middle
    text = re.sub(r"\s*[—–]\s*$", ",", text)
    text = re.sub(r"\s*(?:…|\.{3,})\s*$", ".", text)
    text = re.sub(r"[*`|<>{}\[\]\\]|(?<!\w)[_~#](?!\d)|[_~](?!\w)", "", text)
    text = "".join(c for c in text if unicodedata.category(c) not in ("So", "Sk", "Cs", "Co", "Cn") and c not in "️⃣")
    text = re.sub(r"\s+([,.!?।])", r"\1", " ".join(text.split()))
    return text if any(c.isalnum() for c in text) else ""


# A full stop only counts once a space follows it, so "3.5" and "example.com" stay whole. The exception is
# "more.That's": models sometimes forget the space.
_END = re.compile(r"[.!?…]+[\"'”’)\]]*(?=\s)|[।॥][\"'”’)\]]*|\n+|(?<=[a-z]{2})[.!?](?=[A-Z][a-z'’]|I\s)")
_NOT_AN_END = re.compile(
    r"(?:\b(?:mr|mrs|ms|dr|prof|sr|jr|st|vs|no|approx|e\.g|i\.e|a\.m|p\.m|u\.s|u\.k)|\b[a-z]|^\s*\d+)\.$", re.I)
_CLAUSE = re.compile(r"[,;:](?=\s)|—|\s–(?=\s)")


class SentenceStream:
    """Cuts streaming text into pieces that sound right on their own.

    A long first sentence is cut at a comma, so Jarvis can start talking while the
    rest is still being prepared.
    """

    FIRST = 45    # characters: a first piece longer than this is cut if there is a comma to cut at
    LONG = 220
    MIN_CLAUSE = 8

    def __init__(self):
        self._buf = ""
        self._first = True

    def feed(self, text: str) -> list[str]:
        self._buf += text
        return self._take(final=False)

    def flush(self) -> list[str]:
        """The end of the answer."""
        return self._take(final=True)

    def _take(self, final: bool) -> list[str]:
        pieces = []
        while self._buf.strip():
            end = self._end()
            if end is None and final:
                end = len(self._buf)
            limit, so_far = self.FIRST if self._first else self.LONG, len(self._buf) if end is None else end
            if so_far > limit:   # cut at the last comma within the limit, or else at the first one after it
                cuts = [m.end() for m in _CLAUSE.finditer(self._buf, 0, so_far) if m.end() >= self.MIN_CLAUSE]
                end = max((c for c in cuts if c <= limit), default=cuts[0] if cuts else end)
            if end is None:
                break
            piece, self._buf = self._buf[:end].strip(), self._buf[end:]
            if piece:
                pieces.append(piece)
                self._first = False
        return pieces

    def _end(self) -> int | None:
        for m in _END.finditer(self._buf):
            if not _NOT_AN_END.search(self._buf[:m.end()]):
                return m.end()
        return None
