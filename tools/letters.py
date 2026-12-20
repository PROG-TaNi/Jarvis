"""Writing a mail: it opens in Gmail in your browser, you say from which mail ID it goes, and it's sent only after your yes.

Gmail has a link for a new mail with everything filled in. Which mail ID is in use stands in the window's title
("Compose Mail - you@gmail.com - Gmail"), so Jarvis checks that before it sends anything.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, urlencode

from tools import win
from tools.base import Problem
from tools.names import closeness

ADDRESS = re.compile(r"[a-z0-9._%+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+", re.I | re.A)
_TITLE = re.compile(r"(?P<page>.+?) - (?P<address>\S+@\S+\.\S+) - ")   # "Compose Mail - you@gmail.com - Gmail - Comet"
_LINK = 7000        # characters of link that Gmail still accepts; it refuses 12,000
_PATIENCE_S = 75    # Gmail takes 6 to 8 seconds to open, and up to 40 when the laptop is busy
MOST_BYTES = 25_000_000   # for all files together: Gmail turns more than that into a link to Google Drive
_UPLOAD_S = 20      # plus a second for every 100 KB
_ATTACH = re.compile(r"attach files|फ़ाइलें अटैच|फ़ाइलें जोड़ें", re.I)
_ATTACHED = re.compile(r"(?:^|\. )Attachment: (.+?)\. Press enter")        # what Gmail calls a file that has arrived
_ARRIVING = re.compile(r"^(?:Uploading|Saving) attachment: (.+?)\. Press")
_SENDING_S = 8


@dataclass
class Draft:
    to: list[str]                # addresses
    nobody: list[str]            # people without one
    subject: str
    body: str
    mail_id: str = ""            # the one it's open in
    title: str = ""              # of its window
    asked_in: int = -1           # the turn in which you were asked for the mail ID
    too_long: bool = False       # the text didn't fit into the link, so it's on the clipboard
    files: list[Path] = field(default_factory=list)   # to be attached once it's clear which mail ID it goes from
    sender: str = ""             # the mail ID it will go from, if that is clear before it's open
    new: tuple[str, str] | None = None   # a person whose address you have just told Jarvis
    chosen: bool = False         # you've said which one


class MailIds:
    """Your own addresses: those you typed into the app, and those Jarvis has seen in Gmail's window. The last one used comes first."""

    def __init__(self, cfg, file: Path):
        self._cfg, self._file = cfg, file

    def __call__(self) -> list[str]:
        try:
            seen = [a for a in json.loads(self._file.read_text(encoding="utf-8")) if ADDRESS.fullmatch(a)]
        except (OSError, ValueError, TypeError):
            seen = []
        login = self._cfg.mail_login()
        every = seen + ([self.usual] if self.usual else []) + ADDRESS.findall(str(self._cfg.get("mail.ids", "") or "")) + ([login[0]] if login else [])
        once: dict[str, str] = {}
        for a in every:
            once.setdefault(a.lower(), a)
        return list(once.values())

    @property
    def usual(self) -> str:
        """The one your mails go from unless you say otherwise, or "" to be asked every time."""
        m = ADDRESS.search(str(self._cfg.get("mail.from", "") or ""))
        return m[0] if m else ""

    def used(self, address: str) -> None:
        ids = [address] + [a for a in self() if a.lower() != address.lower()]
        self._file.parent.mkdir(parents=True, exist_ok=True)
        self._file.write_text(json.dumps(ids[:8]), encoding="utf-8")

    def meant(self, said: str) -> str | None:
        """The one that fits what you said best: "the hello one" -> "hello.asha@example.com"."""
        ids = self()
        if m := ADDRESS.search(said):   # a whole address is that one or none: a similar one would be the wrong sender
            return next((a for a in ids if a.lower() == m[0].lower()), None)
        said = _bare(said)
        names = [(a, _bare(a.split("@")[0])) for a in ids]
        fits = [a for a, name in names if len(said) >= 3 and said in name or len(name) >= 4 and name in said]
        return fits[0] if len(fits) == 1 else next((a for a, name in names if closeness(said, name) >= 0.8), None)


def _bare(text: str) -> str:
    return re.sub(r"[\W_]", "", text.lower())


def written(text: str) -> str:
    """"rohan dot mehta at gmail dot com" -> "rohan.mehta@gmail.com", as far as that is clear."""
    text = re.sub(r"\s*(?:\bat the rate(?: of)?\b|\bat\b|@)\s*(?=[\w-]+\s*(?:\bdot\b|\.))", "@", text.lower())
    text = re.sub(r"\s*\bunderscore\b\s*", "_", re.sub(r"\s*\b(?:dot)\b\s*", ".", text))
    return text


def you_said(ctx, address: str) -> bool:
    """Did you say or type this address yourself in the last few requests? The AI must not make one up."""
    return any(_bare(address) in _bare(written(words)) for words in (ctx.said, *ctx.said_before))


# --- the browser ---------------------------------------------------------------------------------

def link(d: Draft, mail_id: str = "") -> str:
    """Gmail's link for a new mail. Without a mail ID it's the first one that is signed in."""
    parts = {"view": "cm", "fs": "1", "tf": "cm", "to": ",".join(d.to), "su": d.subject, "body": d.body}
    where = "https://mail.google.com/mail/" + ("?" if mail_id else "u/0/?")
    parts = ({"authuser": mail_id} if mail_id else {}) | {k: v for k, v in parts.items() if v}
    whole = where + urlencode(parts, quote_via=quote)
    d.too_long = len(whole) > _LINK
    if d.too_long:
        parts.pop("body")
        whole = where + urlencode(parts, quote_via=quote)
    return whole


