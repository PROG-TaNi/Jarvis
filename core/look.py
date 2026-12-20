"""What colour Jarvis has: one you choose, the mood of what it's saying, or the time of day. Worked out on the laptop, without the AI."""
from __future__ import annotations

import re
import unicodedata

GOLD = "#FF961E"
FOLLOWS = ("one", "mood", "day")

# key: (name in the app, colour, words for it)
PRESETS = {
    "gold": ("Jarvis gold", GOLD, "gold|golden|orange|amber|normal|original|default|usual|sona|sunehra|sunehri|narangi|सुनहरा|सुनहरी|गोल्ड|गोल्डन|नारंगी|ऑरेंज"),
    "blue": ("Arc blue", "#2E7BFF", "blue|arc blue|neela|neeli|नीला|नीली|ब्लू"),
    "cyan": ("Ice", "#1FD0F5", "cyan|ice|ice blue|light blue|sky blue|turquoise|aasmani|आसमानी"),
    "violet": ("Violet", "#9B5CFF", "violet|purple|lavender|baingani|jamuni|बैंगनी|जामुनी|पर्पल"),
    "pink": ("Rose", "#FF4FA0", "pink|rose|magenta|gulabi|गुलाबी|पिंक"),
    "red": ("Crimson", "#FF3A30", "red|crimson|laal|lal|लाल|रेड"),
    "green": ("Emerald", "#25E07A", "green|emerald|hara|hari|हरा|हरी|ग्रीन"),
    "yellow": ("Sun", "#FFCF1F", "yellow|sun|peela|peeli|पीला|पीली|येलो"),
    "white": ("Moonlight", "#C9DAF2", "white|silver|moonlight|grey|gray|safed|chandi|सफ़ेद|सफेद|चाँदी|व्हाइट"),
}

# what Jarvis's answer feels like: (name in the app, colour). "calm" has the colour you chose. How each of them sounds: tts/feeling.py
MOODS = {
    "happy": ("Happy", "#FFCF1F"),
    "funny": ("Joking", "#25E07A"),
    "caring": ("Caring", "#FF4FA0"),
    "sorry": ("Sorry", "#3C74FF"),
    "angry": ("Angry", "#FF1A1A"),
    "warning": ("Careful!", "#FF6A00"),
    "curious": ("Curious", "#9B5CFF"),
}

# the colour of the sky's light, roughly: night blue, violet and rose before sunrise, gold for the day, red and violet at dusk, night blue
_DAY = ((0.0, "#2456FF"), (4.5, "#2F60FF"), (5.6, "#8A58FF"), (6.4, "#FF4C8E"), (7.2, "#FF8220"), (9.0, "#FF9F1E"), (12.5, "#FFB62A"), (15.5, "#FF9F1E"),
        (17.4, "#FF7A22"), (18.4, "#FF5260"), (19.4, "#D04FD0"), (20.4, "#7C58FF"), (21.6, "#2F60FF"), (24.0, "#2456FF"))

