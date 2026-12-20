"""Opening apps, folders, files and websites by name, and arranging windows."""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

from stt.phrases import normalise
from tools import win
from tools.base import Both, Check, Level, Problem, Result, short, tool
from tools.names import MAYBE, SURE, best, closeness

log = logging.getLogger("jarvis.apps")

_ALIASES = {"chrome": "google chrome", "vs code": "visual studio code", "vscode": "visual studio code", "code": "visual studio code",
            "calc": "calculator", "cmd": "command prompt", "ppt": "powerpoint", "file manager": "file explorer",
            "this pc": "file explorer", "my computer": "file explorer", "my files": "file explorer", "powershell": "windows powershell"}
_BROWSER = frozenset(normalise(n) for n in ("browser", "web browser", "the browser", "internet", "ब्राउज़र", "ब्राउजर", "इंटरनेट"))
# One of these alone could mean anything, so it doesn't count as part of an app's name.
_VAGUE = frozenset("""file files folder folders notes note app apps window windows new web desktop tools tool manager studio media player
    version options help remote data update updates install documentation samples services microsoft page site game video music list""".split())
# Start menu entries that do something the moment they're opened.
_CHANGES_THINGS = re.compile(r"\b(un)?install\b|\breset\b|\brepair\b|\bremove\b|\bupdates?\b|\brecovery\b", re.I)
_PATIENCE_S = 15   # how long an app may take to open


class AppList:
    """The apps in the Start menu. Listing them takes a second or two, so that's done ahead of time."""

    def __init__(self, read: Callable[[], list[win.App]] | None = None):
        self._read = read or (lambda: win.installed_apps())
        self._apps: list[win.App] = []
        self._read_at = -1e9

    def load(self) -> None:
        self._apps, self._read_at = self._read(), time.monotonic()

    def known(self, name: str) -> win.App | None:
        """The app this surely means, going by what has been loaded."""
        return self._match(name, SURE)

    def find(self, name: str) -> win.App | None:
        """Also accepts a near miss, and looks again if the app may have been installed just now."""
        app = self._match(name, MAYBE)
        if app is None and time.monotonic() - self._read_at > 30:
            self.load()
            app = self._match(name, MAYBE)
        return app

    def _match(self, name: str, least: float) -> win.App | None:
        said = normalise(name)
        if said in _BROWSER:
            return next((a for a in self._apps if a.id == win.default_browser()), None)
        said = best(said, _ALIASES.items(), 0.93) or said
        exact = next((a for a in self._apps if normalise(a.name) == said), None)
        return exact or (None if set(said.split()) <= _VAGUE else best(said, ((a.name, a) for a in self._apps), least))

    def name_of(self, window: win.Window) -> str:
        """What people call the program this window belongs to."""
        app_id = win.window_app_id(window)
        return next((a.name for a in self._apps if app_id and a.id == app_id), "") or \
            win.program_description(window.exe) or window.program or "a program"


@dataclass(frozen=True)
class Target:
    kind: Literal["app", "website", "folder", "file"]
    label: str
    value: str
    app: win.App | None = None


_FILLER = re.compile(r"^(?:the|my|a|an|मेरा|मेरी|मेरे|mera|meri|mere)\s+", re.I)
_SORT = re.compile(r"\s+(app|application|program|website|site|page|folder|file|document|ऐप|एप|फ़ोल्डर|फोल्डर|फ़ाइल|फाइल|वेबसाइट)$", re.I)
_SORTS = {"app": "app", "application": "app", "program": "app", "ऐप": "app", "एप": "app", "website": "website", "site": "website",
          "page": "website", "वेबसाइट": "website", "folder": "folder", "फ़ोल्डर": "folder", "फोल्डर": "folder"}


def _resolve(ctx, name: str) -> Target:
    """What does this name mean? The answer is kept for this turn, so what was asked about is what gets opened."""
    if name not in ctx.targets:
        ctx.targets[name] = known(ctx, name) or _look_for(ctx, name)
    return ctx.targets[name]


