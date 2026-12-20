"""Simple commands that Jarvis understands by itself: instant, free, and they work offline too.

Only a whole phrase counts. "Open Notepad" is a simple command; "open Notepad and write a poem" goes to the AI.
The words are in English, Hinglish and Hindi, because speech-to-text writes all three.
"""
from __future__ import annotations

import re
from typing import Callable

from stt.phrases import normalise
from core import look
from tools import apps, browser, win
from tools.base import Call, Problem, nfc
from tools.names import SURE, best

# --- numbers and lengths of time -------------------------------------------------------------------

_NUMBERS: dict[str, float] = {nfc(word): value for value, words in {
    0: "zero शून्य ज़ीरो जीरो", 1: "one a an ek एक", 2: "two दो", 3: "three teen तीन", 4: "four char chaar चार", 5: "five paanch panch पाँच पांच",
    6: "six chhe che छह छः छे", 7: "seven saat सात", 8: "eight aath आठ", 9: "nine nau नौ", 10: "ten das दस", 11: "eleven gyarah ग्यारह",
    12: "twelve barah baarah बारह", 13: "thirteen तेरह", 14: "fourteen चौदह", 15: "fifteen pandrah पंद्रह पन्द्रह", 16: "sixteen सोलह",
    17: "seventeen सत्रह", 18: "eighteen अठारह", 19: "nineteen उन्नीस", 20: "twenty bees बीस", 25: "pachees pachis पच्चीस", 30: "thirty tees तीस",
    35: "पैंतीस", 40: "forty chalis chaalis चालीस", 45: "पैंतालीस", 50: "fifty pachas pachaas पचास", 55: "पचपन", 60: "sixty साठ", 65: "पैंसठ",
    70: "seventy sattar सत्तर", 75: "पचहत्तर", 80: "eighty assi अस्सी", 85: "पचासी", 90: "ninety nabbe नब्बे", 95: "पंचानवे", 100: "hundred sau सौ",
    0.5: "half aadha aadhe आधा आधे", 1.5: "dedh डेढ़", 2.5: "dhai dhaai ढाई", 1.25: "सवा"}.items() for word in words.split()}
_WORDS = "|".join(sorted(_NUMBERS, key=len, reverse=True))
_N = rf"(?:\d+(?:\.\d+)?|(?:साढ़े |sadhe |half )?(?:{_WORDS})(?: (?:one|two|three|four|five|six|seven|eight|nine|hundred))?)"

_UNITS = {3600: "hours?|hrs?|ghante|ghanta|ghanton|घंटे|घंटा|घण्टे|घण्टा|घंटों", 60: "minutes?|mins?|minat|मिनट|मिनिट|मिनटों",
          1: "seconds?|secs?|sekand|सेकंड|सेकेंड|सेकण्ड"}
_PIECE = re.compile(nfc(rf"(?:(?P<n>{_N}) (?:and (?P<half>a half) )?)?(?:(?P<h>{_UNITS[3600]})|(?P<m>{_UNITS[60]})|(?P<s>{_UNITS[1]}))"
                        rf"(?P<half2> and a half| and half)?"))


def number(text: str) -> float:
    """"fifty", "twenty five", "half a", "साढ़े तीन", "12" -> a number."""
    words = nfc(text).split()
    if words[0] in (nfc("साढ़े"), "sadhe"):
        return number(" ".join(words[1:])) + 0.5
    if words[0] == "half":
        return 0.5
    values = [float(w) if w[0].isdigit() else _NUMBERS[w] for w in words]
    return values[0] * 100 if values[1:] == [100] else sum(values)


def duration(text: str) -> float | None:
    """"1 hour 30 minutes", "half an hour", "डेढ़ घंटे" -> seconds. None if there is anything else in the text."""
    total, rest = 0.0, text.strip()
    while rest:
        if not (m := _PIECE.match(rest)):
            return None
        unit = 3600 if m["h"] else 60 if m["m"] else 1
        total += ((number(m["n"]) if m["n"] else 1) + (0.5 if m["half"] or m["half2"] else 0)) * unit
        rest = re.sub(nfc(r"^(?:and|aur|और)\b\s*"), "", rest[m.end():].strip())
    return total or None


# --- the phrases --------------------------------------------------------------------------------------

_MACROS = {
    "<DO>": "(?:karo|kar do|kardo|kar de|kar dena|karna|kijiye|kar|करो|कर दो|कर दे|कर देना|करना|कीजिए|कर दीजिए|करिए)",
    "<THE>": "(?:the |my |this |that )?",
    "<PC>": "(?:laptop|computer|pc|system|machine|लैपटॉप|लैपटाप|कंप्यूटर|कम्प्यूटर|पीसी|सिस्टम)",
    "<PCT>": "(?: ?(?:percent|per cent|प्रतिशत|परसेंट|फ़ीसदी|फीसदी))?",
    "<N>": f"(?P<n>{_N})",
    "<WIFI>": "(?:wi ?fi|internet|वाई ?फ़ाई|वाई ?फाई|इंटरनेट)",
    "<SONG>": "(?:music|songs?|videos?|track|playback|movie|gaana|gana|gaane|gane|गाना|गाने|म्यूज़िक|म्यूजिक|वीडियो|सॉन्ग|मूवी)",
    "<ON>": "(?P<on>on|chalu|चालू|ऑन)", "<OFF>": "(?:off|band|बंद|ऑफ़|ऑफ)",
    "<TIMER>": "(?:timers?|alarms?|countdown|टाइमर|अलार्म)",
    "<SET>": "(?:set|start|create|put|make|add|give me)",
    "<LAGAO>": "(?: (?:lagao|laga do|laga de|lagana|set <DO>|start <DO>|shuru <DO>|लगाओ|लगा दो|लगा दे|लगाना|लगा दीजिए|सेट <DO>|शुरू <DO>|चालू <DO>|स्टार्ट <DO>))?",
    "<KHOL>": "(?:kholo|khol do|khol de|kholna|open <DO>|chalao|chala do|chalu <DO>|start <DO>|खोलो|खोल दो|खोल दे|खोलना|खोलिए|खोल दीजिए|ओपन <DO>|चलाओ|"
              "चला दो|चालू <DO>|स्टार्ट <DO>)",
    "<BAND>": "(?:band <DO>|close <DO>|बंद <DO>|क्लोज़ <DO>|क्लोज <DO>)",
    "<THIS>": "(?:this|it|that|the|this window|the window|current window|yeh|ye|isko|ise|यह|ये|इसे|इसको|यह विंडो|ये विंडो|विंडो|window)",
}


def _compile(pattern: str) -> re.Pattern:
    while (expanded := re.sub("<[A-Z]+>", lambda m: _MACROS.get(m[0], m[0]), pattern)) != pattern:
        pattern = expanded
    return re.compile(nfc(pattern), re.I)


_RULES: list[tuple[re.Pattern, Callable]] = []


def _rule(make: Callable | Call, *patterns: str) -> None:
    """`make` turns a match into a tool call, or into None if it's better left to the AI."""
    for pattern in patterns:
        _RULES.append((_compile(pattern), (lambda m, ctx, call=make: Call(call.name, dict(call.args))) if isinstance(make, Call) else make))


def _a_level(tool: str, noun: str, step: int, up: str, down: str) -> None:
    """Volume and brightness work the same way."""
    def change(sign: int) -> Callable:
        return lambda m, ctx: Call(tool, {"change": sign * (round(number(m["n"])) if m["n"] else step)})

    def level(m, ctx) -> Call | None:
        return Call(tool, {"level": round(number(m["n"]))}) if 0 <= number(m["n"]) <= 100 else None

    noun = f"<THE>(?:{noun})"
    by = "(?:(?: by)? <N><PCT>)?"
    _rule(Call(tool, {"level": 100}), f"(?:set |turn |put )?{noun}(?: to| at| up)? (?:max|maximum|full|फुल|फ़ुल|पूरा|poora)(?: <DO>)?", f"(?:full|max|maximum) {noun}")
    _rule(Call(tool, {"level": 50}), f"(?:set |turn |put )?{noun}(?: to| at)? (?:half|aadha|aadhi|आधा|आधी)(?: <DO>)?", f"half {noun}")
    _rule(level, f"(?:set |put |turn |change |make |bring |keep )?{noun}(?: level)?(?:(?: up| down)? (?:to|at|ko|को))? <N><PCT>(?: (?:par|pe|पर|पे))?(?: (?:set |सेट )?<DO>| rakho| रखो)?",
          f"(?:increase|raise|decrease|reduce|lower) {noun} to <N><PCT>", f"(?:turn|bring) (?:up|down) {noun} to <N><PCT>")
    _rule(change(1), f"(?:turn|crank|bring) up {noun}{by}", f"(?:turn|crank|bring) {noun} up{by}", f"(?:increase|raise|boost) {noun}{by}", f"{noun} (?:up|higher|अप){by}",
          f"{noun}(?: ko| को)?(?: thoda| थोड़ा| थोड़ी| aur| और)?(?: <N><PCT>)? (?:badhao|badha do|badha de|badhana|tez <DO>|zyada <DO>|up <DO>|बढ़ाओ|बढ़ा दो|बढ़ा दे|बढ़ाना|"
          f"तेज़ <DO>|तेज <DO>|ज़्यादा <DO>|ज्यादा <DO>|अप <DO>)", f"(?:make it )?(?:{up})(?P<n>)?")
    _rule(change(-1), f"(?:turn|bring) down {noun}{by}", f"(?:turn|bring) {noun} down{by}", f"(?:decrease|reduce|lower) {noun}{by}", f"{noun} (?:down|lower|डाउन){by}",
          f"{noun}(?: ko| को)?(?: thoda| थोड़ा| थोड़ी| aur| और)?(?: <N><PCT>)? (?:kam <DO>|ghatao|ghata do|dheere <DO>|dheemi <DO>|down <DO>|कम <DO>|घटाओ|घटा दो|धीमा <DO>|"
          f"धीमी <DO>|धीरे <DO>|डाउन <DO>)", f"(?:make it )?(?:{down})(?P<n>)?")
    _rule(Call(tool), f"(?:whats|what is|check|tell me) {noun}(?: level| at)?", f"{noun} (?:kitna hai|kitni hai|कितना है|कितनी है)")


