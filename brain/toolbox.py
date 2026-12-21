"""Choosing which tools the AI gets to see.

All of them together cost about 3,000 tokens, and the free limit is 8,000 a minute. So each request
carries only the groups it seems to need, plus a tiny tool to ask for the others.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Iterable

from tools import apps, browser, camera, files, hands, mail, music, notebook, people, phone, recordings, reminders, resume, system, timers, web, writer   # noqa: F401  (importing them registers the tools)
from tools.base import TOOLS, Call

GROUPS = {
    "apps": "open or close apps, folders, files and websites; arrange windows",
    "browser": "work the web browser: private windows, tabs, developer tools, history, zoom; read the open page, press links and buttons on it",
    "files": "find, read, write and change files; notes",
    "web": "look things up on the internet (news, prices, scores, any fact), web search, weather",
    "mail": "search and read the user's Gmail, write and send mails",
    "people": "the user's list of people and their mail IDs: add, look up, delete",
    "notebook": "remember something for the user, or look up or forget what they told you about themselves",
    "music": "play a song, artist, album or playlist in Spotify",
    "system": "volume, brightness, media, Wi-Fi, battery and speed, screenshot, lock, sleep, shut down",
    "hands": "type, press keys, click, scroll, clipboard, dictation",
    "timers": "timers and short reminders",
    "reminders": "reminders for a certain day and time, also days ahead; list or cancel them",
    "phone": "the user's phones: send a text, link or file to the phone, ring it to find it; look back at earlier conversations",
    "writer": "write a whole document, report, essay, letter or notes in the background",
    "resume": "make a resume for a job, in the design of one the user has",
    "camera": "look through the webcam, photos, the user's face, hand control, locking when the user leaves",
    "recordings": "listen to an audio or video file and say what's in it",
}

# Words that suggest a group, in English, Hinglish and Hindi.
_HINTS = {name: re.compile(unicodedata.normalize("NFC", pattern), re.I | re.X) for name, pattern in {
    "apps": r"""\b(open|launch|start|run|close|quit|exit|switch|go\ to|visit|show|bring|play|watch|window|tab|apps?|program|website|site|browser
        |minimi|maximi|snap|full\ ?screen|(on|to)\ the\ (left|right)|side\ by\ side|desktop|pet|orb|your\ colou?r|suggest(ing|ions?)|by\ yourself|folder|khol|band\ kar|chalu|chala|dikha)|\brang\b|रंग|खोल|बंद|चालू|चला|दिखा|विंडो|ऐप|टैब|फ़?फ?ोल्डर""",
    "browser": r"""\b(browser|tabs?|incognito|private|inprivate|inspect\w*|dev(eloper)?\ ?(tools?|mode)|console|source\ code|history|bookmarks?|extensions?|chrome|brave|comet|edge|firefox|opera
        |zoom|(web)?\ ?page|web\ ?site|click|press|button|link|reload|refresh|go\ (back|forward))\b|ब्राउज़र|ब्राउजर|टैब|इन्?कॉग|प्राइवेट|इंस्पेक्ट|हिस्ट्री|बुकमार्क|क्रोम|ब्रेव|कॉमेट|पेज|वेबसाइट|क्लिक|दबा|लिंक|बटन""",
    "files": r"""\b(files?|folders?|documents?|docs?|pdfs?|word|excel|spreadsheets?|sheets?|presentations?|slides?|ppt|notes?|lists?|resume|cv|reports?|essays?
        |letters?|applications?|assignments?|photos?|pictures?|images?|videos?|downloads?|downloaded|read|summar\w*|find|search|where|locate|edit|change|fix|typos?|correct|add
        |write|save|create|make|draft|undo|lease|contracts?|agreements?|invoices?|bills?|rename|replace|translate|likh\w*|padh\w*|dhoo?ndh?\w*|bana\w*|bada?l\w*|jod\w*|attach\w*)\b
        |फ़ाइल|फाइल|फ़ोल्डर|फोल्डर|नोट|लिख|पढ़|पढ|ढूँढ|ढूंढ|खोज|बना|बदल|जोड़|सेव|लिस्ट""",
    "web": r"""\b(search|google|look\ up|look\ it\ up|online|internet|web|website|weather|temperature|rain\w*|umbrella|forecast|sunny|hot|cold|degrees|buy|order|prices?
        |costs?|news|headlines|latest|current(ly)?|recent(ly)?|scores?|match(es)?|won|winn?(er|ing|s)?|result|released?|launch\w*|rates?|stocks?|shares?|gold|petrol|dollars?|rupees?
        |who|whose|when|where|which|how\ (much|many|old|far|long|tall|big)|is\ there|are\ there|find\ out|check|true|open\ (now|today|until)|near|youtube|amazon|flipkart|wikipedia|maps?|videos?|play|watch|i\ live\ in|i'?m\ in|mausam|baa?rish|garmi|thand|khoj\w*)\b
        |\b(khabar\w*|samachar|kaun|kab|kahan|kitn\w*|daam|keemat|kimat|bhav|jeet\w*|pata\ kar\w*)\b|समाचार|कौन|कब|कहाँ|कितन|दाम|क़ीमत|कीमत|भाव|जीत|हार|मैच|स्कोर|पता\ कर|इंटरनेट|ताज़ा|ताजा
        |मौसम|बारिश|तापमान|गर्मी|ठंड|सर्च|खोज|गूगल|यूट्यूब|अमेज़न|ख़बर|खबर|रहता|रहती""",
    "system": r"""\b(volume|sound|loud\w*|quiet\w*|soft\w*|mute|unmute|bright\w*|dim\w*|dark\w*|play\w*|paus\w*|resume|music|songs?|track|next|previous|skip|wi-?\s?fi|internet
        |network|online|battery|charg\w*|cpu|processor|memory|ram|disk|storage|space|slow|fast|performance|screen\s?shots?|capture|lock|sleep|shut\w*|restart|reboot|power
        |turn|hear|awaa?z|aawaz|roshni|gaa?n[ae]|band|chalu)\b
        |वॉल्यूम|वॉल्युम|आवाज़|आवाज|म्यूट|ब्राइटनेस|रोशनी|गाना|गाने|म्यूज़िक|म्यूजिक|वाई|बैटरी|चार्ज|स्क्रीनशॉट|लॉक|स्लीप|बंद|चालू|रीस्टार्ट|सुनाई|धीमा|तेज़""",
    "hands": r"""\b(type|typing|write|press|hit|keys?|shortcut|click|scroll|mouse|cursor|pointer|clipboard|copy|copied|paste|cut|select\w*|highlight\w*|dictat\w*|enter|save|reply
        |fill|likh\w*|daba\w*)\b|टाइप|लिख|दबा|क्लिक|स्क्रॉल|माउस|कॉपी|पेस्ट|सेलेक्ट|डिक्टेशन""",
    "mail": r"""\b(e-?\s?mails?|g?mails?|inbox|unread|otp|send|bhej\w*|attach\w*)\b|मेल|भेज|इनबॉक्स|ओटीपी|अटैच""",
    "people": r"""\b((mail|e-?mail|gmail)\ ?(ids?|address(es)?)|contacts?|address\ book|[\w.+-]+@[\w-]+\.\w+|at\ the\ rate|gmail\ dot)\b|@|मेल\ ?(आई\ ?डी|पता|एड्रेस)|कॉन्टैक्ट|संपर्क""",
    "music": r"""\b(play|plays|playing|songs?|music|spotify|albums?|playlists?|singers?|listen\ to|gaa?n[ae]|baja\w*|suna\ ?do|sunao)\b|गाना|गाने|बजा|चलाओ|स्पॉ?टि|संगीत|म्यूज़िक|म्यूजिक""",
    "notebook": r"""\b(remember\w*|forget|forgot|notebook|about\ me|how\ old|(did|am|was)\ i|(my|i)\ (name|am|was|did|live|work|stud\w*|birthday|college)|my\ (age|birthday|name|college|degree)|yaad|bhool\w*|mera|meri|mere)\b|याद|भूल|नोटबुक|मेरा|मेरी|मेरे""",
    "timers": r"""\b(timers?|alarms?|remind\w*|minutes?|hours?|seconds?|wake\ me|countdown|(long|much\ time|time)\ (is\ )?left|yaad)\b|टाइमर|अलार्म|मिनट|घंट|सेकंड|याद""",
    "reminders": r"""\b(remind\w*|reminders?|don'?t\ let\ me\ forget|tomorrow|tonight|morning|evening|monday|tuesday|wednesday|thursday|friday|saturday|sunday|next\ week|at\ \d|kal|parso|subah|shaam|yaad)\b
        |याद|रिमाइंड|कल|परसों|सुबह|शाम|सोमवार|मंगलवार|बुधवार|गुरुवार|शुक्रवार|शनिवार|रविवार""",
    "phone": r"""\b(phones?|mobiles?|iphone|android|ring\ (it|my)|find\ my|earlier|yesterday|last\ (time|week)|we\ (talked|spoke|discussed)|(did|what)\ i\ (say|ask)|conversations?)\b
        |फ़ोन|फोन|मोबाइल|पिछली\ बार|कल\ क्या|बात\ की""",
    "writer": r"""\b(write|draft|compose|likh\w*)\b|\b(essays?|articles?|stor(y|ies)|speech|blog|proposal)\b
        |\b(make|create|prepare|generate|bana\w*)\b.{0,25}\b(documents?|docs?|reports?|letters?|notes|plan|summary)\b|लिख|निबंध|लेख|रिपोर्ट बना|डॉक्यूमेंट बना""",
    "resume": r"""\b(resume(?!\ (the\ |my\ )?(music|songs?|video|movie|playing|playback|timer|it\b))s?|r[ée]sumés?|cvs?|bio-?data|jd|job\ (descriptions?|posts?|postings?|ads?))\b
        |रिज़्यूम|रेज़्यूम|रिज्यूम|रेज्यूम|बायोडाटा|बायोडेटा|सीवी|जॉब\ डिस्क्रिप्शन""",
    "camera": r"""\b(camera|webcam|selfie|gestures?|hand\ (control|gestures?|mouse)|my\ (face|hands?)|recogni[sz]e|who\ am\ i|see\ me|look\ (at|away)|holding|wearing
        |(do|can)\ you\ see|do\ i\ look|greet\ me|when\ i\ (leave|walk|go|sit|come|look)|(take|click)\ (a|my)\ (photo|picture|pic)|chehra|haath|pehna?\w*|pakda?\w*)\b
        |कैमरा|कैमरे|सेल्फ़ी|सेल्फी|फ़ोटो|फोटो|जेस्चर|हैंड|हाथ|चेहरा|चेहरे|पहचान|दिख|पकड़|पहन|लग\ रह""",
    "recordings": r"""\b(recordings?|recorded|audio|voice\ ?(notes?|memos?|messages?|mails?)|podcasts?|lectures?|meetings?|interviews?|seminars?|sermon|calls?|listen\w*|transcri\w*|subtitles?
        |mp3|m4a|wav|opus|mp4|suno|sun\ lo|suna?\ do)\b|\b(said|say|says|talk\w*|summar\w*|about|explain\w*)\b.{0,30}\b(video|clip|film)|\b(video|clip|film)\b.{0,30}\b(said|say|says|about|summar\w*|explain\w*)
        |रिकॉर्ड|ऑडियो|वॉइस|वॉयस|लेक्चर|मीटिंग|पॉडकास्ट|इंटरव्यू|सुनो|सुनकर|सुन\ लो|वीडियो\ में""",
}.items()}

MORE = {"type": "function", "function": {
    "name": "more_tools", "description": "Get tools that aren't in your list yet. Then use them.",
    "parameters": {"type": "object", "required": ["group"], "properties": {"group": {
        "type": "string", "enum": list(GROUPS), "description": "; ".join(f"{k}: {v}" for k, v in GROUPS.items())}}}}}

_FOR_JARVIS_ONLY = frozenset(("clock", "take_down", "take_back"))   # the AI is told the time anyway; the others are for dictation


def group_of(tool_name: str) -> str | None:
    t = TOOLS.get(tool_name)
    group = t.run.__module__.rpartition(".")[2] if t else None
    return group if group in GROUPS else None


def groups_of(tool_names: Iterable[str]) -> set[str]:
    return {g for name in tool_names if (g := group_of(name))}


def groups_for(text: str) -> set[str]:
    """The groups this request seems to need."""
    text = unicodedata.normalize("NFC", text)
    return {name for name, hint in _HINTS.items() if hint.search(text)}


def schemas(groups: set[str]) -> list[dict]:
    """The tools of these groups, always in the same order, so the AI service can reuse its cache."""
    found = [t.schema for t in TOOLS.values() if t.name not in _FOR_JARVIS_ONLY and group_of(t.name) in groups]
    return found + ([MORE] if len(groups) < len(GROUPS) else [])


_JOINTS = re.compile(r"\b(?:and|then|also|after|aur|phir|fir|plus)\b|और|फिर|उसके बाद|&|[,;.?!।]\s", re.I)
_POLITE = re.compile(r"\b(?:please|ok|okay|hey|hi|jarvis|yeah|yes|thanks|thank you|now|so|well|yaar|zara)\b|प्लीज़|अच्छा|ज़रा|यार|जार्विस", re.I)


def done(calls: Iterable[Call]) -> int:
    """How many things these calls have done. Opening a browser with a search or a site in it is two."""
    return sum(2 if c.name == "use_browser" and (c.args or {}).get("text") else 1 for c in calls)


def parts(text: str, calls: Iterable[Call] = ()) -> int:
    """At most how many things were asked for: "open Notepad and write a poem" is 2.

    The words that went into the calls don't count, so "note down milk, eggs and bread" is 1.
    """
    text = unicodedata.normalize("NFC", text)
    for value in sorted((v for c in calls for v in (c.args or {}).values() if isinstance(v, str) and len(v) > 2), key=len, reverse=True):
        text = re.sub(re.escape(value.strip(" .")), "x", text, flags=re.I)
    return max(1, sum(any(c.isalnum() for c in piece) for piece in _JOINTS.split(_POLITE.sub("", text) + " ")))