def known(ctx, name: str, sure: bool = False) -> Target | None:
    """An address, path, app, standard folder or well-known site. With `sure`, no near misses and no slow lookups."""
    from tools import files, web

    text = _FILLER.sub("", name.strip().strip("\"'“”.")).strip()
    if file := files.as_path(ctx, text):
        return _path_target(file)
    if address := web.as_address(text):
        return Target("website", web.host_of(address), address)
    m = _SORT.search(text)
    sort, text = (_SORTS.get(m[1].lower(), "file"), text[:m.start()].strip()) if m else ("", text)
    page, fit = web.page_named(ctx.cfg, text) if sort in ("", "website") else ("", 0.0)
    if page and (sort or fit >= max((closeness(text, a.name) for a in [ctx.apps.known(text)] if a), default=0)):
        return Target("website", page, web.page(ctx.cfg, page))
    app = None if sort not in ("", "app") else ctx.apps.known(text) if sure or sort == "" else ctx.apps.find(text)
    folder = files.standard_folder(text) if sort in ("", "folder") else None
    if app and (folder is None or closeness(text, app.name) == 1):   # "screenshots" is the folder, not "Screenshots & Recordings"
        return Target("app", app.name, app.id, app)
    if folder:
        return Target("folder", f"the {folder.name} folder" if folder.parent != folder else str(folder), str(folder))
    if sort in ("", "website") and (site := web.known_site(ctx.cfg, text)):
        return Target("website", site, web.page(ctx.cfg, site))
    if sort == "website" and not sure and re.fullmatch(r"[\w-]+", text) and text.isascii():
        return Target("website", f"{text}.com", f"https://www.{text.lower()}.com")
    if sort == "" and not sure and (app := ctx.apps.find(text)):
        return Target("app", app.name, app.id, app)
    return None


def _look_for(ctx, name: str) -> Target:
    from tools import files

    return _path_target(files.locate(ctx, name, folders_too=True))


def _path_target(path: Path) -> Target:
    return Target("folder" if path.is_dir() else "file", path.name or str(path), str(path))


def _open_check(ctx, name: str, new_window: bool = False) -> Check | None:
    from tools import files, web

    t = _resolve(ctx, name)
    if t.kind == "website":
        return web.check_address(ctx, t.value)
    if t.app and _CHANGES_THINGS.search(t.label):
        return Check(Level.ASK, (f"Run {t.label}? It may change something on the laptop.", f"{t.label} चलाऊँ? इससे कुछ बदल सकता है।"))
    if t.kind in ("file", "folder"):
        return files.check_open(ctx, Path(t.value))
    return None


@tool("Open an app, folder, file or website. Takes a name, a full path or a web address.", check=_open_check, final=True,
      ask=("Open {name}?", "{name} खोलूँ?"),
      wanted=r"open|launch|start|run|show|play|go to|take me|visit|bring up|switch|khol|chala|dikha|chalu|खोल|चला|दिखा|चालू|लगा",
      name="e.g. Notepad, Downloads, youtube.com, or a path from find_files", new_window="true for a second window of an app that's already open")
def open_anything(ctx, name: str, new_window: bool = False) -> Result:
    t = _resolve(ctx, name)
    if t.kind == "website" and ctx.private_in == ctx.turn:
        from tools.browser import NOT_HERE

        return Result(data=NOT_HERE)
    if t.app:
        mine = [] if new_window else windows_of(ctx, t.app.name, t.app)
        if mine:
            win.focus(mine[0])
            return Result((f"Here's {t.label}.", f"लो, {t.label}।"))
    if t.kind in ("file", "folder"):
        ctx.remember(Path(t.value))
    before, front = {w.hwnd for w in win.windows()}, win.foreground()
    return Result((f"Opening {t.label}.", f"{t.label} खुल रहा है।"), data=f"Opening {t.label if t.app else t.value}.",
                  then=lambda: _open_and_wait(ctx, t, before, front))


