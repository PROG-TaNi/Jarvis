"""The camera: looking at something for you, taking a photo, recognising you, and the hands-free features.

A picture leaves the laptop in one case only: you asked Jarvis to look at something. That sends one picture, which is
kept in memory. Finding faces, recognising you and hand control all happen on the laptop itself (see vision/).
"""
from __future__ import annotations

import asyncio
import re
import time
from datetime import datetime
from typing import Literal

from brain.persona import look_prompt, seen_in_hindi_prompt
from core.lines import line
from stt.phrases import is_hinglish
from tools import win
from tools.base import Both, Check, Level, Problem, Result, nfc, tool
from tts.text import language_of

# Your own words that mean "use the camera now". Without any of them, Jarvis asks before it takes a picture.
_LOOK_WORDS = "|".join((
    r"\b(camera|webcam|(take|have) a look|look at (this|that|me|my|it|what)|hold(ing)?|held|in my hands?|wear(ing)?|see (this|me|it|that|my)"
    r"|(do|can|what do|what can) you see|(how )?do i look|looks? (good|ok|okay|nice|fine) on me|suits? me|behind me|in front of (you|me)|show(ing)? you"
    r"|my (face|shirt|outfit|hair|dress|desk|room))\b",
    r"\b(haath|pakd\w*|pehn\w*|dekho|dekh ?kar|dikh rah[ai]|lag rah[ai] h\w+)\b",
    "कैमरा|कैमरे|हाथ में|पकड़|पहन|देखो|देखकर|देख कर|दिख रह|लग रहा हू|लग रही हू|कैसा लग|कैसी लग"))
_PHOTO_WORDS = r"photo|picture|selfie|\bpic\b|\bsnap|tasveer|tasvir|फ़ोटो|फोटो|तस्वीर|सेल्फ़ी|सेल्फी"
_ASKED_TO_LOOK, _ASKED_FOR_PHOTO = (re.compile(nfc(p), re.I) for p in (_LOOK_WORDS, _PHOTO_WORDS))
_STILL_LOOKING_S = 90   # "and what does the back say?" right after a look

_LOOK_QUESTION: Both = ("Shall I take a look through the camera?", "कैमरे से देखूँ?")
_PHOTO_QUESTION: Both = ("Shall I take a photo?", "फ़ोटो लूँ?")


def _eyes(ctx):
    if ctx.eyes is None:
        raise Problem("The camera isn't available right now", "अभी कैमरा नहीं है")
    return ctx.eyes


async def _from(future):
    """Wait for the camera thread. If it has no picture for us, that becomes a sentence Jarvis can say."""
    from vision.camera import NoPicture

    try:
        return await asyncio.wrap_future(future)
    except NoPicture as e:
        raise Problem(*e.words) from None


def _jpeg(picture, quality: int) -> bytes:
    from vision.camera import cv

    return cv().imencode(".jpg", picture, [cv().IMWRITE_JPEG_QUALITY, quality])[1].tobytes()


# --- looking ------------------------------------------------------------------------------------------------------

def _look_check(ctx, question: str) -> Check | None:
    asked = _ASKED_TO_LOOK.search(ctx.said) or time.monotonic() - ctx.looked_at < _STILL_LOOKING_S
    return None if asked else Check(Level.ASK, _LOOK_QUESTION)


@tool("Look through the laptop's webcam and answer a question about what is in front of it: what the user is holding, showing or wearing, or the text "
      "on something they hold up. Takes one picture. It can't see the screen.", check=_look_check, final=True, timeout_s=40, wanted=_LOOK_WORDS, ask=_LOOK_QUESTION,
      question="what to find out, in the user's own words")
async def look(ctx, question: str) -> Result:
    from brain.router import BrainDown

    eyes = _eyes(ctx)
    if not getattr(ctx.brain, "can_see", False):
        raise Problem(line("no_eyes", "en"), line("no_eyes", "hi"))
    ctx.meanwhile(("Let me see.", "देखते हैं।"))
    picture = await _from(eyes.photo())
    ctx.looked_at = time.monotonic()
    try:
        seen = await ctx.brain.look(await asyncio.to_thread(_jpeg, picture, 85), question, look_prompt(ctx.cfg))
    except BrainDown as e:
        raise Problem(line(e.why, "en", e.wait_s), line(e.why, "hi", e.wait_s)) from None
    answer = await _in_hindi(ctx, question, seen) if language_of(ctx.said) == "hi" or is_hinglish(ctx.said) else seen
    return Result((answer, answer), data=f"Seen through the camera: {seen}", outside=True, keep=True)


async def _in_hindi(ctx, question: str, seen: str) -> str:
    from brain.router import BrainDown

    messages = [{"role": "system", "content": seen_in_hindi_prompt(ctx.cfg)}, {"role": "user", "content": f"Their question: {ctx.said or question}\nWhat you saw: {seen}"}]
    try:
        return "".join([part async for part in ctx.brain.reply(messages, "hi", max_tokens=500) if isinstance(part, str)]).strip() or seen
    except BrainDown:
        return seen   # in English, which is better than nothing