_SOUND = "volume|sound|audio|awaaz|awaz|aawaz|avaaz|आवाज़|आवाज|वॉल्यूम|वॉल्युम|वाल्यूम|वोल्यूम|साउंड"
_rule(Call("volume", {"mute": True}), f"mute(?: it| this| that| <THE>(?:{_SOUND}|speakers?|<PC>))?", f"(?:(?:{_SOUND}|<PC>)(?: ko| को)? )?(?:mute|म्यूट)(?: <DO>)?",
      f"(?:turn|switch) off <THE>(?:{_SOUND})", f"(?:{_SOUND}) (?:off|<OFF> <DO>)")
_rule(Call("volume", {"mute": False}), f"un ?mute(?: it| this| that| <THE>(?:{_SOUND}|speakers?|<PC>))?", "(?:un ?mute|अनम्यूट)(?: <DO>)?", f"(?:turn|switch) on <THE>(?:{_SOUND})",
      f"(?:{_SOUND}) (?:on|(?:chalu|on|चालू|ऑन) <DO>)", "(?:mute|म्यूट) (?:hatao|hata do|हटाओ|हटा दो)")
_a_level("volume", _SOUND, 10, "louder|turn it up", "quieter|softer|turn it down|dheere|धीरे")
_a_level("brightness", "(?:screen )?brightness|(?:screen ki |स्क्रीन की )?(?:roshni|brightness|ब्राइटनेस|रोशनी)", 20, "brighter|brighten (?:it|<THE>screen)|make the screen brighter",
         "darker|dimmer|dim (?:it|<THE>screen)|make the screen (?:darker|dimmer)")

_rule(Call("media", {"action": "pause"}), "(?:pause|पॉज़|पॉज|पोज़)(?: (?:it|this|that|<THE><SONG>)| <DO>)?", "stop <THE>(?:<SONG>|playing)",
      "<SONG>(?: ko| को)? (?:roko|rok do|rok de|pause <DO>|stop <DO>|band <DO>|रोको|रोक दो|रोक दे|पॉज़ <DO>|पॉज <DO>|स्टॉप <DO>|बंद <DO>)")
_rule(Call("media", {"action": "play"}), "(?:play|resume|un ?pause|continue|प्ले)(?: (?:it|playing)| <DO>)?", "(?:resume|continue) <THE><SONG>", "(?:phir se|wapas|फिर से|वापस) (?:chalao|चलाओ|चला दो)")
_rule(Call("media", {"action": "next"}), "(?:play )?(?:the )?next(?: one| <SONG>)?", "skip(?: (?:it|this|that|<THE><SONG>|this one))?", "change the song",
      "(?:agla|agle|next|अगला|अगले|नेक्स्ट) (?:<SONG>|wala|वाला)(?: (?:chalao|chala do|lagao|laga do|bajao|चलाओ|चला दो|लगाओ|लगा दो|बजाओ))?", "(?:नेक्स्ट|next) <DO>",
      "<SONG> (?:badlo|badal do|बदलो|बदल दो)")
_rule(Call("media", {"action": "previous"}), "(?:play )?(?:the )?previous(?: one| <SONG>)?", "go back (?:a|one) (?:song|track)",
      "(?:pichla|pichle|पिछला|पिछले) (?:<SONG>|wala|वाला)(?: (?:chalao|chala do|lagao|laga do|bajao|चलाओ|चला दो|लगाओ|लगा दो|बजाओ))?")
_SPOTIFY = "(?: (?:on|in|from|using|with) (?:my )?spotify)"
_CHALAO = "(?:chalao|chala do|bajao|baja do|lagao|laga do|sunao|suna do|play <DO>|चलाओ|चला दो|बजाओ|बजा दो|लगाओ|लगा दो|सुनाओ|सुना दो|प्ले <DO>)"
_GAANE = "(?:gaana|gana|gaane|gane|music|songs?|गाना|गाने|म्यूज़िक|म्यूजिक|सॉन्ग)"
_rule(Call("play_music"), f"(?:do you )?(?:play|put on|start)(?: me| us)? (?:some |any |a few |my )(?:(?:good|nice|random|liked|favou?rite|more) )?(?:songs?|music|tunes){_SPOTIFY}?",
      f"(?:do you )?(?:play|put on|start) (?:(?:the|a|something) ?)?(?:music|songs?)?{_SPOTIFY}", f"(?:play|put on) something(?: nice| good)?{_SPOTIFY}?",
      f"(?:spotify|स्पॉटिफ़ाई|स्पॉटिफाई|स्पॉटीफाई) (?:par|pe|पर|पे) (?:(?:koi|kuch|कोई|कुछ) )?(?:(?:accha|achha|acche|अच्छा|अच्छे)(?: sa| सा)? )?{_GAANE} {_CHALAO}",
      f"(?:koi|kuch|कोई|कुछ) (?:(?:accha|achha|acche|अच्छा|अच्छे)(?: sa| सा)? )?{_GAANE} {_CHALAO}")
_rule(Call("media", {"action": "play"}), f"(?:play|start) <THE>music", f"(?:gaana|gana|gaane|गाना|गाने|म्यूज़िक|म्यूजिक|music) {_CHALAO}")   # goes on, or starts your liked songs
_rule(Call("media", {"action": "what_is_playing"}), "(?:whats|what is) (?:playing|this song|the name of this song)", "(?:what|which) song is (?:this|that|playing|on)",
      "(?:(?:yeh|ye|यह|ये) )?(?:kaun ?sa|konsa|कौन ?सा) (?:gaana|gana|song|गाना|सॉन्ग) (?:hai|chal raha hai|baj raha hai|है|चल रहा है|बज रहा है)")

_rule(lambda m, ctx: Call("wifi", {"on": bool(m["on"])}), "(?:turn|switch) (?:<ON>|off) <THE><WIFI>", "(?:turn|switch) <THE><WIFI> (?:<ON>|off)", "<THE><WIFI>(?: ko| को)? (?:<ON>|<OFF>)(?: <DO>)?",
      "(?:(?P<on>enable|connect)|disable|disconnect) <THE><WIFI>")

_BATTERY = "(?:battery|charge|बैटरी|चार्ज)"
_rule(Call("computer_status", {"about": "battery"}), f"(?:whats |what is |hows |how is |check )?<THE>{_BATTERY}(?: (?:level|status|percentage|percent|life|left))?",
      f"how much {_BATTERY}(?: (?:is|do i have|have i got|does it have))?(?: left| remaining)?", "is (?:it|<THE><PC>) charging",
      f"{_BATTERY} (?:kitni|kitna|कितनी|कितना)(?: percent| प्रतिशत| परसेंट)?(?: (?:hai|bachi hai|bachi|है|बची है|बची))?", f"(?:kitni|कितनी) {_BATTERY} (?:hai|bachi hai|है|बची है)")
_rule(Call("computer_status", {"about": "performance"}), "(?:whats |what is |hows |how is |check )?<THE>(?:cpu|processor|ram|memory)(?: (?:usage|use|load|status))?",
      "how much (?:ram|memory) (?:is|am i)(?: being)? (?:used|using|free|left)", "(?:hows|how is) <THE><PC>(?: doing| running)?")
_rule(Call("computer_status", {"about": "network"}), "am i (?:online|connected)(?: to the internet)?", "is <THE><WIFI> (?:on|working|connected)", "(?:which|what) (?:wifi|network) (?:am i on|is this)")

_rule(lambda m, ctx: Call("screenshot", {"area": "window"} if m["window"] else {}), "(?:(?:take|grab|capture|get|click|save) )?(?:a |the |me a )?screen ?shot(?: of)?(?: <THE>(?:(?P<window>window)|screen|page))?",
      "capture <THE>(?:(?P<window>window)|screen)", "(?:ek |एक )?(?:screen ?shot|स्क्रीन ?शॉट) (?:lo|le lo|lelo|lena|le|khicho|nikalo|लो|ले लो|लेना|ले|खींचो|निकालो)(?P<window>)?")

_rule(Call("power", {"action": "cancel"}), "(?:cancel|stop|abort) (?:the )?(?:shut ?down|restart|reboot|sleep)", "(?:shut ?down|restart|शटडाउन|रीस्टार्ट) (?:cancel|कैंसल|कैंसिल|रद्द) <DO>")
_rule(Call("power", {"action": "lock"}), "lock(?: (?:it|<THE>(?:screen|<PC>)))?", "(?:(?:screen|<PC>|स्क्रीन)(?: ko| को)? )?(?:lock|लॉक) <DO>")
_rule(Call("power", {"action": "sleep"}), "(?:put|send) (?:it|<THE><PC>) to sleep", "sleep <THE><PC>", "<PC>(?: ko| को)? (?:sula do|sleep <DO>|सुला दो|स्लीप <DO>|स्लीप मोड में डालो)")
_rule(Call("power", {"action": "shut_down"}), "shut ?down(?: (?:it|<THE><PC>))?", "(?:power|switch|turn) off <THE><PC>", "(?:power|switch|turn) <THE><PC> off",
      "<PC>(?: ko| को)? (?:band|shut ?down|off|बंद|शट ?डाउन|ऑफ़|ऑफ) <DO>", "(?:shut ?down|शट ?डाउन) <DO>")
_rule(Call("power", {"action": "restart"}), "(?:restart|reboot)(?: (?:it|<THE><PC>))?", "(?:<PC>(?: ko| को)? )?(?:restart|reboot|रीस्टार्ट|रिस्टार्ट) <DO>")

