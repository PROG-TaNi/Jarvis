"""Tidying up what speech-to-text heard, without asking any AI.

- removes a leading "Hey Jarvis"
- drops the phrases Whisper invents when it is given noise ("Thank you.")
- recognises "stop", "ruko", "बस" and friends, so they work instantly and offline
- understands a yes or a no, and the few commands you can use while dictating
"""
from __future__ import annotations

import re
import unicodedata
from difflib import get_close_matches

_NAME = "jarvis|jarvice|jervis|jarvas|jarves|जार्विस|जारविस|जर्विस|जॉर्विस|जार्वीस|जाविस"
_LEADING_NAME = re.compile(rf"^\W*(?:(?:hey|hay|hi|hello|ok|okay|yo|हे|हाय|है|हेलो|हैलो|अरे|ओके)\W+)?(?:{_NAME})(?!\w)[\W_]*", re.I)
NAME = re.compile(rf"(?:{_NAME})", re.I)


def normalise(text: str) -> str:
    """Lower case, no punctuation, single spaces. Keeps Hindi vowel signs, which \\w would drop."""
    text = unicodedata.normalize("NFC", text).casefold().replace("'", "").replace("’", "")
    kept = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in text)
    return " ".join(kept.split())


def _phrases(*lines: str) -> frozenset[str]:
    return frozenset(normalise(p) for line in lines for p in line.split(","))


def split_name(text: str, expected: bool = False) -> tuple[bool, str]:
    """"Hey Jarvis, what time is it?" -> (True, "what time is it?")

    `expected` means the recording includes the wake word. Then a near miss such as "Hey Travis"
    counts as well, and if there is none, something else must have sounded like "Hey Jarvis".
    """
    rest, found = _LEADING_NAME.subn("", text, count=1)
    if found:
        return True, rest.strip()
    if expected:
        for word in list(re.finditer(r"[^\s,.!?।]+", text))[:3]:
            if get_close_matches(normalise(word[0]), ("jarvis", "जार्विस"), n=1, cutoff=0.65):
                return True, text[word.end():].lstrip(" ,.!?।-")
    return bool(NAME.search(text)), text.strip()


# --- things Whisper makes up -------------------------------------------------

_ALWAYS_FAKE = _phrases(
    "thanks for watching, thank you for watching, thank you so much for watching, please subscribe",
    "subscribe to my channel, like and subscribe, subtitles by the amara org community",
    "देखने के लिए धन्यवाद, सब्सक्राइब करें, चैनल को सब्सक्राइब करें")
_FAKE_IF_FAINT = _phrases(
    "thank you, thank you very much, thanks, you, bye, bye bye, okay, ok, so, oh, hmm, mm, uh, the, i, yeah",
    "धन्यवाद, शुक्रिया, हाँ, हम्म, अच्छा, जी")


def is_made_up(text: str, voiced_ms: int, confidence: float) -> bool:
    """True if this is probably noise rather than something you said.

    Groq reports "no speech" as 0% even for silence, so this relies on our own voice detector.
    """
    said = normalise(text)
    if not said or said in _ALWAYS_FAKE:
        return True
    return said in _FAKE_IF_FAINT and (voiced_ms < 350 or confidence < 0.75)


# --- Hindi in English letters --------------------------------------------------

_HINGLISH = frozenset("""hai hain kya karo kardo karna karke kar kholo khol chalao chala chalu batao bata mujhe mera meri mere kitna kitni kitne baje nahi nahin
    aur aaj kal abhi accha acha yaar lagao laga dikhao likho kaisa kaise kaisi kaun konsa kahan kab kyun kyu gaana gaane awaaz badhao kam wala wali raha rahi rahe
    hoga hogi chahiye sakta sakte sakti kuch sab bhi toh mausam roko rakho bolo suno dhundo khojo""".split())


def is_hinglish(text: str) -> bool:
    """"volume kam karo" is Hindi, whatever letters it's written in."""
    words = normalise(text).split()
    hits = sum(w in _HINGLISH for w in words)
    return hits >= 2 or hits * 4 > len(words)


# --- yes or no -------------------------------------------------------------------

_YES = frozenset(normalise("""yes yeah yep yup ya sure ok okay alright fine right correct confirm confirmed absolutely definitely haan han haa ji theek thik bilkul
    karo kardo chalega sahi हाँ हां हा जी ठीक बिल्कुल बिलकुल करो सही यस या ओके चलेगा""").split())
