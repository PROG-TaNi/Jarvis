"""Volume, brightness, media, Wi-Fi, how the laptop is doing, screenshots and power."""
from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Literal

from tools import hardware, win
from tools.base import Both, Check, Level, Problem, Result, tool
from tools.music import play_music

SHUTDOWN_DELAY_S = 15
_SLEEP_DELAY_S = 4   # let Jarvis finish its sentence


def _between(level: float) -> int:
    return max(0, min(100, round(level)))


def _ask_level(english: str, hindi: str):
    """The question for volume and brightness: "Set the volume to 30 percent?" """
    def ask(args: dict) -> Both:
        if args.get("mute") is not None:
            return ("Mute the sound?", "आवाज़ म्यूट करूँ?") if args["mute"] else ("Unmute the sound?", "आवाज़ चालू करूँ?")
        if args.get("level") is not None:
            return f"Set the {english} to {_between(args['level'])} percent?", f"{hindi} {_between(args['level'])} प्रतिशत करूँ?"
        up = (args.get("change") or 0) >= 0
        return f"Turn the {english} {'up' if up else 'down'}?", f"{hindi} {'बढ़ाऊँ' if up else 'कम करूँ'}?"
    return ask


@tool("Read or change the sound volume.", final=True, when_locked=True, ask=_ask_level("volume", "वॉल्यूम"), level="0 to 100", change="louder or quieter by this much, e.g. 10 or -10",
      wanted=r"volume|sound|loud|quiet|soft|mute|turn (it|this|that) (up|down)|awaa?z|aawaz|dheere|tez|आवाज़|आवाज|वॉल्यूम|वॉल्युम|म्यूट|धीमा|धीरे|तेज़")
def volume(ctx, level: int | None = None, change: int | None = None, mute: bool | None = None) -> Result:
    now, muted = hardware.volume()
    if level is None and change is None and mute is None:
        return Result((f"The volume is at {now} percent{', but muted' if muted else ''}.",
                       f"वॉल्यूम {now} प्रतिशत है{', पर म्यूट है' if muted else ''}।"))
    if mute:
        hardware.set_mute(True)
        return Result(("Muted.", "म्यूट कर दिया।"))
    target = _between(level if level is not None else now + (change or 0))
    if target != now:
        hardware.set_volume(target)
    if muted and (mute is False or (level or 0) > 0 or (change or 0) > 0):   # you want to hear something
        hardware.set_mute(False)
    return Result((f"Volume {target} percent.", f"वॉल्यूम {target} प्रतिशत।"))


@tool("Read or change the screen brightness.", final=True, when_locked=True, ask=_ask_level("brightness", "ब्राइटनेस"), level="0 to 100", change="by this much, e.g. 20 or -20",
      wanted=r"bright|dim|dark|roshni|chamak|ब्राइटनेस|रोशनी|चमक")
def brightness(ctx, level: int | None = None, change: int | None = None) -> Result:
    now = hardware.brightness()
    if now is None:
        raise Problem("this screen doesn't let me change its brightness", "इस स्क्रीन की ब्राइटनेस बदल नहीं सकते")
    if level is None and change is None:
        return Result((f"Brightness is at {now} percent.", f"ब्राइटनेस {now} प्रतिशत है।"))
    target = _between(level if level is not None else now + (change or 0))
    if target != now:
        hardware.set_brightness(target)
    return Result((f"Brightness {target} percent.", f"ब्राइटनेस {target} प्रतिशत।"))


_MEDIA_QUESTIONS = {"play": ("Start the music?", "गाना चलाऊँ?"), "pause": ("Pause the music?", "गाना रोकूँ?"), "next": ("Skip to the next song?", "अगला गाना चलाऊँ?"),
                    "previous": ("Go back one song?", "पिछला गाना चलाऊँ?"), "what_is_playing": ("Look at what's playing?", "देखूँ क्या चल रहा है?")}


@tool("Control the music or video that is playing, or find out what it is.", final=True, when_locked=True, ask=lambda args: _MEDIA_QUESTIONS[args["action"]],
      wanted=r"play|paus|stop|resume|next|skip|previous|last|song|music|video|track|gaa?na|gaa?ne|roko|chala|baja|agla|pichla|गाना|गाने|म्यूज़िक|वीडियो|रोक|चला|बजा|अगला|पिछला")