_rule(Call("clock", {"about": "time"}), "(?:(?:whats|what is|tell me|check) )?(?:the )?(?:current )?time(?: is it)?(?: right)?", "what time is it", "do you (?:have|know) the time",
      "(?:(?:abhi|अभी) )?(?:time|samay|टाइम|समय)(?: kya| क्या)?(?: (?:hua|ho raha|हुआ|हो रहा|हो गया))?(?: (?:hai|है))?(?: (?:batao|बताओ))?",
      "(?:(?:abhi|अभी) )?(?:kitne|कितने) (?:baje|बजे)(?: (?:hain|hai|हैं|है|रहे हैं))?")
_rule(Call("clock", {"about": "date"}), "(?:(?:whats|what is|tell me) )?(?:the |todays )?date(?: is it)?(?: today)?", "what (?:date|day) is (?:it|today)(?: today)?",
      "(?:whats|what is) todays (?:date|day)", "(?:aaj|आज)(?: ki| की)? (?:kya |kaunsi |kaun si |kaun ?sa |konsa |क्या |कौन सी |कौन ?सा )?(?:tareekh|tarikh|date|din|day|तारीख़|तारीख|दिन|डेट)(?: (?:kya|क्या))?(?: (?:hai|है))?")


def _set_timer(m, ctx) -> Call | None:
    if not (seconds := duration(m["d"])):
        return None
    label = (m.groupdict().get("label") or "").strip()
    return Call("timer", {"action": "set", "seconds": seconds} | ({"label": label} if label else {}))


def _if_timer(call: Call) -> Callable:
    return lambda m, ctx: call if ctx.timers.left() else None


_rule(_set_timer, "(?:<SET> )?(?:me )?(?:a |an |the |another )?<TIMER>(?: for| of)? (?P<d>.+?)(?: (?:for|called|named) (?P<label>.+))?",
      "(?:<SET> )?(?:me )?(?:a |an |another )?(?P<d>.+?) <TIMER>(?: (?:for|called|named) (?P<label>.+))?", "remind me in (?P<d>.+?) (?:to|about) (?P<label>.+)",
      "remind me (?:to|about) (?P<label>.+) in (?P<d>.+)", "in (?P<d>.+?) remind me (?:to|about) (?P<label>.+)", "(?:wake|call) me(?: up)? in (?P<d>.+)",
      "(?P<d>.+?)(?: (?:ka|ke|ki|का|के|की))?(?: (?:liye|लिए))?(?: (?:ek|एक))? <TIMER><LAGAO>")
_rule(Call("timer", {"action": "cancel"}), "(?:cancel|stop|delete|clear|remove|turn off|end) (?:all )?<THE><TIMER>", "<TIMER> (?:cancel|band|stop|बंद|कैंसल|कैंसिल|रद्द) <DO>", "<TIMER> (?:hatao|hata do|हटाओ|हटा दो)")
_rule(_if_timer(Call("timer", {"action": "check"})), "(?:how much time|how long)(?: (?:is|do i have))? left(?: on <THE><TIMER>)?", "(?:check )?<THE><TIMER>(?: status| check)?",
      "(?:<TIMER>(?: mein| में)? )?(?:kitna|कितना) (?:time|samay|समय|टाइम) (?:bacha hai|baki hai|बचा है|बाकी है|बाक़ी है)")

_rule(Call("dictation", {"on": True}), "(?:(?:start|begin|take|turn on|enable) )?(?:the )?(?:dictation|dictating)(?: mode)?", "(?:type|write)(?: down)? (?:what|everything) i say",
      "(?:dictation|डिक्टेशन)(?: (?:shuru|chalu|start|on|शुरू|चालू|ऑन|स्टार्ट) <DO>)?", "jo (?:main|mai) (?:bolu|bolun|bolta hu) (?:wo|woh|vo) (?:likho|type <DO>)", "जो मैं बोलूँ? (?:वो|वह) (?:लिखो|टाइप <DO>)")
_rule(Call("dictation", {"on": False}), "(?:stop|end|turn off) (?:the )?(?:dictation|dictating)", "(?:dictation|डिक्टेशन) (?:band|stop|off|बंद|स्टॉप|ऑफ़) <DO>")


def _weather(m, ctx) -> Call:
    return Call("weather", {"day": "tomorrow"} if m["tomorrow"] else {})


_rule(_weather, "(?:(?:whats|what is|hows|how is|tell me|check|show me) )?(?:the )?weather(?: like)?(?: going to be(?: like)?)?(?: (?:today|now|right now|outside|(?P<tomorrow>tomorrow)))?",
      "(?:will it|is it going to) rain(?: (?:today|(?P<tomorrow>tomorrow)))?",
      "(?:(?:aaj|आज|(?P<tomorrow>kal|कल)) )?(?:ka |का )?(?:mausam|मौसम)(?: (?:kaisa|कैसा))?(?: (?:hai|rahega|hoga|batao|है|रहेगा|होगा|बताओ))?")

# --- whatever is in front ---

_IN_BROWSER = {"ctrl+t": "new_tab", "ctrl+w": "close_tab", "ctrl+shift+t": "reopen_tab", "ctrl+tab": "next_tab", "ctrl+shift+tab": "previous_tab", "f5": "reload", "alt+left": "back",
               "alt+right": "forward", "ctrl+plus": "zoom_in", "ctrl+minus": "zoom_out"}


def _on_the_page(keys: str) -> Callable:
    """If you typed it in Jarvis's own app, that one is in front, and the browser behind it is meant."""
    def make(m, ctx) -> Call:
        front = win.foreground() if keys in _IN_BROWSER else None
        mine = front is not None and front.title == "Jarvis" and front.program in ("python", "pythonw")
        return Call("use_browser", {"action": _IN_BROWSER[keys]}) if mine else Call("press_keys", {"keys": keys})
    return make


for _keys, _phrases in {
    "ctrl+c": ["copy(?: (?:that|this|it))?", "(?:copy|कॉपी) <DO>"], "ctrl+v": ["paste(?: (?:that|this|it|here))?", "(?:paste|पेस्ट) <DO>"], "ctrl+x": ["cut (?:that|this|it)"],
    "ctrl+a": ["select (?:all|everything)", "(?:sab|सब|सब कुछ) (?:select|सेलेक्ट) <DO>"], "ctrl+s": ["save(?: (?:it|this|that|<THE>(?:file|document)))?", "(?:(?:file|फ़ाइल|फाइल) )?(?:save|सेव) <DO>"],
    "ctrl+t": ["(?:open )?(?:a )?new tab", "(?:new tab|naya tab|नया टैब|न्यू टैब) <KHOL>"], "ctrl+w": ["close (?:the |this |current )?tab", "(?:tab|टैब) <BAND>"],
    "ctrl+shift+t": ["reopen (?:the )?(?:last |closed )?tab"], "ctrl+tab": ["next tab", "अगला टैब"], "ctrl+shift+tab": ["previous tab", "पिछला टैब"],
    "f5": ["(?:refresh|reload)(?: (?:it|<THE>(?:page|tab)))?", "(?:page |पेज )?(?:refresh|reload|रिफ़्रेश|रिफ्रेश) <DO>"], "alt+left": ["go back(?: a page)?", "(?:peeche|पीछे) (?:jao|जाओ)"],
    "alt+right": ["go forward(?: a page)?"], "ctrl+plus": ["zoom in", "ज़ूम इन(?: <DO>)?"], "ctrl+minus": ["zoom out", "ज़ूम आउट(?: <DO>)?"], "f11": ["(?:go )?full ?screen", "exit full ?screen"],
    "ctrl+home": ["(?:scroll|go) to the top"], "ctrl+end": ["(?:scroll|go) to the (?:bottom|end)"],
}.items():
    _rule(_on_the_page(_keys), *_phrases)
_rule(Call("mouse", {"action": "scroll_down"}), "(?:scroll|page) down", "(?:(?:neeche|niche|नीचे) )(?:scroll |स्क्रॉल )?(?:<DO>|jao|जाओ)")
_rule(Call("mouse", {"action": "scroll_up"}), "(?:scroll|page) up", "(?:(?:upar|oopar|ऊपर) )(?:scroll |स्क्रॉल )?(?:<DO>|jao|जाओ)")
_rule(Call("mouse", {"action": "click"}), "click(?: (?:here|it|this|that))?", "(?:yahan |यहाँ |यहां )?(?:click|क्लिक) <DO>")
_rule(Call("mouse", {"action": "double_click"}), "double click(?: (?:here|it|this|that))?", "(?:double click|डबल क्लिक) <DO>")
_rule(Call("mouse", {"action": "right_click"}), "right click(?: (?:here|it|this|that))?", "(?:right click|राइट क्लिक) <DO>")


def _press(m, ctx) -> Call | None:
    from tools.hands import parse_keys

    keys = re.sub(r"\s+", "+", re.sub(r"\b(?:plus|and|the|key|button)\b", " ", m["keys"]).strip())
    keys = {nfc("एंटर"): "enter", nfc("एस्केप"): "escape", nfc("टैब"): "tab", nfc("स्पेस"): "space"}.get(keys, keys)
    try:
        parse_keys(keys)
    except Problem:
        return None
    return Call("press_keys", {"keys": keys})


_rule(_press, "(?:press|hit) (?P<keys>.+)", "(?P<keys>.+?) (?:dabao|daba do|press <DO>|दबाओ|दबा दो|मारो|प्रेस <DO>)")

# --- Jarvis's own app ---

_APP = "(?:app|application|dashboard|window|panel|screen|interface|control panel|ऐप|एप|डैशबोर्ड|विंडो)"
_rule(Call("jarvis_app", {"show": True}), f"(?:open|show|launch|start|bring up|pull up)(?: me)? (?:your|the jarvis|jarvis|jarviss|jarvis s) {_APP}",
      "(?:open|show|launch|bring up|pull up)(?: me)? (?:the |your )?(?:jarvis )?dashboard", "show (?:me )?yourself",
      f"(?:apna|अपना|jarvis|जार्विस)(?: ka| का)? {_APP} (?:<KHOL>|dikhao|dikha do|दिखाओ|दिखा दो)")
