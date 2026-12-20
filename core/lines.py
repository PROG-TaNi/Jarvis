"""The few things Jarvis says without asking the AI, mostly when it can't reach the AI."""
from __future__ import annotations

import random
from datetime import datetime

# Hindi lines avoid gendered verbs, so they fit whichever voice is set in config.yaml.
_LINES = {
    "offline": ("I can't get online right now. Check the Wi-Fi, then try me again.",
                "अभी इंटरनेट नहीं चल रहा। वाई-फ़ाई देखकर फिर बोलना।"),
    "no_key": ("I don't have a key for any AI service yet. Add one to the dot E N V file and I'll be able to think.",
               "अभी किसी ए आई सर्विस की चाबी नहीं है। डॉट ई एन वी फ़ाइल में एक डाल दो।"),
    "no_eyes": ("None of the AI services I have a key for can look at pictures. A free Gemini key would fix that.",
                "जिन ए आई सर्विस की चाबी है, उनमें से कोई तस्वीर नहीं देख सकती। जेमिनाई की फ़्री चाबी से काम हो जाएगा।"),
    "not_private": ("Your mail only goes to Groq or Cloudflare, and there is no key for either.", "मेल सिर्फ़ ग्रॉक या क्लाउडफ़्लेयर को भेजे जाते हैं, और उनकी चाबी नहीं है।"),
    "no_search": ("I can't look things up myself without a Groq key.", "ग्रॉक की चाबी के बिना इंटरनेट पर ढूँढा नहीं जा सकता।"),
    "bad_key": ("The AI service rejected my key. Have a look at it in the dot E N V file.",
                "ए आई सर्विस ने चाबी नहीं मानी। डॉट ई एन वी फ़ाइल में देख लो।"),
    "limit": ("That's the free limit used up for now. Try me again in {wait}. The Guide in my app shows how to get more.",
              "अभी के लिए फ़्री लिमिट ख़त्म हो गई। {wait} बाद फिर पूछना। ऐप की गाइड में लिखा है कि और कैसे मिलेगी।"),
    "down": ("The AI service isn't answering right now. Give it a minute.",
             "ए आई सर्विस अभी जवाब नहीं दे रही। एक मिनट बाद फिर पूछना।"),
    "cut": ("Sorry, I lost the connection there.", "माफ़ करना, बीच में कनेक्शन टूट गया।"),
    "error": ("Sorry, something went wrong on my side.", "माफ़ करना, मेरी तरफ़ कुछ गड़बड़ हो गई।"),
    "slow": ("One second.", "एक सेकंड।"),
    "slow_offline": ("I'm offline, so give me a few seconds.", "इंटरनेट नहीं है, इसलिए कुछ सेकंड लगेंगे।"),
    "yes_or_no": ("Sorry, was that a yes or a no?", "माफ़ करना, हाँ या ना?"),
}


def line(name: str, language: str = "en", wait_s: float | None = None) -> str:
    hindi = language == "hi"
    return _LINES[name][hindi].format(wait=_spoken_wait(wait_s, hindi))


def _spoken_wait(seconds: float | None, hindi: bool) -> str:
    minutes = max(1, round((seconds or 60) / 60))
    if minutes < 60:
        return f"{minutes} मिनट" if hindi else "a minute" if minutes == 1 else f"{minutes} minutes"
    hours = max(1, round(minutes / 60))
    return f"{hours} घंटे" if hindi else "an hour" if hours == 1 else f"{hours} hours"


def hello(now: datetime | None = None) -> str:
    return f"{_part_of_day(now)}. I'm here whenever you need me."


def _part_of_day(now: datetime | None) -> str:
    hour = (now or datetime.now()).hour
    return "Good morning" if 4 <= hour < 12 else "Good afternoon" if 12 <= hour < 17 else "Good evening"


def welcome(away_s: float, name: str = "", now: datetime | None = None) -> tuple[str, str]:
    """When the camera sees you again. After hours away it's a new day, or feels like one."""
    comma = f", {name}" if name else ""
    if away_s >= 4 * 3600:
        part = _part_of_day(now)
        return f"{part}{comma}.", f"{'सुप्रभात' if part == 'Good morning' else 'नमस्ते'}{comma}।"
    return random.choice([(f"Welcome back{comma}.", f"फिर से स्वागत है{comma}।"), (f"There you are{comma}.", f"नमस्ते{comma}।"),
                          (f"Hi again{comma}.", f"नमस्ते{comma}, फिर से स्वागत है।")])