def windows_of(ctx, name: str, app: win.App | None = None) -> list[win.Window]:
    """The open windows of one program, most recently used first."""
    return [w for w in win.windows() if app and win.window_app_id(w) == app.id
            or closeness(name, ctx.apps.name_of(w)) >= SURE or closeness(name, w.program) >= 0.98]


def _open_and_wait(ctx, t: Target, before: set[int], front: win.Window | None) -> None:
    """Open it, and wait until it's there. Otherwise the next action could type into the window you were in."""
    if t.app:
        win.run_app(t.app)
    else:
        win.shell_open(t.value)
    end = time.monotonic() + _PATIENCE_S
    while time.monotonic() < end and not win.stopped():
        now = win.foreground()
        if t.app:
            new = next((w for w in windows_of(ctx, t.app.name, t.app) if w.hwnd not in before), None)
            if new and now and front and now.hwnd == front.hwnd:   # still where you were, so it opened behind that
                time.sleep(0.3)
                win.focus(new)
        else:   # a new window, or a new page in the same one
            new = now if now and (front is None or (now.hwnd, now.title) != (front.hwnd, front.title)) else None
        if new:
            ready = time.monotonic() + 2
            while not win.takes_typing(new) and time.monotonic() < ready and win.is_open(new) and not win.stopped():
                time.sleep(0.1)
            return
        time.sleep(0.15)
    win.check_halt()
    raise Problem(f"{t.label} hasn't opened yet", f"{t.label} अभी तक नहीं खुला")


# --- windows ------------------------------------------------------------------------------

Action = Literal["switch_to", "close", "minimise", "maximise", "restore", "left_half", "right_half", "show_desktop"]


def _find_windows(ctx, name: str) -> tuple[list[win.Window], bool]:
    """(the windows meant, were they found by their title?). Without a name: the one in front."""
    if not normalise(name) or normalise(name) in ("this", "it", "this window", "current window", "current"):
        front = win.foreground()
        return ([front] if front else []), False
    name = _SORT.sub("", _FILLER.sub("", name.strip()))
    app = ctx.apps.known(name)
    if mine := windows_of(ctx, app.name if app else name, app):
        return mine, False
    return [w for w in win.windows() if closeness(name, w.title) >= SURE], True


_BROWSERS = frozenset("comet chrome msedge brave firefox chromium opera vivaldi arc".split())


def _window_check(ctx, action: str, name: str = "") -> Check | None:
    if action != "close":
        return None
    found, by_title = _find_windows(ctx, name)
    if any(w.hwnd == win.own_window() for w in found):
        return Check(Level.ASK, ("That's the window I'm running in. Close it? I'd stop too.", "यह मेरी अपनी विंडो है। इसे बंद कर दूँ? फिर मुझसे बात नहीं होगी।"))
    if len(found) > 1 and not by_title:
        return Check(Level.ASK, (f"Close all {len(found)} {ctx.apps.name_of(found[0])} windows?",
                                 f"{ctx.apps.name_of(found[0])} की सारी {len(found)} विंडो बंद कर दूँ?"))
    return None


def _ask_window(args: dict) -> Both:
    name = args.get("name")
    it: Both = (short(name), short(name)) if name else ("this window", "यह विंडो")
    english, hindi = {"switch_to": ("Switch to {}?", "{} पर जाऊँ?"), "close": ("Close {}?", "{} बंद कर दूँ?"), "minimise": ("Minimise {}?", "{} छोटा करूँ?"),
                      "maximise": ("Maximise {}?", "{} बड़ा करूँ?"), "restore": ("Restore {}?", "{} पहले जैसा करूँ?"),
                      "left_half": ("Move {} to the left?", "{} बाईं तरफ़ करूँ?"), "right_half": ("Move {} to the right?", "{} दाईं तरफ़ करूँ?"),
                      "show_desktop": ("Show the desktop?", "डेस्कटॉप दिखाऊँ?")}[args["action"]]
    return english.format(it[0]), hindi.format(it[1])