async def media(ctx, action: Literal["play", "pause", "next", "previous", "what_is_playing"]) -> Result:
    if action == "what_is_playing":
        song = await hardware.now_playing()
        if song is None or not song.title:
            return Result(("Nothing is playing.", "अभी कुछ नहीं चल रहा।"))
        by = (f" by {song.artist}", f"{song.artist} का ") if song.artist else ("", "")
        return Result((f"{song.title}{by[0]}.", f"{by[1]}{song.title}।"), outside=True)
    if not await hardware.media(action):
        if action == "play" and await asyncio.to_thread(ctx.apps.find, "Spotify"):   # nothing was paused, so start something
            return await play_music(ctx)
        raise Problem("Nothing is playing that I can control", "ऐसा कुछ नहीं चल रहा जिसे कंट्रोल कर सकें")
    return Result({"play": ("Playing.", "चला दिया।"), "pause": ("Paused.", "रोक दिया।"), "next": ("Next one.", "अगला।"),
                   "previous": ("Going back one.", "पिछला।")}[action])


@tool("Turn Wi-Fi on or off.", final=True, ask=lambda args: ("Turn the Wi-Fi on?", "वाई-फ़ाई चालू करूँ?") if args["on"] else ("Turn the Wi-Fi off?", "वाई-फ़ाई बंद करूँ?"), wanted=r"wi-?fi|internet|वाई-?\s?फ़?ाई|इंटरनेट")
async def wifi(ctx, on: bool) -> Result:
    now = await hardware.wifi()
    if now is None:
        raise Problem("I can't find a Wi-Fi adapter", "वाई-फ़ाई एडॉप्टर नहीं मिला")
    state: Both = ("on", "चालू") if on else ("off", "बंद")
    if now == on:
        return Result((f"Wi-Fi is already {state[0]}.", f"वाई-फ़ाई पहले से {state[1]} है।"))
    if not await hardware.set_wifi(on):
        raise Problem("Windows doesn't let me switch the Wi-Fi", "विंडोज़ वाई-फ़ाई बदलने नहीं दे रहा")
    if on:
        return Result(("Wi-Fi is on.", "वाई-फ़ाई चालू।"))
    return Result(("Wi-Fi is off. Say \"turn on the Wi-Fi\" to get me back online.",
                   "वाई-फ़ाई बंद। वापस लाने के लिए बोलना, वाई-फ़ाई चालू करो।"))


@tool("Battery, processor, memory, disk space and network.", acts=False, final=True, when_locked=True)
async def computer_status(ctx, about: Literal["battery", "performance", "network", "everything"] = "everything") -> Result:
    facts: list[Both] = []
    if about in ("battery", "everything"):
        facts.append(_battery())
    if about in ("performance", "everything"):
        load = await asyncio.to_thread(hardware.load)
        facts.append((f"The processor is at {load['cpu']:.0f} percent, {load['ram_used']:.0f} of {load['ram']:.0f} gigabytes of memory are "
                      f"in use, and {load['disk_free']:.0f} gigabytes of disk space are free.",
                      f"प्रोसेसर {load['cpu']:.0f} प्रतिशत पर है, {load['ram']:.0f} में से {load['ram_used']:.0f} जीबी मेमोरी इस्तेमाल में है, "
                      f"और {load['disk_free']:.0f} जीबी डिस्क खाली है।"))
    if about in ("network", "everything"):
        on, networks = await hardware.wifi(), await asyncio.to_thread(hardware.networks)
        online = [name for name, internet in networks if internet]
        facts.append((f"You're online through {online[0]}.", f"इंटरनेट चल रहा है, {online[0]} से।") if online else
                     ("Wi-Fi is on, but there's no internet.", "वाई-फ़ाई चालू है, पर इंटरनेट नहीं।") if on else
                     ("Wi-Fi is off.", "वाई-फ़ाई बंद है।"))
    return Result((" ".join(f[0] for f in facts), " ".join(f[1] for f in facts)), outside=about != "battery")