_YES_PHRASES = _phrases("do it, go ahead, go for it, please do, of course, kar do, kar de, कर दो, कर दे, कर दीजिए")
_NO = frozenset(normalise("""no nope nah not dont never stop cancel wait nothing nahi nahin nahii mat ruko rehne rahne chhodo chodo
    नहीं नही न मत रुको रहने छोड़ो नो कैंसल कैंसिल स्टॉप""").split())
_UNSURE = frozenset(normalise("but first after before later instead lekin pehle baad maybe लेकिन पहले बाद मगर शायद").split())


def yes_or_no(text: str) -> bool | None:
    """Your answer to a question from Jarvis. None if it's not clear: only a clear yes may count as one."""
    said = normalise(text)
    words = said.split()
    if _NO & set(words) or said in ("na", "na na", "ना", "ना ना"):
        return False
    if not words or len(words) > 7 or _UNSURE & set(words):
        return None
    return True if words[0] in _YES or any(f" {p} " in f" {said} " for p in _YES_PHRASES) else None


# --- dictation ---------------------------------------------------------------------

_DICTATION = {**dict.fromkeys(_phrases("stop, stop it, stop dictation, stop dictating, end dictation, stop typing, dictation off, finish dictation, ruko, bas, bas karo",
                                       "dictation band karo, dictation band kar do, dictation stop karo, रुको, बस, बस करो, डिक्टेशन बंद करो, डिक्टेशन बंद कर दो, डिक्टेशन बंद",
                                       "स्टॉप, स्टॉप डिक्टेशन, डिक्टेशन स्टॉप करो"), "stop"),
              **dict.fromkeys(_phrases("new line, newline, next line, नई लाइन, न्यू लाइन, अगली लाइन, nayi line"), "line"),
              **dict.fromkeys(_phrases("new paragraph, next paragraph, नया पैराग्राफ, न्यू पैराग्राफ"), "paragraph"),
              **dict.fromkeys(_phrases("scratch that, delete that, undo that, remove that, वह हटाओ, उसे हटाओ, इसे हटाओ, हटाओ, ise hatao, wo hatao, hatao"), "take back")}


def dictation_command(text: str) -> str | None:
    """"stop", "line", "paragraph" or "take back" if that's all you said. Everything else is meant to be typed."""
    return _DICTATION.get(normalise(text))


# --- stop --------------------------------------------------------------------

_STOP = _phrases(
    "stop, stop it, stop that, stop stop, stop talking, cancel, cancel that, never mind, nevermind, forget it",
    "quiet, be quiet, shut up, enough, thats enough, hush, silence, nothing, go to sleep",
    "ruko, ruk jao, ruk ja, rukna, bas, bas bas, bas karo, bas kar, bas ho gaya, chup, chup karo, chup raho, chup ho jao",
    "rehne do, rahne do, jaane do, jane do, chhodo, chodo, kuch nahi, kuch nahin",
    "रुको, रुक जाओ, रुक जा, रुकना, बस, बस बस, बस करो, बस कर, बस हो गया, चुप, चुप करो, चुप रहो, चुप हो जाओ",
    "रहने दो, जाने दो, छोड़ो, कुछ नहीं, स्टॉप, कैंसल, कैंसिल, शट अप")
_FILLER = _phrases("ok, okay, please, hey, oh, no, now, jarvis, just, अच्छा, अरे, अब, प्लीज़, जार्विस, yaar, यार")
_MISHEARD_STOP = _phrases("bus, boss, buzz, rocco, rook, rupo, roko, choop, chop, chip, stuff")
_ONE_WORD_STOP = [w for w in _STOP if " " not in w and len(w) > 2]


def is_stop(text: str, interrupting: bool = False) -> bool:
    """Did you just want Jarvis to be quiet?

    Right after you interrupt, a single word that merely sounds like "stop" counts too:
    Whisper often mishears one short word on its own ("SOP.").
    """
    said = normalise(text)
    if said in _STOP:
        return True
    words = [w for w in said.split() if w not in _FILLER]
    if " ".join(words) in _STOP:
        return True
    if interrupting and len(words) == 1:
        return words[0] in _MISHEARD_STOP or bool(get_close_matches(words[0], _ONE_WORD_STOP, n=1, cutoff=0.75))
    return False