_rule(Call("jarvis_app", {"show": False}), f"(?:close|hide|minimi[sz]e) (?:your|the jarvis|jarvis|jarviss|jarvis s) {_APP}",
      "(?:close|hide) (?:the |your )?(?:jarvis )?dashboard", f"(?:apna|अपना|jarvis|जार्विस)(?: ka| का)? {_APP} (?:<BAND>|chhupao|छुपाओ)")

_PET = "(?:(?:your|desktop|jarvis|jarviss|jarvis s|golden) )*(?:pet|orb|पेट|ऑर्ब)"
_rule(Call("desktop_pet", {"show": True}), f"(?:show|open|start|bring back|bring out|turn on|switch on|enable|display)(?: me)? <THE>{_PET}", f"(?:turn|switch) <THE>{_PET} on", f"{_PET}(?: ko| को)? (?:dikhao|dikha do|chalu <DO>|on <DO>|<KHOL>|दिखाओ|दिखा दो|चालू <DO>|ऑन <DO>)")
_rule(Call("desktop_pet", {"show": False}), f"(?:hide|close|stop|remove|turn off|switch off|disable|put away) <THE>{_PET}", f"(?:turn|switch) <THE>{_PET} off", f"{_PET}(?: ko| को)? (?:hatao|hata do|chhupao|band <DO>|off <DO>|<BAND>|हटाओ|हटा दो|छुपाओ|ऑफ़ <DO>)")

_HUE = "(?P<hue>" + "|".join(sorted(look.WORDS, key=len, reverse=True)) + ")"
_YOURS = "(?:your|jarvis|jarviss|jarvis s|<THE>pets?|the orbs?|the spheres?)"


def _colour(m, ctx) -> Call:
    return Call("jarvis_colour", {"colour": look.WORDS[m["hue"]]})


_rule(_colour, f"(?:change|set|turn|make|switch) {_YOURS} colou?r (?:to|into)?(?: the)? ?{_HUE}(?: colou?r)?", f"(?:be|become|turn|go) {_HUE}", f"(?:make|turn) (?:yourself|<THE>{_PET}|the sphere) {_HUE}",
      f"(?:apna|अपना|jarvis ka|जार्विस का) (?:colou?r|rang|रंग|कलर) {_HUE} (?:<DO>|rakho|रखो)", f"{_HUE} (?:ho jao|ban jao|हो जाओ|बन जाओ)")
_rule(Call("jarvis_colour", {"follow": "day"}), f"(?:change|set|match|switch) {_YOURS} colou?r (?:with|to|by|as per|according to|depending on) (?:the )?(?:time of (?:the )?day|time|day)")
_rule(Call("jarvis_colour", {"follow": "mood"}), f"(?:change|set|match|switch) {_YOURS} colou?r (?:with|to|by|as per|according to|depending on) (?:your |the |its )?(?:mood|emotions?|feelings?)")

# --- apps and windows ---

_rule(Call("window", {"action": "show_desktop"}), "(?:(?:show|go to)(?: me)? )<THE>desktop", "minimi[sz]e (?:everything|all|all windows|all the windows)", "(?:desktop|डेस्कटॉप) (?:dikhao|dikha do|दिखाओ|दिखा दो)")


def _window(action: str) -> Callable:
    def make(m, ctx) -> Call | None:
        if not (name := m["name"]) or _THIS.fullmatch(name):
            return Call("window", {"action": action})
        app = ctx.apps.known(name)
        return Call("window", {"action": action, "name": app.name}) if app else None
    return make


_THIS = _compile("<THIS>")
_rule(_window("minimise"), "minimi[sz]e(?: (?P<name>.+))?", "(?:(?P<name>.+?)(?: ko| को)? )?(?:minimi[sz]e|मिनिमाइज़|मिनिमाइज) <DO>")
_rule(_window("maximise"), "maximi[sz]e(?: (?P<name>.+))?", "(?:(?P<name>.+?)(?: ko| को)? )?(?:maximi[sz]e|मैक्सिमाइज़|मैक्सिमाइज) <DO>")
_rule(lambda m, ctx: Call("window", {"action": f"{m['side']}_half"}), "(?:snap|move|put)(?: <THIS>)?(?: (?:to|on))?(?: the)? (?P<side>left|right)(?: side| half)?")


def _close(m, ctx) -> Call | None:
    return _window("close")(m, ctx)


def _open(m, ctx) -> Call | None:
    name = m["name"]
    try:
        target = apps.known(ctx, name, sure=True)
    except Problem:
        return None
    return Call("open_anything", {"name": name}) if target else None


# --- the camera. Before "close ...", because "close the camera" may mean this one -------------------------

def _look(m, ctx) -> Call:
    return Call("look", {"question": m.string})


def _feature(name: str, on: bool | None = None) -> Callable:
    """Switch a camera feature. on=None: the phrase says which way, in its group "on"."""
    return lambda m, ctx: Call("camera_feature", {"feature": name, "on": bool(m["on"]) if on is None else on})


def _camera_off(m, ctx) -> Call | None:
    """If Jarvis isn't using the camera, the Windows camera app may be meant."""
    in_use = ctx.eyes and (ctx.eyes.status["on"] or any(ctx.eyes.status[f] for f in ("greet", "lock", "pause", "hands")))
    return Call("camera_feature", {"feature": "all", "on": False}) if in_use else None


_SEE = "(?:(?:can you )?(?:see|tell me|guess|look) |do you know |(?:dekho|batao|bata|देखो|बताओ|बता|देखकर बताओ) )?"
_rule(_look, f"{_SEE}what (?:am i|im|i am) (?:holding|wearing|showing you)(?: (?:here|up|now|right now|today|in my hands?))?", f"{_SEE}(?:whats|what is)(?: this)?(?: that)? in my (?:right |left )?hands?",
      f"{_SEE}what (?:do i have|have i got) (?:here )?in my (?:right |left )?hands?", "(?:tell me )?what (?:can|do) you see(?: (?:here|now|right now|through the camera))?", "what are you seeing",
      "(?:take a |have a )?look at (?:this|me|that|what im holding|what i am holding|my (?:face|shirt|outfit|hair|dress))", "(?:take|have) a look",
      "how do i look(?: (?:today|now|right now|in this(?: \\w+)?))?", "do i look (?:good|ok|okay|nice|fine|alright|all right|presentable)(?: (?:today|now|in this(?: \\w+)?))?",
      "does this (?:suit me|look (?:good|ok|okay|nice) on me)", "how does this look on me", "what colou?r (?:am i wearing|is my (?:shirt|t ?shirt|top|dress|jacket|sweater|hoodie))",
      f"{_SEE}(?:(?:yeh?|यह|ये) )?(?:mere|मेरे) (?:haa?th|हाथ) (?:mein|me|main|में|मे) (?:(?:yeh?|यह|ये) )?(?:kya|क्या) (?:hai|है)",
      f"{_SEE}(?:maine|mene|मैंने|मैने)(?: (?:haa?th|हाथ) (?:mein|me|में))? (?:kya|क्या) (?:pakda|pakra|pehna|pahna|पकड़ा|पकड़|पकड़े|पहना|पहन)(?: (?:hua|rakha|हुआ|रखा))? (?:hai|है)",
      "(?:(?:tumhe|tumhein|aapko|apko|tujhe|camera mein|तुम्हें|तुम्हे|आपको|तुझे|कैमरे में|कैमरा में) )?(?:kya kya|kya|क्या क्या|क्या) (?:dikh|dikhai de|दिख|दिखाई दे) (?:raha|रहा) (?:hai|है)",
      "(?:main|mai|मैं|में) (?:kaisa|kaisi|कैसा|कैसी) (?:lag|dikh|लग|दिख) (?:raha|rahi|रहा|रही) (?:hoo?n|hu|हूँ|हूं|हु|हू)",
      "(?:yeh?|ise|isko|mujhe|idhar|यह|ये|इसे|इसको|मुझे|इधर) (?:dekho|देखो|देखिए|देख)")
_rule(Call("who_is_there"), "(?:can|do) you (?:even |still )?see me(?: (?:now|right now))?", "(?:tell me )?who am i", "do you (?:know|recogni[sz]e|remember) (?:who i am|me|my face)", "can you recogni[sz]e me",
      "(?:whos|who is) (?:there|here|in front of (?:you|me|the (?:camera|laptop|computer)))", "is (?:there )?(?:anyone|anybody|someone|somebody) (?:there|here)",
      "(?:(?:kya|क्या) )?(?:(?:tum|aap|तुम|आप) )?(?:mujhe|मुझे) (?:pehchante|pehchanti|pahchante|पहचानते|पहचानती) (?:ho|hain|हो|हैं)", "(?:mujhe|मुझे) (?:pehchana|pehchano|पहचाना|पहचानो)",
      "(?:bata(?:o)? |बताओ )?(?:main|mai|मैं) (?:kaun|कौन) (?:hoo?n|hu|हूँ|हूं|हु|हू)", "(?:(?:kya|क्या) )?(?:(?:tum|aap|तुम|आप) )?(?:mujhe|मुझे) (?:dekh|देख) (?:sakte|sakti|pa rahe|pa rahi|सकते|सकती|पा रहे|पा रही) (?:ho|hain|हो|हैं)",
      "(?:(?:kya|क्या) )?(?:main|mai|मैं) (?:dikh|दिख) (?:raha|rahi|रहा|रही) (?:hoo?n|hu|हूँ|हूं|हु|हू)", "(?:wahan |samne |saamne |वहाँ |वहां |सामने )?(?:kaun|कौन) (?:hai|है)(?: (?:wahan|samne|saamne|वहाँ|वहां|सामने))?")