def _battery() -> Both:
    b = hardware.battery()
    if b is None:
        return "This computer has no battery.", "इस कंप्यूटर में बैटरी नहीं है।"
    if b.plugged:
        return (f"Battery's at {b.percent} percent, {'full' if b.percent >= 99 else 'and plugged in'}.",
                f"बैटरी {b.percent} प्रतिशत है, {'फ़ुल' if b.percent >= 99 else 'और चार्जर लगा है'}।")
    if b.minutes_left is None:
        return f"Battery's at {b.percent} percent.", f"बैटरी {b.percent} प्रतिशत है।"
    hours = b.minutes_left / 60
    left: Both = (f"about {round(hours)} hour{'s' if round(hours) > 1 else ''}", f"क़रीब {round(hours)} घंटे") if hours >= 1 else \
        (f"about {b.minutes_left} minutes", f"क़रीब {b.minutes_left} मिनट")
    return f"Battery's at {b.percent} percent, {left[0]} left.", f"बैटरी {b.percent} प्रतिशत है, {left[1]} और चलेगी।"


@tool("Take a screenshot and save it as a picture.", final=True, ask=("Take a screenshot?", "स्क्रीनशॉट ले लूँ?"), wanted=r"screen\s?shot|capture|स्क्रीन\s?शॉट")
def screenshot(ctx, area: Literal["screen", "window"] = "screen") -> Result:
    folder = win.folder("screenshots") or win.folder("pictures") or win.folder("home")
    file = folder / f"Screenshot {datetime.now():%Y-%m-%d %H%M%S}.png"
    front = win.foreground() if area == "window" else None
    hardware.screenshot(file, win.visible_area(front) if front else None)
    ctx.remember(file)
    return Result(("Saved it in your Screenshots folder.", "स्क्रीनशॉट ले लिया, स्क्रीनशॉट्स फ़ोल्डर में है।"), data=f"Saved as {file}")


# --- power -----------------------------------------------------------------------------------

_POWER_QUESTIONS = {"shut_down": ("Shut down the laptop?", "लैपटॉप बंद कर दूँ?"), "restart": ("Restart the laptop?", "लैपटॉप रीस्टार्ट कर दूँ?"),
                    "lock": ("Lock the laptop?", "लैपटॉप लॉक कर दूँ?"), "sleep": ("Put the laptop to sleep?", "लैपटॉप को सुला दूँ?"),
                    "cancel": ("Cancel the shutdown?", "बंद होना रोक दूँ?")}


def _power_check(ctx, action: str) -> Check | None:
    return Check(Level.ASK, _POWER_QUESTIONS[action]) if action in ("shut_down", "restart") else None


@tool("Lock the screen, put the laptop to sleep, shut it down or restart it, or cancel a shutdown.", check=_power_check, final=True, when_locked=True, ask=lambda args: _POWER_QUESTIONS[args["action"]],
      wanted=r"lock|sleep|shut|turn off|power|restart|reboot|cancel|band|लॉक|स्लीप|बंद|रीस्टार्ट|कैंसल")
async def power(ctx, action: Literal["lock", "sleep", "shut_down", "restart", "cancel"]) -> Result:
    if action == "cancel":
        return Result(("Cancelled.", "रद्द कर दिया।")) if ctx.cancel_power() else \
            Result(("Nothing was about to happen.", "ऐसा कुछ होने वाला नहीं था।"))
    if action == "lock":
        hardware.lock()
        return Result(("Locked.", "लॉक कर दिया।"))
    if action == "sleep":
        ctx.later(_SLEEP_DELAY_S, hardware.sleep)
        return Result(("Good night. Going to sleep.", "ठीक है, लैपटॉप सो रहा है।"))
    ctx.later(SHUTDOWN_DELAY_S, lambda: hardware.shut_down(restart=action == "restart"))
    what: Both = ("Restarting", "रीस्टार्ट") if action == "restart" else ("Shutting down", "बंद")
    return Result((f"{what[0]} in {SHUTDOWN_DELAY_S} seconds. Say \"Hey Jarvis, cancel\" if you change your mind.",
                   f"{SHUTDOWN_DELAY_S} सेकंड में {what[1]} हो जाएगा। रोकना हो तो बोलना, कैंसल।"))