@tool("Take a photo with the webcam and save it in the user's Pictures folder.", check=lambda ctx: None if _ASKED_FOR_PHOTO.search(ctx.said) else Check(Level.ASK, _PHOTO_QUESTION),
      final=True, timeout_s=20, wanted=_PHOTO_WORDS, ask=_PHOTO_QUESTION)
async def take_photo(ctx) -> Result:
    eyes = _eyes(ctx)
    ctx.meanwhile(("Smile! Three, two, one.", "मुस्कुराना! तीन, दो, एक।"))
    await asyncio.sleep(1.0)   # switching the camera on takes the rest of the countdown
    picture = await _from(eyes.photo())
    file = (win.folder("pictures") or win.folder("home")) / "Jarvis" / f"Photo {datetime.now():%Y-%m-%d %H%M%S}.jpg"

    def save() -> None:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(_jpeg(picture, 95))
    await asyncio.to_thread(save)
    ctx.remember(file)
    return Result(("Got it. It's in your Pictures, in the Jarvis folder.", "फ़ोटो ले ली। पिक्चर्स के जार्विस फ़ोल्डर में है।"), data=f"Saved as {file}")


# --- your face --------------------------------------------------------------------------------------------------------

@tool("See whether anybody is in front of the laptop, and whether it is the user. Nothing leaves the laptop. For anything else that can be seen, use look.",
      acts=False, final=True, timeout_s=15)
async def who_is_there(ctx) -> Result:
    who = await _from(_eyes(ctx).who())
    name = (ctx.cfg.get("assistant.user_name", "") or "").strip()
    comma = f", {name}" if name else ""
    if not who.people:
        return Result(("I can't see anybody.", "कोई नहीं दिख रहा।"))
    if who.you:
        alone = who.people == 1
        return Result((f"I see you{comma}.{'' if alone else ' And you are not alone.'}", f"हाँ{comma}, पहचान लिया।{'' if alone else ' और कोई और भी साथ में है।'}"))
    if not who.known:
        return Result(("I can see you, but I don't know your face yet. Say \"learn my face\" and I will.", "दिख रहा है, पर चेहरा अभी याद नहीं है। बोलना, मेरा चेहरा याद कर लो।"))
    return Result(("I see somebody, but it isn't a face I know.", "कोई दिख रहा है, पर यह चेहरा पहचान में नहीं आया।"))


def _face_check(ctx, forget: bool = False, again: bool = False) -> Check | None:
    if forget or again or ctx.eyes is None or not ctx.eyes.known.known:
        return None
    return Check(Level.ASK, ("I know your face already. Shall I learn it again?", "चेहरा पहले से याद है। फिर से याद करूँ?"))


@tool("Learn the user's face, so Jarvis can recognise and greet them, or forget it.", check=_face_check, final=True, timeout_s=10, wanted=r"\bface\b|chehra|चेहरा|चेहरे",
      ask=lambda a: ("Forget your face?", "चेहरा भूल जाऊँ?") if a.get("forget") else ("Learn your face?", "चेहरा याद करूँ?"),
      again="true = the user wants it learned again")
async def learn_face(ctx, forget: bool = False, again: bool = False) -> Result:
    eyes = _eyes(ctx)
    if forget:
        return Result(("Done, I've forgotten what you look like.", "हो गया, चेहरा अब याद नहीं है।") if eyes.forget() else
                      ("I didn't know your face anyway.", "चेहरा तो पहले भी याद नहीं था।"))
    if any(j.kind == "face" for j in ctx.jobs.running()):
        return Result(("I'm already looking at you.", "अभी देख ही रहे हैं।"))

    async def learn(job) -> None:
        loop = asyncio.get_running_loop()

        def progress(done: float, hint: str) -> None:   # called from the camera thread
            loop.call_soon_threadsafe(lambda: ctx.jobs.update(job, progress=done, detail=hint or "Looking at you…") if job.running else None)
        try:
            if not await _from(eyes.learn(progress)):
                raise Problem("I couldn't see your face well enough. Try again with more light on it", "चेहरा ठीक से नहीं दिखा। थोड़ी ज़्यादा रोशनी में फिर कोशिश करना")
        except Problem as e:
            ctx.announce((f"That didn't work. {e.words[0]}", f"यह नहीं हो पाया। {e.words[1]}"))
            raise
        ctx.jobs.update(job, detail="Jarvis knows your face now. No picture was kept.", progress=1.0)
        ctx.announce(("Got it. I'll recognise you from now on.", "हो गया। अब चेहरा याद रहेगा।"))

    ctx.jobs.start("face", "Learn your face", learn)
    return Result(("Look at the camera, then turn your head slowly to the left and to the right.", "कैमरे की तरफ़ देखना, फिर सिर धीरे-धीरे बाएँ और दाएँ घुमाना।"),
                  data="Learning the user's face now. They'll be told when it's done.")


# --- features you switch on and off ---------------------------------------------------------------------------------------