_PHOTO = "(?:photo|photograph|picture|pic|selfie|snap|फ़ोटो|फोटो|तस्वीर|सेल्फ़ी|सेल्फी)"
_rule(Call("take_photo"), f"(?:take|click|snap|capture|get) (?:a |an |my |one |another )?{_PHOTO}(?: (?:of|with) (?:me|us|this|it|the (?:camera|webcam)))?",
      f"(?:(?:ek|meri|hamari|ek aur|एक|मेरी|हमारी|एक और) )?{_PHOTO} (?:lo|le lo|lelo|khicho|kheencho|khinch(?: do| lo)?|click <DO>|लो|ले लो|लेना|खींचो|खीचो|खींच (?:दो|लो)|क्लिक <DO>)")

_HAND = ("(?:(?:hands?|gestures?|fingers?) (?:control|controls|mouse|mode|gestures?|tracking)|gestures?|हैंड (?:कंट्रोल|कन्ट्रोल|माउस|जेस्चर|जेस्चर्स)|"
         "जेस्चर(?: (?:कंट्रोल|कन्ट्रोल|मोड))?|हाथ (?:से|का|वाला) (?:कंट्रोल|कन्ट्रोल|माउस))")
_rule(_feature("hands"), f"(?:turn|switch) (?:<ON>|off) <THE>{_HAND}", f"(?:turn|switch) <THE>{_HAND} (?:<ON>|off)", f"{_HAND}(?: ko| को)? (?:<ON>|<OFF>)(?: <DO>)?")
_rule(_feature("hands", True), f"(?:start|enable|activate|begin|use) <THE>{_HAND}", f"{_HAND}(?: ko| को)? (?:start|shuru|स्टार्ट|शुरू) <DO>",
      "(?:let me |i want to )?(?:control|move|use) the (?:mouse|cursor|pointer) with my (?:hands?|fingers?)", "(?:let me )?use my (?:hand|finger) as (?:a|the) mouse")
_rule(_feature("hands", False), f"(?:stop|disable|deactivate|end|quit|exit|close) <THE>{_HAND}", f"{_HAND}(?: ko| को)? (?:stop|roko|स्टॉप|रोको|हटाओ) ?(?:<DO>)?")
_rule(lambda m, ctx: Call("camera_feature", {"feature": "hands", "on": not (ctx.eyes and ctx.eyes.is_on("hands"))}), _HAND)

_WHEN = "(?:when|whenever|if|once|as soon as|every time)"
_GONE = f"{_WHEN} (?:i|im|i am) ?(?:leave|go away|go|walk away|walk off|get up|step away|am gone|am away|am not here|am not there|gone|away|not here|not there|not around)(?: (?:the (?:desk|room|laptop|chair)|my desk))?"
_BACK = f"{_WHEN} (?:i|im|i am) ?(?:sit down|come back|come|return|arrive|get back|am back|back|here|am here)(?: (?:at (?:the|my) (?:desk|laptop)|home|again))?"
_LOOKING = f"{_WHEN} (?:i|im|i am) ?(?:look away|look somewhere else|turn away|turn around|dont look|stop looking|am not looking|not looking|not watching|stop watching)(?: at (?:it|the screen))?"
_JAB = "(?:(?:jab|agar|जब|अगर) )?"
_JAUN = f"(?:{_JAB}(?:main|mai|मैं) (?:(?:chala|chali|uth kar|uthkar|चला|चली|उठकर|उठ कर) )?(?:jaun|jau|jaaun|jaoon|जाऊँ|जाऊं|जाऊ)(?: (?:to|toh|तो))?|(?:mere|मेरे) (?:jaane|jane|जाने) (?:par|pe|पर|पे|के बाद|ke baad))"
_AAUN = f"(?:{_JAB}(?:main|mai|मैं) (?:(?:wapas|vapas|वापस|वापिस) )?(?:aaun|aau|aaoon|baithu|baithun|आऊँ|आऊं|आऊ|बैठूँ|बैठूं)(?: (?:to|toh|तो))?|(?:mere|मेरे) (?:(?:wapas|वापस) )?(?:aane|ane|आने) (?:par|pe|पर|पे))"
_NA_DEKHUN = f"(?:{_JAB}(?:main|mai|मैं) (?:na|nahi|nahin|idhar udhar|न|ना|नहीं|इधर उधर|कहीं और) (?:dekhun|dekhu|dekh raha|dekh rahi|देखूँ|देखूं|देख रहा|देख रही)(?: (?:hoo?n|hu|हूँ|हूं))?(?: (?:to|toh|तो))?|(?:meri |मेरी )?(?:nazar|नज़र|नजर) (?:hatne|हटने) (?:par|pe|पर|पे))"
_SCREEN = "(?:<PC>|screen|स्क्रीन)"
_rule(_feature("lock", True), f"(?:auto ?)?lock (?:(?:it|up|<THE>{_SCREEN}) )?{_GONE}", f"{_GONE} (?:please )?lock (?:it|<THE>{_SCREEN})", f"{_JAUN} (?:(?:{_SCREEN}|ise|isko|इसे|इसको)(?: ko| को)? )?(?:lock|लॉक) <DO>")
_rule(_feature("lock", False), f"(?:dont|do not|stop|never) (?:auto ?)?lock(?:ing)? (?:(?:it|<THE>{_SCREEN}) )?{_GONE}", f"{_JAUN} (?:{_SCREEN}(?: ko| को)? )?(?:lock|लॉक) (?:mat|na|मत|ना) (?:karna|karo|करना|करो)")
_rule(_feature("greet", True), f"(?:greet|welcome) me {_BACK}", f"say (?:hello|hi|welcome)(?: to me)? {_BACK}", f"{_AAUN} (?:(?:mujhe|मुझे) )?(?:hello|hi|namaste|हेलो|हैलो|हाय|नमस्ते) (?:bolna|kehna|karna|bolo|बोलना|कहना|करना|बोलो)")
_rule(_feature("greet", False), f"(?:dont|do not|stop|never) (?:greet(?:ing)?|welcom(?:e|ing)) me(?: {_BACK})?", f"(?:dont|do not|stop) say(?:ing)? (?:hello|hi)(?: to me)? {_BACK}")
_rule(_feature("pause", True), f"(?:pause|stop) (?:(?:it|<THE><SONG>|whats playing) )?{_LOOKING}", f"{_LOOKING} pause (?:it|<THE><SONG>)", f"{_NA_DEKHUN} (?:<SONG>(?: ko| को)? )?(?:rok dena|rok do|pause <DO>|रोक देना|रोक दो|पॉज़ <DO>|पॉज <DO>)")
_rule(_feature("pause", False), f"(?:dont|do not|stop|never) paus(?:e|ing) (?:(?:it|<THE><SONG>) )?{_LOOKING}")

_rule(lambda m, ctx: Call("learn_face", {"again": True} if m["again"] else {}), "(?:learn|remember|memori[sz]e|save|scan|register|enrol|enroll|study) (?:my face|what i look like)(?P<again> again)?",
      "(?:mera|मेरा) (?:chehra|चेहरा) (?P<again>phir se |dobara |फिर से |दोबारा )?(?:yaad|scan|save|याद|स्कैन|सेव) (?:<DO>|kar lo|karlo|rakho|rakhna|कर लो|रखो|रखना)", "(?:mera|मेरा) (?:chehra|चेहरा) (?P<again>)(?:pehchan lo|पहचान लो)")
_rule(Call("learn_face", {"forget": True}), "(?:forget|delete|remove|erase) (?:my face|what i look like)", "(?:mera|मेरा) (?:chehra|चेहरा) (?:bhool|bhul|delete|भूल|डिलीट) (?:jao|jaana|<DO>|जाओ|जाना)")
_CAM = "<THE>(?:camera|webcam|कैमरा|कैमरे|वेबकैम)(?: ko| को)?"
_ALL_CAM = "(?:(?:all|all of|everything) )?<THE>(?:camera|webcam) (?:features?|functions?|stuff|things)"
_rule(_feature("all", False), f"(?:turn|switch|shut) off {_ALL_CAM}", f"(?:turn|switch) {_ALL_CAM} off", f"(?:stop|disable|deactivate|close) {_ALL_CAM}",
      "(?:camera|webcam|कैमरा|कैमरे) (?:ke|ka|ki|के|का|की) (?:(?:saare|sare|saari|sari|sab|sabhi|सारे|सारी|सब|सभी) )?(?:features?|functions?|kuch|cheezein|cheezen|फ़ीचर्स?|फीचर्स?|कुछ|चीज़ें|चीजें)"
      "(?: ko| को)? <OFF>(?: <DO>)?")
_rule(_camera_off, f"(?:turn|switch) off {_CAM}", f"(?:turn|switch) {_CAM} off", f"(?:stop|close|disable) (?:using )?{_CAM}", f"{_CAM} (?:<OFF>|stop|स्टॉप)(?: <DO>)?", "stop (?:looking(?: at me)?|watching(?: me)?)")
_rule(_feature("all", True), f"(?:turn|switch) on {_CAM}", f"(?:turn|switch) {_CAM} on", f"(?:start|enable) {_CAM}", f"{_CAM} (?:on|chalu|चालू|ऑन)(?: <DO>)?")

# --- the friend ---

_BYSELF = "(?: (?:by yourself|on your own|unasked|without (?:me )?asking|unless i ask(?: you)?|for no reason))"
_rule(Call("speak_up", {"how_often": "never"}), "(?:stop|no more)(?: giving(?: me)?| with)? (?:the |your |these )?(?:suggestions?|recommendations?|reminders to rest|advice|ideas)", f"(?:don ?t|do not|stop|never) (?:talk(?:ing)?|speak(?:ing)?|say(?:ing)? (?:anything|something|things))(?: to me)?{_BYSELF}",
      "only (?:talk|speak)(?: to me)? when i (?:ask|talk|speak|call)(?: (?:to )?you)?", "(?:bina|बिना) (?:pooche|puche|पूछे) (?:mat|मत) (?:bolo|bolna|बोलो|बोलना)")