# what words say about the mood, in English, Hindi and Hinglish, and how much they count
_SIGNS = {
    "warning": ((2.5, r"\b(be careful|careful!|watch out|beware|warning|danger(ous)?|scam|phishing|fraud|do not (open|click|share|pay)|don'?t (open|click|share|pay)|savdhaan?|khatra|khatarnak)\b|सावधान|ख़तर|खतर|धोखा"),
                (1.5, r"\b(urgent(ly)?|immediately|right away|almost (full|empty)|running (low|out)|battery is (low|down)|low battery|suspicious|risky?|overdue|deadline|turant)\b|तुरंत|जोखिम|बैटरी कम")),
    "angry": ((2.0, r"\b(that('s| is) not (ok|okay|fair|acceptable|funny)|how dare|i('m| am) (angry|furious|annoyed)|enough is enough|unacceptable|cut it out|gussa|bahut ho gaya|had ho gayi)\b|गुस्सा|ग़ुस्सा|बहुत हो गया|हद हो गई"),),
    "sorry": ((2.0, r"\b(sorry|apologi[sz]e|unfortunately|sad(ly)?|passed away|condolences?|heartbreaking|maaf|afsos|dukh)\b|माफ़|माफ|अफ़सोस|अफसोस|दुख"),
              (1.4, r"\b(couldn'?t|didn'?t work|can'?t (find|open|do|read|reach|see)|was(n'?t| not) able|unable|failed|no luck|went wrong|lost|nahi(n)? (ho paya|ho saka|mila|mili|khul))\b|नहीं (हो पाया|हो सका|मिला|मिली|खुल)|गड़बड़")),
    "caring": ((2.0, r"\b(take care|here for you|proud of you|not alone|get well|feel better|good ?night|sweet dreams|sleep well|you('ve| have) got this|all the best|good luck|apna (khayal|dhyan)|khayal rakh\w*|shubh ratri|dhyan rakhna)\b"
                r"|अपना (ख़याल|ख्याल|खयाल|ध्यान)|ख़याल रख|ख्याल रख|शुभ ?रात्रि|शुभकामना|❤|🤗"),
               (1.2, r"\b(get some rest|take a break|rest (a bit|well)|drink (some )?water|hang in there|with you|love you|miss(ed)? you|aaram|himmat)\b|आराम|हिम्मत|साथ हूँ")),
    "funny": ((2.2, r"\b(ha(ha)+|he(he)+|joke|knock,? knock|just kidding|punch ?line|mazaak|chutkula|majedar)\b|मज़ाक|मजाक|चुटकुला|हाहा|😂|🤣|😄|😜"), (1.2, r"\b(funny|hilarious|silly|pun|why did the)\b|मज़ेदार|मजेदार")),
    "happy": ((2.2, r"\b(congrat(s|ulations)|well done|happy (birthday|new year|diwali|holi)|good news|great (news|job|work)|hooray|yay|badhai( ho)?|shabaa?sh|mubarak)\b|बधाई|शाबाश|मुबारक|जन्मदिन मुबारक|🎉|🥳"),
              (1.2, r"\b((?<!the )great|awesome|wonderful|amazing|fantastic|excellent|brilliant|perfect|glad|happy|enjoy|won|delighted|lovely|welcome|badhiya|khush\w*|mast|jeet\w*|maze)\b|बढ़िया|खुश|ख़ुश|जीत|शानदार|मज़े|😊|😀")),
    "curious": ((1.8, r"\b(did you know|fascinating|interesting(ly)?|mystery|mysterious|curious(ly)?|fun fact|imagine|no one knows|kya aap jaante|dilchasp|rochak|rahasya)\b|क्या आप जानते|दिलचस्प|रोचक|रहस्य"), (1.0, r"\b(wonder(ing)?|scientists|universe|galax(y|ies)|black holes?)\b|ब्रह्मांड")),
}
_SIGNS = {mood: tuple((worth, re.compile(words, re.I)) for worth, words in signs) for mood, signs in _SIGNS.items()}
_NOT = re.compile(r"\b(not|isn'?t|wasn'?t|no|never|don'?t be|nothing to be) (\w+ )?(sorry|sad|happy|great|funny|dangerous|danger|urgent|lost|risky|glad)\b|\bno (danger|risk|problem|worries)\b", re.I)
WORDS = {unicodedata.normalize("NFC", w): key for key, (_, _, words) in PRESETS.items() for w in words.split("|")}


def colour(value) -> str:
    """A colour as "#RRGGBB", from that, from "#RGB", or from a name in English, Hindi or Hinglish. ValueError if it's none of these."""
    text = " ".join(re.sub(r"\b(colou?r|dark|deep|bright|the|rang)\b", " ", unicodedata.normalize("NFC", str(value).lower())).split())
    if m := re.fullmatch(r"#?([0-9a-f]{6}|[0-9a-f]{3})", text):
        h = m[1] if len(m[1]) == 6 else "".join(c * 2 for c in m[1])
        return "#" + h.upper()
    if text in PRESETS or text in WORDS:
        return PRESETS[WORDS.get(text, text)][1]
    raise ValueError(f"I don't know the colour {str(value)[:30]!r}")


def follows(value) -> str:
    if value not in FOLLOWS:
        raise ValueError(f"must be one of {', '.join(FOLLOWS)}")
    return value


def name_of(hexed: str) -> str:
    """The name of a colour, if it has one here."""
    return next((name for name, c, _ in PRESETS.values() if c == hexed), "")


def mix(a: str, b: str, share: float) -> str:
    """Between two colours, in light rather than in numbers, so the middle isn't darker than both."""
    one, two = ([int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (a, b))
    return "#" + "".join(f"{round(((x ** 2.2) * (1 - share) + (y ** 2.2) * share) ** (1 / 2.2)):02X}" for x, y in zip(one, two))


def of_the_day(hour: float) -> str:
    """The colour at this time of day, from 0 to 24: gold in the morning, blue at night, and every step between them."""
    hour %= 24
    for (h0, c0), (h1, c1) in zip(_DAY, _DAY[1:]):
        if h0 <= hour < h1:
            return mix(c0, c1, (hour - h0) / (h1 - h0))
    return _DAY[-1][1]


def mood_of(text: str) -> str:
    """What an answer feels like: one of MOODS, or "calm". The strongest sign wins, and what comes first in MOODS' list of signs wins a draw."""
    text = _NOT.sub(" ", text[:1500].replace("’", "'"))
    best, most = "calm", 1.0
    for mood, signs in _SIGNS.items():
        worth = sum(w * min(2, len(words.findall(text))) for w, words in signs)
        if mood == "happy" and worth:
            worth += 0.3 * min(2, text.count("!"))
        if worth > most:
            best, most = mood, worth
    return best