@tool("Switch to a window, close it, or change its size.", check=_window_check, final=True, ask=_ask_window, name="app or title; empty = the window in front",
      wanted=r"close|quit|exit|switch|go to|bring|minimi[sz]e|maximi[sz]e|full\s?screen|snap|left|right|side|desktop|hide|band|hata|बंद|हटा|छोटा|बड़ा|मिनिमाइज़|मैक्सिमाइज़|डेस्कटॉप")
def window(ctx, action: Action, name: str = "") -> Result:
    if action == "show_desktop":
        win.press(["win", "d"])
        return Result(("There's your desktop.", "लो, डेस्कटॉप।"))
    found, by_title = _find_windows(ctx, name)
    if not found:
        raise Problem(f"{short(name) or 'That'} isn't open", f"{short(name) or 'वह'} खुला नहीं है")
    w = found[0]
    label = short(name) if by_title else ctx.apps.name_of(w)
    if action == "close":
        return _close(ctx, found, label, by_title)
    if action == "switch_to":
        if not win.focus(w):
            raise Problem(f"Windows didn't let me bring {label} to the front", f"{label} को सामने नहीं ला पाए")
        return Result((f"Here's {label}.", f"लो, {label}।"))
    if action in ("left_half", "right_half"):
        win.snap(w, action.removesuffix("_half"))
        side: Both = ("left", "बाईं") if action == "left_half" else ("right", "दाईं")
        return Result((f"{label} is on the {side[0]}.", f"{label} {side[1]} तरफ़।"))
    win.show(w, action)
    return Result({"minimise": (f"Minimised {label}.", f"{label} छोटा कर दिया।"), "maximise": (f"Maximised {label}.", f"{label} बड़ा कर दिया।"),
                   "restore": (f"Restored {label}.", f"{label} पहले जैसा कर दिया।")}[action])


def _close(ctx, found: list[win.Window], label: str, by_title: bool) -> Result:
    if by_title and found[0].program in _BROWSERS:
        # The name matched a page, not the browser. Close that tab, not every tab in the window.
        if not win.focus(found[0]):
            raise Problem("Windows didn't let me get to that tab", "उस टैब तक नहीं पहुँच पाए")
        win.press(["ctrl", "w"])
        return Result(("Closed that tab.", "वह टैब बंद कर दिया।"))
    closing = found[:1] if by_title else found
    for w in closing:
        win.close(w)
    end = time.monotonic() + 1.5
    while time.monotonic() < end and (left := [w for w in closing if win.is_open(w)]):
        time.sleep(0.05)
    if left:
        return Result((f"{label} is still open. It may be asking whether to save something.",
                       f"{label} अभी खुला है। शायद सेव करने के बारे में पूछ रहा है।"))
    return Result((f"Closed {label}.", f"{label} बंद कर दिया।"))


@tool("Open or close Jarvis's own app: the window with the conversation, tasks, documents and settings.", final=True,
      ask=lambda args: ("Open my app?", "मेरा ऐप खोलूँ?") if args.get("show", True) else ("Close my app?", "मेरा ऐप बंद करूँ?"),
      wanted=r"\b(app|dashboard|window|panel)\b|ऐप|डैशबोर्ड", show="false = close it")
def jarvis_app(ctx, show: bool = True) -> Result:
    if ctx.show_app is None:
        raise Problem("my app only works in voice mode", "मेरा ऐप सिर्फ़ आवाज़ वाले मोड में चलता है")
    ctx.show_app(show)
    return Result(("Here it is.", "यह रहा।") if show else ("Closed it.", "बंद कर दिया।"))