_rule(Call("speak_up", {"how_often": "often"}), "(?:talk|speak|chat)(?: to| with)? ?(?:me )?more(?: often)?", "(?:give|make)(?: me)? more (?:suggestions?|recommendations?)", f"(?:talk|speak)(?: to me)?{_BYSELF} more often")
_rule(Call("speak_up", {"how_often": "sometimes"}), f"(?:talk|speak|say something|chat)(?: to me| with me)?(?: (?:sometimes|now and then|once in a while)){_BYSELF}?", "(?:give|make)(?: me)? (?:suggestions?|recommendations?) (?:sometimes|now and then|once in a while)")

# --- the browser. Before "close ...", and before "open ..." further down ---

_WHICH = "(?P<which>(?:google )?chrome|crome|brave|comet|(?:microsoft )?edge|(?:mozilla )?firefox|opera|vivaldi|क्रोम|ब्रेव|कॉमेट|कोमेट|एज|फ़ायरफ़ॉक्स|फायरफॉक्स|ओपेरा)(?: browser| ब्राउज़र| ब्राउजर)?"
_PRIV = ("(?:incognito|in cognito|incognitos?|private|in private|inprivate|इनकॉग्निटो|इन्कॉग्निटो|इंकॉग्निटो|इनकोग्निटो|इन्कोग्निटो|प्राइवेट|प्राईवेट)"
         "(?: (?:mode|window|tab|browser|browsing|page|मोड|विंडो|टैब|ब्राउज़र|ब्राउजर|ब्राउज़िंग))*")
_IN_IT = f"(?: (?:in|on|of|with|from|using) (?:the |my )?(?:{_WHICH}|(?:web )?browser))?"
_OPENS = "(?:open|start|launch|go|switch|turn on|show|use|enable|run|get)(?: me)?(?: up)?(?: to| into| in)?(?: a| an| the| my)?(?: new)?"


def _browse(action: str) -> Callable:
    return lambda m, ctx: Call("use_browser", {"action": action} | ({"browser": which} if (which := (m.groupdict().get("which") or "").strip()) else {}))


_rule(_browse("private_window"), f"{_OPENS} {_PRIV}{_IN_IT}", f"{_OPENS} {_WHICH} (?:(?:in|on|with|as|into) )?(?:a |an |the )?(?:new )?{_PRIV}", f"(?:new )?{_WHICH} {_PRIV}", f"(?:new |go )?{_PRIV}{_IN_IT}",
      f"{_WHICH}(?: (?:ka|ke|ki|mein|me|main|ko|का|के|की|में|मे|को|पर))?(?: (?:ek|naya|nayi|new|एक|नया|नई|न्यू))* {_PRIV}(?: (?:mein|me|main|ko|में|मे|को))?(?: <KHOL>)?",
      f"(?:(?:ek|naya|nayi|एक|नया|नई) )*{_PRIV}(?: (?:mein|me|main|ko|में|मे|को))?(?: {_WHICH}(?: ko| को)?)? <KHOL>")
_DEV = "(?:inspect(?:or|ion)?(?: (?:element|mode|elements|window|tool|tools|panel))?|(?:the )?(?:developer|dev|web developer) (?:tools?|mode|options?|window|panel)|devtools|इंस्पेक्ट(?: (?:मोड|एलिमेंट|एलीमेंट))?|डेवलपर (?:टूल्?स|मोड))"
_rule(_browse("inspect"), f"{_OPENS} {_DEV}{_IN_IT}", f"(?:close|exit|leave|quit|turn off|stop|hide) (?:the |my )?{_DEV}{_IN_IT}", f"{_DEV}{_IN_IT}", "inspect (?:this|it|the) ?(?:page|website|site|tab)?",
      f"(?:{_WHICH}(?: (?:mein|me|main|ka|में|मे|का))? )?{_DEV}(?: (?:mein|me|main|ko|में|मे|को))? (?:<KHOL>|<BAND>|jao|jaao|<DO>|जाओ)")
_rule(_browse("pick_element"), "inspect (?:an|one|this|that|the) element", "(?:pick|select) an element(?: to inspect)?")
_rule(_browse("console"), f"{_OPENS} (?:(?:browser|javascript|js|developer|dev|web) )?console{_IN_IT}", "(?:(?:browser|javascript|js) )?(?:console|कंसोल) <KHOL>")
_rule(_browse("page_source"), "(?:show|view|open|see)(?: me)?(?: the)? (?:page s |pages |page |html |website )?(?:source(?: code)?|html)(?: (?:of|for) (?:this|the) (?:page|site|website))?",
      "(?:is |इस )?(?:page |पेज )(?:ka |का )(?:source code|source|code|सोर्स कोड|कोड) (?:dikhao|दिखाओ|<KHOL>)")
_rule(_browse("phone_view"), "(?:show|open|view|see)(?: me)?(?: (?:this|the|it|this page|the page|this site|the site|this website))? (?:in|on|as|like on) (?:a |the )?(?:mobile|phone)(?: (?:view|mode|size|screen))?",
      "(?:open |switch to |turn on |go to )?(?:the )?(?:mobile|phone|responsive) (?:view|mode)", "(?:mobile|phone|मोबाइल|फ़ोन) (?:view|व्यू) (?:<KHOL>|dikhao|<DO>|दिखाओ)")
for _action, _what in {"history": "(?:(?:browsing|browser|web|search) )?history|हिस्ट्री|ब्राउज़िंग हिस्ट्री", "downloads": "(?:(?P<which>chrome|brave|comet|edge|firefox|क्रोम|ब्रेव|कॉमेट)|browser|ब्राउज़र)(?: s| ke| के)? (?:downloads|डाउनलोड्?स?)|downloads (?:page|list|tab)",
                       "bookmarks": "(?:(?:browser|all|all my) )?(?:bookmarks?|favou?rites)(?: (?:page|manager|list))?|बुकमार्क्?स?", "extensions": "(?:(?:browser|chrome|brave|comet|edge) )?(?:extensions?|add ?ons?|plugins?)(?: (?:page|manager|list))?|एक्सटेंशन्?स?",
                       "settings": "(?P<which>chrome|brave|comet|edge|firefox|opera|vivaldi|क्रोम|ब्रेव|कॉमेट|एज)(?: browser)?(?: s| की| ki)? (?:settings?|preferences|सेटिंग्?स?)|browser (?:settings?|preferences)"}.items():
    _has = "which" in _what
    _rule(_browse(_action), f"{_OPENS}(?: all)? (?:{_what}){'' if _has else _IN_IT}", f"(?:{_what})(?: ko| को)? (?:<KHOL>|dikhao|dikha do|दिखाओ|दिखा दो)")
_rule(_browse("bookmark_page"), "(?:bookmark|star|favou?rite) (?:this|it|the)(?: (?:page|site|website|tab|one))?", "(?:add|save) (?:this|it|the page|this page|this site) (?:to|in|as)(?: a)?(?: my)? (?:bookmarks?|favou?rites)",
      "(?:(?:ise|isko|is page ko|इसे|इसको|इस पेज को) )?(?:bookmark|बुकमार्क) <DO>")
_rule(_browse("bookmarks_bar"), "(?:show|hide|toggle)(?: the)? bookmarks? bar")
_rule(_browse("clear_history"), f"(?:clear|delete|erase|remove|wipe)(?: (?:all|my|the|all my))*(?: (?:browser|browsing|web|search|chrome|brave|comet|edge))? (?:history|data|cache|cookies)(?: and (?:cache|cookies|history))?{_IN_IT}",
      "(?:(?:browser|browsing|ब्राउज़र) (?:ki |की )?)?(?:history|cache|हिस्ट्री|कैश) (?:clear|delete|saaf|साफ़|साफ|डिलीट|क्लियर) <DO>")
_rule(_browse("hard_reload"), "(?:hard|force|fully|completely) (?:refresh|reload)(?: (?:it|<THE>(?:page|tab|site)))?", "(?:refresh|reload)(?: (?:it|<THE>(?:page|tab|site)))? (?:without (?:the )?cache|from scratch|completely)")
_rule(_browse("normal_size"), "(?:reset|undo)(?: the)? zoom", "(?:zoom|page) (?:back )?to (?:normal|100|hundred)(?: percent)?(?: size)?", "(?:normal|actual) (?:zoom|size)")
_rule(_browse("print"), "print(?: (?:this|it|the|this page|the page|this website))?(?: page)?", "(?:(?:ise|isko|page|इसे|पेज) )?(?:print|प्रिंट) <DO>")
_rule(_browse("copy_link"), "copy (?:this |the |that )?(?:page s |pages |page |site |website )?(?:link|url|address)(?: (?:of|to) (?:this|the) (?:page|site|website))?", "(?:(?:is page|इस पेज) (?:ka|का) )?(?:link|url|लिंक) (?:copy|कॉपी) <DO>")
_rule(_browse("new_window"), f"(?:open |start )?(?:a |another )?new (?:{_WHICH}|browser) window", f"(?:open |start )?(?:a |another )?new window (?:in|on|of|with) {_WHICH}", f"{_WHICH}(?: (?:ki|ka|mein|की|का|में))? (?:nayi|naya|new|नई|नयी|नया) (?:window|विंडो) <KHOL>")
_rule(_browse("new_tab"), f"(?:open |start )?(?:a |another )?new (?:{_WHICH}|browser) tab", f"(?:open |start )?(?:a |another )?new tab (?:in|on|with) {_WHICH}", f"{_WHICH}(?: (?:mein|main|में))? (?:naya|new|नया|न्यू) (?:tab|टैब) <KHOL>")


def _to_tab(action: str) -> Callable:
    def make(m, ctx) -> Call | None:
        name = m["name"].strip()
        return None if re.fullmatch(r"(?:next|previous|last|new|other|this|current|the|a|another|first|second|third|old|same|all|every|all the|other)(?: one| other)?", name) else Call("use_browser", {"action": action, "text": name})
    return make