def open_in_gmail(ctx, d: Draft, mail_id: str = "") -> None:
    """Open it, without waiting for the page."""
    name = ctx.cfg.get("mail.write_in", "comet")
    address, exe = link(d, mail_id), win.browser_exe(name)
    if d.too_long:
        win.set_clipboard(d.body)
    if exe:
        win.open_with(exe, address)
    else:
        win.shell_open(address)   # that browser isn't installed, so it's the normal one


def browser_titles() -> dict[int, str]:
    return {w.hwnd: w.title for w in win.windows() if _is_browser(w)}


def wait_for_gmail(before: dict[int, str], d: Draft) -> bool:
    """Until the new mail is open, even if you are back in another window by then. `d` then says which mail ID it's open in.

    `before`: browser_titles() before it was opened, as there may have been a mail like it already.
    """
    end, changed = time.monotonic() + _PATIENCE_S, set()
    while time.monotonic() < end:
        win.check_halt()
        for hwnd, title in browser_titles().items():
            if before.get(hwnd) != title:
                changed.add(hwnd)
            if hwnd in changed and (m := _TITLE.match(title)):
                d.mail_id, d.title = m["address"], title
                return True
        time.sleep(0.15)
    return False


def close_tab(d: Draft) -> None:
    """Close the tab with this mail, if it's the one you see in its window: it's about to be opened under another mail ID."""
    w = next((w for w in win.windows() if _is_browser(w) and w.title == d.title), None) if d.title else None
    if w and win.focus(w):
        time.sleep(0.3)
        if (now := win.foreground()) and (now.hwnd, now.title) == (w.hwnd, w.title):
            win.press(["ctrl", "w"])
            time.sleep(0.3)


def _is_browser(window: win.Window) -> bool:
    return window.program in ("comet", "chrome", "msedge", "brave", "firefox", "opera", "vivaldi")


def on_screen(d: Draft | None) -> tuple[win.Window, str]:
    """The window with the new mail, and the mail ID it would go from."""
    for w in win.windows():   # the one used last comes first
        if _is_browser(w) and (m := _TITLE.match(w.title)) and (w.title == (d.title if d else "") or m["page"].lower().startswith("compose")):
            return w, m["address"]
    raise Problem("I can't see a new mail on the screen. If it's in another tab, click that tab first",
                  "स्क्रीन पर कोई नया मेल नहीं दिख रहा। अगर दूसरे टैब में है, तो पहले उस टैब पर क्लिक करो")


def attached(window: win.Window) -> tuple[list[str], list[str]]:
    """The names of the files in this mail: (those that are there, those still on their way)."""
    names = [p.name for p in win.read_page(window)[1] if p.role == "group"]
    return [m[1] for n in names if (m := _ATTACHED.match(n))], [m[1] for n in names if (m := _ARRIVING.match(n))]


def attach(window: win.Window, files: list[Path]) -> None:
    """Add files to the mail in this window, and wait until Gmail has them. Raises Problem."""
    there, _ = attached(window)
    files = [f for f in files if f.name not in there]
    if not files:
        return
    end, button = time.monotonic() + 15, None
    while button is None:
        win.check_halt()
        button = next((p for p in win.read_page(window)[1] if p.role == "button" and _ATTACH.match(p.name)), None)
        if button is None and time.monotonic() > end:
            raise Problem("I couldn't find Gmail's button for attaching files. Drag the file into the mail yourself", "जीमेल में फ़ाइल जोड़ने का बटन नहीं मिला। फ़ाइल ख़ुद मेल में खींच दो")
        time.sleep(0.1)
    if not win.press_on(window, button) or not win.choose_files(window, files):
        raise Problem("Gmail didn't take the file. Drag it into the mail yourself, then say send it", "जीमेल ने फ़ाइल नहीं ली। उसे ख़ुद मेल में खींच दो, फिर भेजने को कहो")
    wanted, end = {f.name for f in files}, time.monotonic() + _UPLOAD_S + sum(f.stat().st_size for f in files) / 100_000
    while time.monotonic() < end:
        win.check_halt()
        there, coming = attached(window)
        if wanted <= set(there) and not coming:
            return
        time.sleep(0.25)
    missing = " and ".join(sorted(wanted - set(there))) or "the file"
    raise Problem(f"Gmail hasn't finished with {missing} yet. Look at the mail, and say send it when the file is there",
                  f"जीमेल में {missing} अभी पूरी नहीं आई। मेल देख लो, और फ़ाइल आ जाए तो भेजने को कहो")


def send(window: win.Window) -> bool:
    """Press Gmail's shortcut for Send in exactly this window. Returns whether the mail has left the screen."""
    if attached(window)[1]:
        raise Problem("A file is still being uploaded, so nothing was sent. Try again in a moment", "फ़ाइल अभी अपलोड हो रही है, इसलिए नहीं भेजा। थोड़ी देर में फिर कहो")
    if not win.focus(window):
        raise Problem("I couldn't get Gmail to the front, so nothing was sent", "जीमेल सामने नहीं आया, इसलिए कुछ नहीं भेजा")
    time.sleep(0.3)
    now, cursor = win.foreground(), win.focused_element()
    if now is None or (now.hwnd, now.title) != (window.hwnd, window.title):
        raise Problem("Something else came to the front, so nothing was sent", "कुछ और सामने आ गया, इसलिए कुछ नहीं भेजा")
    if cursor and re.search(r"address and search|address bar", cursor.name, re.I):
        raise Problem("Click into the mail once, then say send it again", "एक बार मेल के अंदर क्लिक करो, फिर भेजने को कहो")
    win.press(["ctrl", "enter"])
    end = time.monotonic() + _SENDING_S
    while time.monotonic() < end:
        now = next((w for w in win.windows() if w.hwnd == window.hwnd), None)
        if now is None or now.title != window.title:
            return True
        time.sleep(0.15)
    return False