_SETTING = {"greet": "camera.greet", "lock": "camera.lock_when_away", "pause": "camera.pause_media_when_away", "hands": ""}
FEATURE_OF = {setting: feature for feature, setting in _SETTING.items() if setting}
_CALLED: dict[str, Both] = {"greet": ("Greeting you", "स्वागत"), "lock": ("Locking when you leave", "जाने पर लॉक"), "pause": ("Pausing when you look away", "नज़र हटने पर रोकना"),
                            "hands": ("Hand control", "हैंड कंट्रोल"), "all": ("All camera features", "कैमरे का सब कुछ")}
_NOW_ON: dict[str, Both] = {
    "greet": ("Okay, I'll say hello when you sit down.", "ठीक है, आने पर नमस्ते होगी।"),
    "lock": ("Done. When I haven't seen you for {seconds} seconds, I'll lock the laptop.", "हो गया। {seconds} सेकंड तक कोई न दिखे, तो लैपटॉप लॉक हो जाएगा।"),
    "pause": ("Okay. When you look away, I'll pause what's playing, and play it again when you look back.", "ठीक है। नज़र हटेगी तो वीडियो रुकेगा, और वापस देखने पर चलेगा।"),
    "hands": ("Hand control is on. Point to move, pinch to click, and show an open palm to stop.", "हैंड कंट्रोल चालू है। उँगली से पॉइंटर चलेगा, चुटकी से क्लिक होगा, और खुली हथेली से बंद।"),
}


def _ask_feature(args: dict) -> Both:
    english, hindi = _CALLED[args["feature"]]
    return (f"Turn on: {english.lower()}?", f"{hindi} चालू करूँ?") if args["on"] else (f"Turn off: {english.lower()}?", f"{hindi} बंद करूँ?")


@tool("Switch a camera feature on or off. greet = say hello when the user sits down; lock = lock the laptop when they leave; pause = pause music and videos when they look "
      "away; hands = move the mouse and click with hand gestures; all = switch everything off.", final=True, timeout_s=30, ask=_ask_feature,
      wanted=r"camera|gesture|hand|greet|face|lock|pause|look away|leave|walk away|haath|कैमरा|कैमरे|हाथ|हैंड|जेस्चर|लॉक|चेहरा|जाऊँ|जाने")
async def camera_feature(ctx, feature: Literal["greet", "lock", "pause", "hands", "all"], on: bool) -> Result:
    eyes = _eyes(ctx)
    if feature == "all":
        if on:
            raise Problem("Which one: hand control, locking when you leave, pausing when you look away, or greeting you?",
                          "कौन सा: हैंड कंट्रोल, जाने पर लॉक, नज़र हटने पर रोकना, या स्वागत?")
        for name in _SETTING:
            _switch(ctx, name, False)
        eyes.preview(False)
        return Result(("The camera stays off now, unless you ask me to look at something.", "अब कैमरा बंद रहेगा, जब तक कुछ देखने को न कहा जाए।"))
    english, hindi = _CALLED[feature]
    was = eyes.is_on(feature)
    _switch(ctx, feature, on)
    if not on:
        return Result((f"{english} is {'off' if was else 'already off'}.", f"{hindi} {'बंद' if was else 'पहले से बंद'} है।"))
    words: Both = tuple(w.format(seconds=f"{eyes.status['lock_after_s']:.0f}") for w in _NOW_ON[feature])  # type: ignore[assignment]
    if feature == "hands":
        await _until_hands_are_ready(eyes)
        return Result(words)
    if feature == "greet" and not eyes.known.known:
        return Result(("Okay, but first I have to know your face. Say \"learn my face\".", "ठीक है, पर पहले चेहरा याद करना होगा। बोलना, मेरा चेहरा याद कर लो।"))
    result = await _tried_out(eyes, words)
    return result if eyes.is_on(feature) else Result((f"{english} is off.", f"{hindi} बंद है।"))   # switched off again in the meantime


def _switch(ctx, feature: str, on: bool) -> None:
    """Switch it, and remember that for next time. Hand control isn't remembered: it always starts switched off."""
    if ctx.settings is not None and _SETTING[feature] and ctx.eyes.is_on(feature) != on:
        ctx.settings.change(_SETTING[feature], on)
    ctx.eyes.set(feature, on)


async def _until_hands_are_ready(eyes) -> None:
    """Loading the hand tracker takes a few seconds. Jarvis says it's on once it really is."""
    from vision.camera import WHY

    until = time.monotonic() + 25
    while time.monotonic() < until:
        status = eyes.status
        if status["hands_ready"]:
            return
        if not status["hands"]:
            raise Problem(*WHY[status["problem"] or "stopped"])
        await asyncio.sleep(0.1)
    eyes.set("hands", False)
    raise Problem("Hand control didn't start", "हैंड कंट्रोल शुरू नहीं हुआ")


async def _tried_out(eyes, words: Both) -> Result:
    """These only work if the camera can see something. Better to find that out now than when it matters."""
    from vision.camera import NoPicture

    try:
        await asyncio.wrap_future(eyes.who())
    except NoPicture as e:
        english, hindi = Problem(*e.words).words
        return Result((f"It's switched on, but it won't work yet. {english}", f"चालू तो है, पर अभी काम नहीं करेगा। {hindi}"))
    return Result(words)