_rule(_to_tab("close_tab"), "close (?:the |my )?(?P<name>.+?) tab", "(?P<name>.+?)(?: (?:wala|wale|ka|वाला|वाले|का))? (?:tab|टैब) <BAND>")
_rule(lambda m, ctx: Call("open_anything", {"name": browser.named(m["which"]).label}), "(?:open|start|launch|run) (?:the |my )?" + _WHICH.removesuffix("?"), _WHICH.removesuffix("?") + "(?: ko| को)? <KHOL>")
_rule(_to_tab("go_to_tab"), "(?:go to|switch to|show(?: me)?|open|bring up|take me to)(?: back to)? (?:the |my )?(?P<name>.+?) tab", "(?P<name>.+?)(?: (?:wala|wale|वाला|वाले))? (?:tab|टैब) (?:par|pe|पर|पे) (?:jao|chalo|जाओ|चलो)")
_rule(lambda m, ctx: Call("use_browser", {"action": "find", "text": m["name"]}), "find (?P<name>.+) on (?:this|the) (?:page|website|site)", "(?:search|look) (?:this|the) (?:page|website|site) for (?P<name>.+)")

_rule(_close, "(?:close|quit|exit|क्लोज़|क्लोज) (?P<name>.+)", "(?P<name>.+?)(?: ko| को)? <BAND>")

_NEWS = "(?:news|headlines|khabar(?:en|ein)?|samachar|ख़बरें|खबरें|ख़बर|खबर|समाचार|न्यूज़|न्यूज)"
_NEW = "(?:latest |top |main |big |today s |todays |current )"
_rule(lambda m, ctx: Call("look_up", {"question": f"What are the most important news stories in {ctx.cfg.get('web.country', 'India')} today?"}),
      f"(?:what ?s |what is |what are |tell me |give me |read me |show me |read |any )?(?:in )?(?:the )?{_NEW}*{_NEWS}(?: stories)?(?: today| for today| right now| of the day| please)?",
      f"(?:(?:aaj|abhi|आज|अभी) (?:ki|ke|ka|की|के|का) )?(?:(?:taza|taaza|mukhya|badi|ताज़ा|ताजा|मुख्य|बड़ी) )?{_NEWS}(?: (?:kya hai|kya hain|batao|bata do|sunao|suna do|क्या है|क्या हैं|बताओ|बता दो|सुनाओ|सुना दो))?",
      "what ?s (?:happening|going on) in (?:the world|the news)(?: today)?")

# --- free text: these look at your words as they were written, with capitals and punctuation ---

_AS_WRITTEN: list[tuple[re.Pattern, Callable]] = []
# These are about your own files, so they aren't web searches.
_OWN_FILES = re.compile(r"\b(?:files?|folders?|documents?|pdfs?|laptop|computer|downloads?|notes?|desktop|my)\b|फ़ाइल|फाइल|फ़ोल्डर|फोल्डर|नोट|लैपटॉप|मेरी|मेरे|मेरा", re.I)


_AND_TELL = re.compile(r"\b(?:and|then|aur|phir)\b.*\b(?:tell|let|give|read|explain|summar\w+|say|bata\w*|suna\w*)\b|बता|सुना", re.I)


def _look_up(m, ctx) -> Call | None:
    """"Look up the score": you want to be told, unlike with "search for", which shows you the results."""
    query = m["q"].strip()
    on = re.search(r" (?:on|in) ([\w .]{2,20})$", query)
    if on and best(on[1], ((n, n) for n in ctx.cfg.get("web.search_links", {}) or {}), SURE):
        return None   # "look up earbuds on Amazon"
    return None if _OWN_FILES.search(query) or not 3 < len(query) <= 200 else Call("look_up", {"question": query})


def _search(m, ctx) -> Call | None:
    if _AND_TELL.search(m["q"]):
        return None   # "search for the score and tell me"
    if re.search(r"spotify|स्पॉ?टि", m[0], re.I) and not re.match(r"search|google", m[0], re.I):
        return None   # that's for playing, not for a page of results
    query, site = m["q"].strip(), (m.groupdict().get("site") or "").strip()
    links = ctx.cfg.get("web.search_links", {}) or {}
    known = best(site, ((n, n) for n in links), SURE) if site else None
    if site and not known:
        query = m[0][m.start("q") - m.start():].strip()   # "search for life on Mars": Mars isn't a website
        if m.start("site") < m.start("q"):
            return None
    return None if _OWN_FILES.search(query) or len(query) > 100 else Call("search_web", {"query": query} | ({"site": known} if known else {}))


_NOT_A_NAME = re.compile(r"(?:this|that|it|the|a|an|one|another|other|different|previous|last|first|same|any|some|something|new|more|random|my|him|her|them|one more|something else)(?: one)?", re.I)
_NOT_MUSIC = re.compile(r"\b(?:youtube|videos?|movies?|film|episodes?|netflix|prime|hotstar|files?|recordings?|podcasts?|games?|news|voice ?notes?)\b", re.I)


def _play(m, ctx) -> Call | None:
    """A song by its name. Names in Devanagari go to the AI, which knows how Spotify spells them."""
    g = m.groupdict()
    what, by = (g.get("q") or "").strip(" ,\"'“”"), (g.get("by") or "").strip(" ,\"'“”")
    if not m[0].isascii() or _NOT_MUSIC.search(m[0]) or len(what) > 80:
        return None
    what = re.sub(r"^(?:me |us )?(?:some |a few |the )?(?=\S)", "", what, flags=re.I)
    kind = next((k for k in ("album", "playlist") if k in f"{g.get('kind') or ''} {g.get('after') or ''}".lower()), "song")
    if re.fullmatch(r"songs?|music|tracks?|something", what, re.I) and by:
        return Call("play_music", {"what": by, "kind": "artist"})
    if not what or _NOT_A_NAME.fullmatch(what) or re.fullmatch(r"songs?|music", what, re.I):
        return None
    if (g.get("after") or "").lower() in ("songs", "gaane", "gane"):   # "Punjabi songs", "Arijit Singh songs"
        what, kind = f"{what} songs", "playlist"
    return Call("play_music", {"what": what} | ({"by": by} if by else {}) | ({"kind": kind} if kind != "song" else {}))


def _remember(m, ctx) -> Call | None:
    fact = m["fact"].strip(" ,:")
    if re.match(r"(?:to|me|this|that|it|when|what|where|how|who|my face|your|yourself|us|the time|about)\b", fact, re.I) and not re.match(r"(?:that|this):? \S+ \S+", fact, re.I):
        return None   # "remember to call mum" may be a reminder, and "remember when we ...?" is talk
    if re.fullmatch(r"(?:my|mera|meri|mere) \S+(?: \S+)?", fact, re.I):
        return None   # "remember my birthday": but when is it?
    return Call("remember", {"fact": re.sub(r"^(?:that|this):? ", "", fact, flags=re.I)})


def _note(m, ctx) -> Call:
    return Call("take_note", {"text": m["text"].strip()[:1].upper() + m["text"].strip()[1:]})


def _site_in(m, ctx) -> Call | None:
    """ "Open YouTube in incognito", "search for cheap flights in Brave"."""
    g = m.groupdict()
    what, which = re.sub(r"^(?:the |my )?(?:website|site) ", "", m["q"].strip(" ,\"'“”")), (g.get("which") or g.get("which2") or "").strip()
    if not what or len(what) > 120 or _OWN_FILES.search(what) or re.fullmatch(r"(?:a |an |the )?(?:new |another )*(?:tab|window|page|it|this|that|this page|that page)", what, re.I):
        return None
    if re.search(r"\b(?:and|then|aur|phir)\b", what, re.I) and not re.match(r"search|google", m[0], re.I):
        return None   # more than one thing: for the AI
    return Call("use_browser", {"action": "private_window" if g.get("private") else "open", "text": what} | ({"browser": which} if which else {}))


_WH, _WH2 = _WHICH.replace("(?P<which>", "(?P<which>"), _WHICH.replace("(?P<which>", "(?P<which2>")
_PRIV_ = f"(?P<private>{_PRIV})"