@tool("How often Jarvis says something of its own accord: reminders to rest, ideas, suggestions.", final=True, wanted=r"suggest|recommend|idea|remind|talk|speak|quiet|disturb|bother|interrupt|chat|सुझाव|बोल|बात|टोक",
      ask=lambda args: ("Change how often I speak up by myself?", "मैं ख़ुद से कितनी बार बोलूँ, यह बदल दूँ?"))
def speak_up(ctx, how_often: Literal["never", "sometimes", "often"]) -> Result:
    if ctx.settings is None:
        raise Problem("that only works in voice mode", "यह सिर्फ़ आवाज़ वाले मोड में होता है")
    ctx.settings.change("friend.speaks_up", how_often)
    return Result({"never": ("Okay, I'll only speak when you ask me something.", "ठीक है, अब जब तुम कुछ पूछोगे, तभी बात होगी।"), "sometimes": ("Okay, I'll say something now and then.", "ठीक है, कभी-कभी कुछ कहने आ जाएँगे।"),
                   "often": ("Gladly. You'll hear from me more often.", "ख़ुशी से। अब और बातें होंगी।")}[how_often])


@tool("Show or hide Jarvis's desktop pet, the glowing sphere that floats on the screen.", final=True, wanted=r"pet|orb|पेट|ऑर्ब", show="false = hide it",
      ask=lambda args: ("Show my desktop pet?", "डेस्कटॉप पेट दिखाऊँ?") if args.get("show", True) else ("Hide my desktop pet?", "डेस्कटॉप पेट छुपाऊँ?"))
def desktop_pet(ctx, show: bool = True) -> Result:
    if ctx.settings is None:
        raise Problem("my desktop pet only works in voice mode", "डेस्कटॉप पेट सिर्फ़ आवाज़ वाले मोड में चलता है")
    ctx.settings.change("app.pet", show)
    return Result(("Here I am. Put me wherever you like.", "लो, आ गए। जहाँ चाहो वहाँ रख दो।") if show else ("Okay, I'm out of the way.", "ठीक है, हट गए।"))


@tool("Change Jarvis's own colour: to one colour, or so that it follows the mood of its answers or the time of day.", final=True, wanted=r"colou?r|rang|रंग|कलर", colour="a name or #RRGGBB",
      ask=lambda args: ("Change my colour?", "अपना रंग बदलूँ?"))
def jarvis_colour(ctx, colour: str = "", follow: Literal["", "mood", "day"] = "") -> Result:
    from core import look

    if ctx.settings is None:
        raise Problem("my colour only changes in voice mode", "मेरा रंग सिर्फ़ आवाज़ वाले मोड में बदलता है")
    if colour:
        try:
            ctx.settings.change("look.colour", look.colour(colour))
        except ValueError:
            raise Problem("I don't know that colour. You can choose any colour in my app, under Settings", "यह रंग मुझे नहीं पता। ऐप की सेटिंग्स में कोई भी रंग चुन सकते हो") from None
        ctx.settings.change("look.follow", follow or "one")
        return Result(("How do I look?", "कैसा लग रहा है?"))
    if not follow:
        raise Problem("which colour would you like?", "कौन सा रंग?")
    ctx.settings.change("look.follow", follow)
    return Result(("From now on my colour shows my mood.", "अब मेरा रंग मेरा मूड दिखाएगा।") if follow == "mood" else ("From now on I'm gold in the morning and blue at night.", "अब सुबह सुनहरा और रात को नीला।"))


@tool("List the open windows.", acts=False)
def list_windows(ctx) -> Result:
    open_now = win.windows()
    if not open_now:
        return Result(("Nothing is open.", "कुछ भी खुला नहीं है।"))
    names = list(dict.fromkeys(ctx.apps.name_of(w) for w in open_now))
    return Result((f"{len(open_now)} windows: {', '.join(names)}.", f"{len(open_now)} विंडो खुली हैं: {', '.join(names)}।"),
                  data="\n".join(f"{ctx.apps.name_of(w)}: {short(w.title, 80)}{' (minimised)' if w.minimised else ''}" for w in open_now),
                  outside=True)