for _make, _patterns in ((_site_in, (
        rf"(?:open|launch|visit|go to|search(?: for)?|google|show me|play|watch) (?P<q>.+?) (?:in|on|using|with) (?:an? |the |my )?(?:new )?(?:{_WH}(?: s)? )?{_PRIV_}(?: (?:in|on|of|with) (?:the |my )?{_WH2})?",
        rf"(?:open|launch|visit|go to|search(?: for)?|google|show me) (?P<q>.+?) (?:in|on|using|with) (?:the |my )?{_WH}",
        rf"(?P<q>.+?)(?: (?:ko|को))? (?:{_WH} (?:mein |me |ke |में |के )?)?{_PRIV_}(?: (?:mein|me|main|में|मे))? (?:<KHOL>|search karo|सर्च करो)",
        rf"(?P<q>.+?)(?: (?:ko|को))? {_WH} (?:mein|me|main|par|pe|में|मे|पर|पे) (?:<KHOL>|search karo|सर्च करो)",
        rf"{_WH} (?:mein|me|main|par|pe|में|मे|पर|पे) (?P<q>.+?)(?: (?:ko|को))? (?:<KHOL>|search karo|सर्च करो)")), (_open, (
        r"(?:open|launch|start|run|fire up|bring up|ओपन)(?: up)? (?P<name>.+)", r"(?:go to|switch to|take me to|visit|show me) (?P<name>.+)",
        r"(?P<name>.+?)(?: ko| को)? <KHOL>")), (_remember, (
        r"(?:remember|keep in mind|do ?n[o']?t forget)(?: that| this)?[:,]? (?P<fact>.+)", r"(?:yaad rakhna|yaad rakho|yaad rakh lo|yaad kar lo|याद रखना|याद रखो|याद रख लो|याद कर लो)(?: ki| कि)?[:,]? (?P<fact>.+)",
        r"(?P<fact>(?:mera|meri|mere|मेरा|मेरी|मेरे) .+?)[,.]? (?:yaad rakhna|yaad rakho|yaad rakh lo|याद रखना|याद रखो|याद रख लो)")), (_play, (
        r"(?:do you )?(?:play|put on|start playing|listen to) (?:me )?(?:some |any |a few |the )?(?P<q>songs|music) (?:by|from|of) (?P<by>.+?)(?: (?:on|in|from|using) (?:my )?spotify)?",
        r"(?:do you )?(?:play|put on|start playing|listen to) (?:(?:the |my |an? )?(?P<kind>song|track|album|playlist) )?(?P<q>.+?)(?: (?P<after>songs?|album|playlist))?(?: by (?P<by>.+?))?"
        r" (?:on|in|from|using) (?:my )?spotify",
        r"(?:on|in) spotify,? play (?:(?:the |my )?(?P<kind>song|track|album|playlist) )?(?P<q>.+?)(?: by (?P<by>.+))?",
        r"play (?:the |my |an? )?(?P<kind>song|track|album|playlist) (?P<q>.+?)(?: by (?P<by>.+))?", r"play (?P<q>.+?) (?:song |track )?by (?P<by>.+)", r"play (?P<q>.+?) (?P<after>songs?|album|playlist)",
        r"spotify (?:par|pe) (?P<q>.+?)(?: (?:ka|ke|ki))?(?: (?P<after>gaana|gana|gaane|gane|songs?|album|playlist))? (?:chalao|chala do|bajao|baja do|lagao|laga do|sunao|suna do|play karo|play kar do)",
        r"(?P<q>.+?)(?: (?:ka|ke|ki))? (?P<after>gaana|gana|gaane|gane|songs?)(?: spotify (?:par|pe))? (?:chalao|chala do|bajao|baja do|lagao|laga do|sunao|suna do|play karo|play kar do)")), (_look_up, (
        r"look up (?P<q>.+)", r"(?:search|look|check) (?:on |in )?(?:the )?(?:internet|web|net|online)(?: for| about)? (?P<q>.+)",
        r"(?:search|look|check) (?:for )?(?P<q>.+?) (?:on the (?:internet|web|net)|online)",
        r"(?:internet|net|इंटरनेट|नेट) (?:par|pe|se|पर|पे|से) (?P<q>.+?) (?:search karo|search kar do|dhundo|dhoondo|khojo|dekho|pata karo|सर्च करो|सर्च कर दो|खोजो|ढूँढो|ढूंढो|देखो|पता करो)")), (_search, (
        r"search (?P<site>[\w .]{2,20}) for (?P<q>.+)", r"(?:search(?: for)?|google) (?P<q>.+?)(?: (?:on|in) (?P<site>[\w .]{2,20}))?",
        r"(?:play|watch) (?P<q>.+?) on (?P<site>youtube|spotify)",
        r"(?P<site>\S+) (?:par|pe|पर|पे) (?P<q>.+?) (?:search karo|search kar do|dhundo|dhoondo|khojo|chalao|lagao|dikhao|सर्च करो|सर्च कर दो|खोजो|ढूँढो|ढूंढो|चलाओ|लगाओ|दिखाओ)",
        r"(?P<q>.+?) (?:google karo|google kar do|गूगल करो|गूगल कर दो)")), (_note, (
        r"(?:take|make|write|add)(?: me)? a note(?: that| to| saying| of)?[:,]? (?P<text>.+)", r"note(?: down)?(?: that)?[:,]? (?P<text>.+)",
        r"(?:note kar ?lo|note karo|नोट करो|नोट कर लो|नोट कर दो)(?: कि| ki)?[:,]? (?P<text>.+)"))):
    _AS_WRITTEN += [(_compile(p), _make) for p in _patterns]

# --- putting it together ---

_BEFORE = re.compile(nfc(r"^(?:(?:hey|hi|ok|okay|alright|please|jarvis|now|just|so|yeah|yes|um|uh|and|then|also|zara|bhai|yaar|accha|ab|can you|could you|would you|will you|can we|"
                         r"i want you to|i need you to|go ahead and|lets|let s|let's|ज़रा|जरा|प्लीज़|प्लीज|अच्छा|अब|भाई|यार|चलो|जार्विस|ओके|हाँ)[\s,.]+)+"), re.I)
_AFTER = re.compile(nfc(r"(?:[\s,]+(?:please|for me|now|right now|jarvis|thanks|thank you|a bit|a little|a little bit|a bit more|more|some more|plz|yaar|bhai|na|zara|will you|"
                        r"can you|would you|प्लीज़|प्लीज|यार|भाई|ना|ज़रा|जार्विस|अभी))+$"), re.I)


# --- your mail: looked at right away, and then the AI tells you about it -----------------------------------------------

_M = "(?:(?:e ?|g ?)?mails?|inbox|messages? in my inbox|ई ?मेल्?स?|जी ?मेल|मेल्?स?|इनबॉक्स)"
_FRESH = "(?:(?:(?P<new>new|unread|naya|naye|nayi|nai|नया|नए|नये|नयी|नई)|recent|latest|newest|last few) )?"
_LATELY = "(?: (?P<today>today|aaj|आज)| (?:now|right now|so far|or not|for me|yet|lately|recently|just now))*"
_ASKED = [(_compile(p), args) for p, args in (
    (f"(?:(?:tell me|read|read me|whats|what is|what was|check) )(?:(?:my|the) )?(?:last|latest|newest|most recent) (?:e ?|g ?)?mail(?: (?:i got|i received|that came|for me))?", {"count": 1}),
    (f"(?:(?:tell me|check|see|find out|look) )?(?:(?:if|whether) )?(?:(?:do|did|have) )?i (?:(?:just|have|ve|got|get|gotten|received|receive|had) )+(?:(?:any|some|a|the) )?{_FRESH}{_M}{_LATELY}", {}),
    (f"(?:(?:tell me|check|see) )?(?:(?:if|whether) )?(?:(?:is|are) there |there (?:is|are) |got )?(?:any|some) {_FRESH}{_M}{_LATELY}", {}),
    (f"(?:check|read|summari[sz]e|read out|go through|look at|tell me(?: about)?)(?: me)?(?: (?:my|the|all|all my))? {_FRESH}{_M}{_LATELY}", {}),
    (f"(?:whats|what is|what are|anything)(?: (?:new|there))?(?: in)?(?: (?:my|the))? {_FRESH}{_M}{_LATELY}", {}),
    (f"(?:(?:kya|क्या|dekho|check karo|batao|देखो|बताओ) )?(?:(?:mera|mere|meri|mujhe|aaj|मेरा|मेरे|मेरी|मुझे|आज) )*(?:(?:koi|कोई) )?{_FRESH}{_M} (?:aaya|aayi|aaye|aya|aai|आया|आई|आयी|आए|आये)(?: (?:hai|hain|kya|hai kya|है|हैं|क्या|है क्या))*", {}),
    (f"(?:(?:mera|mere|meri|मेरा|मेरे|मेरी) )?{_FRESH}{_M} (?:check <DO>|padho|padh do|sunao|suna do|dekho|batao|चेक <DO>|पढ़ो|पढ़ दो|सुनाओ|सुना दो|देखो|बताओ)", {}))]


_OF_MINE = re.compile(r"\b(?:my|mine|i|im|me|mera|meri|mere|mujhe|maine|main)\b|मेरा|मेरी|मेरे|मुझे|मैंने|मैं")
_ASKS = re.compile(r"^(?:so |and |ok |hey |jarvis )*(?:what|whats|when|whens|where|wheres|which|who|whos|how|do|did|am|is|was|tell me|remind me what|say|kya|kab|kahan|kaun|kitn|batao|bata)\b|"
                   r"\b(?:kya|kab|kahan|kaun|kaunsa|kitni|kitna|kitne|batao)\b|क्या|कब|कहाँ|कहां|कौन|कितन|बताओ")
_WHOLE_BOOK = re.compile(r"(?:what (?:do|did) (?:you (?:know|remember) about me|i (?:ask|tell) you to remember|you remember)|(?:read|check|look in|show me whats in) (?:your|my|the) notebook|tell me about (?:me|myself)"
                         r"|whats in (?:your|my|the) notebook|(?:mere baare mein|मेरे बारे में) (?:kya|क्या) (?:pata|jaante ho|jaanti ho|yaad|पता|जानते हो|जानती हो|याद) ?(?:hai|है)?)(?: .*)?")


def first_look(text: str, ctx) -> list[Call]:
    """Plain questions about your mail or yourself: what has to be looked at before the AI answers. So a weaker AI can't miss that it's able to."""
    flat = normalise(text)
    if _WHOLE_BOOK.fullmatch(flat) or _OF_MINE.search(flat) and _ASKS.search(flat) and ctx.notebook.fits(flat):
        return [Call("recall", {})]
    for said in dict.fromkeys((flat, _trim(flat), _BEFORE.sub("", flat))):
        for pattern, args in _ASKED:
            if m := pattern.fullmatch(said):
                g = m.groupdict()
                fresh = {"search": "is:unread newer_than:2d", "count": 6} if g.get("new") else {"search": "newer_than:1d", "count": 6} if g.get("today") else {}
                return [Call("check_mail", fresh | args)]
    return []


def match(text: str, ctx) -> list[Call]:
    """The tool calls for a simple command, or [] if it needs the AI."""
    written = nfc(" ".join(text.split())).strip(" .,!?।")
    flat = normalise(re.sub(r"(?<=\d)[.](?=\d)", "ː", written)).replace("ː", ".")   # keep the point in "1.5 hours"
    for said in dict.fromkeys((flat, _trim(flat))):
        for pattern, make in _RULES:
            if (m := pattern.fullmatch(said)) and (call := make(m, ctx)):
                return [call]
    for said in dict.fromkeys((_BEFORE.sub("", written), _trim(written))):
        for pattern, make in _AS_WRITTEN:
            if (m := pattern.fullmatch(said)) and (call := make(m, ctx)):
                return [call]
    return []


def _trim(text: str) -> str:
    """Without "please", "can you" and the like."""
    return _AFTER.sub("", _BEFORE.sub("", text)).strip()
