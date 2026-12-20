"""Playing a song, artist, album or playlist by name, in the Spotify app.

Spotify lets other programs start music only for people with a paid plan who register an app of their own. So Jarvis does what
you would do: it opens the search in the Spotify app and presses Play next to the best result. What it says afterwards comes
from Windows, which knows what is really playing.
"""
from __future__ import annotations

import asyncio
import re
import time
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import quote

from stt.phrases import normalise
from tools import hardware, win
from tools.base import Problem, Result, short, tool
from tools.hardware import Playing
from tools.names import closeness

_OPENS_S = 14.0     # Spotify may have to start first, which takes about 5 seconds
_SETTLES_S = 1.5    # if nothing in the results sounds like what you asked for, they get this long to change
_STARTS_S = 6.0
_SURE_S = 0.6       # a new title has to stay this long
_AGAIN_S = 3.0      # ask an open Spotify again after this time: now and then it misses a request
_CLOSE = 0.72
_KINDS = {"song": ("song",), "artist": ("artist",), "album": ("album", "single", "ep", "compilation"), "playlist": ("playlist",)}
_KIND = re.compile(r"^(Song|Artist|Album|Single|EP|Compilation|Playlist|Podcast|Show|Episode|Audiobook|Profile)(?: • (.+))?$")
_OTHER_VERSION = re.compile(r"\b(remix|mix|mashup|lo-?fi|slowed|reverb|sped up|karaoke|cover|instrumental|live|unplugged|reprise|8d|analysis|tribute)\b", re.I)


@dataclass
class Found:
    """One line of Spotify's search results."""
    title: str
    kind: str = ""
    by: str = ""
    button: Any = field(default=None, repr=False)
    playing: bool = False   # its button says Pause


def found_in(pieces: list[win.Piece]) -> list[Found]:
    """The results that can be played, in Spotify's order."""
    rows: list[Found] = []
    for p in pieces:
        if p.role == "row":
            rows.append(Found(p.name))
        elif not rows:
            continue
        elif not rows[-1].kind and (m := _KIND.match(p.name)):
            rows[-1].kind, rows[-1].by = m[1].lower(), m[2] or rows[-1].by
        elif p.role == "button" and rows[-1].button is None and re.match(r"(Play|Pause)\b", p.name):
            rows[-1].button, rows[-1].playing = p, p.name.startswith("Pause")
        elif p.role == "link" and not rows[-1].by and p.name != rows[-1].title:
            rows[-1].by = p.name
    return [r for r in rows if r.button is not None]


def fit(f: Found, what: str, by: str = "") -> float:
    """How well this result fits what was asked for, from 0 to 1."""
    title = _near(what, f.title)
    if by:
        return 0.6 * title + 0.4 * _near_any(by, f.by or f.title)
    return max(title, _near(what, f"{f.title} {f.by}"))   # "Shape of You Ed Sheeran"


def _near(said: str, name: str) -> float:
    said, name = normalise(said), normalise(re.sub(r"\((?:feat|with|from)\b.*?\)| - .*$", "", name) or name)
    return 1.0 if said and said == name else closeness(said, name) if said and name else 0.0


def _near_any(said: str, names: str) -> float:
    return max(_near(said, n) for n in (names, *names.split(",")))


def best(results: list[Found], what: str, by: str, kind: str) -> tuple[Found | None, float]:
    """(the result to play, how well it fits). Spotify's own order decides between equals."""
    def score(n: int) -> float:
        other = set(map(str.lower, _OTHER_VERSION.findall(results[n].title))) - set(map(str.lower, _OTHER_VERSION.findall(what)))
        return fit(results[n], what, by) + (0.2 if results[n].kind in _KINDS[kind] else 0) - (0.15 if other else 0) - 0.01 * n
    if not results:
        return None, 0.0
    f = results[max(range(len(results)), key=score)]
    return f, fit(f, what, by)


def _window() -> win.Window | None:
    return next((w for w in win.windows() if w.program.lower() == "spotify"), None)


def _look() -> tuple[str, list[win.Piece]]:
    w = _window()
    return win.read_page(w) if w else ("", [])


def _search(what: str, by: str, kind: str) -> tuple[Found | None, float]:
    """Open the search in Spotify, and pick a result as soon as the right list is there."""
    query = " ".join(filter(None, (what, by)))
    old = [f.title for f in found_in(_look()[1])]
    win.shell_open(f"spotify:search:{quote(query, safe='')}")
    until, new_since, f = time.monotonic() + _OPENS_S, 0.0, None
    again = time.monotonic() + (_AGAIN_S if old else _OPENS_S / 2)
    while time.monotonic() < until:
        win.check_halt()
        title, pieces = _look()
        if normalise(query) in normalise(title.replace("+", " ")):   # the title changes before the results do
            results = found_in(pieces)
            f, fits = best(results, what, by, kind)
            if f and fits >= _CLOSE:
                return f, fits
            new_since = new_since or (time.monotonic() if results and [r.title for r in results] != old else 0.0)
            if f and new_since and time.monotonic() - new_since > _SETTLES_S:
                return f, fits
        elif title and time.monotonic() > again:   # it was still starting, and missed the request
            win.shell_open(f"spotify:search:{quote(query, safe='')}")
            again = time.monotonic() + _AGAIN_S
        time.sleep(0.15)
    return f, 0.0


def _liked() -> Found | None:
    """The button that plays your Liked Songs."""
    win.shell_open("spotify:collection")
    until, again = time.monotonic() + _OPENS_S, time.monotonic() + (_AGAIN_S if _window() else _OPENS_S / 2)
    while time.monotonic() < until:
        win.check_halt()
        title, pieces = _look()
        if "Liked Songs" in title:
            if b := next((p for p in pieces if p.role == "button" and p.name in ("Play Liked Songs", "Pause Liked Songs")), None):
                return Found("Liked Songs", "playlist", button=b, playing=b.name.startswith("Pause"))
        elif title and time.monotonic() > again:
            win.shell_open("spotify:collection")
            again = time.monotonic() + _AGAIN_S
        time.sleep(0.15)
    return None


async def _starts(before: Playing | None, f: Found) -> Playing | None:
    """What Spotify plays now. For a moment after the click, Windows still names the song from before."""
    until, seen, since, now = time.monotonic() + _STARTS_S, "", 0.0, None
    while time.monotonic() < until:
        now = await hardware.playing_in("spotify")
        if now and now.playing and now.title:
            if f.kind == "song" and _near(now.title, f.title) >= _CLOSE:
                return now
            if now.title != seen:
                seen, since = now.title, time.monotonic()
            elif (before is None or now.title != before.title) and time.monotonic() - since > _SURE_S:
                return now
        await asyncio.sleep(0.1)
    started = now and now.playing and now.title and not (before and before.playing)   # the same song as last time, from its start
    return now if started else None


@tool("Play music in the user's Spotify app: a song, an artist, an album or a playlist by name, or with no name just their liked songs.", final=True, timeout_s=35,
      wanted=r"play|song|music|spotify|listen|hear|put on|gaa?n[ae]|baja|chala|laga|suna|गान|बजा|चला|लगा|सुना|म्यूज़िक|म्यूजिक|स्पॉ?टि",
      ask=lambda a: (f"Play {a['what'] or 'your liked songs'} on Spotify?", f"स्पॉटिफ़ाई पर {a['what'] or 'पसंदीदा गाने'} चलाऊँ?"),
      what="its name in Latin letters, spelled the way Spotify does: Kesariya, Arijit Singh, Punjabi hits. Empty = any music",
      by="for a song or album: the artist, if the user said who")
async def play_music(ctx, what: str = "", by: str = "", kind: Literal["song", "artist", "album", "playlist"] = "song") -> Result:
    what, by = " ".join(what.split()), " ".join(by.split())
    if not what and by:
        what, by, kind = by, "", "artist"
    if await asyncio.to_thread(ctx.apps.find, "Spotify") is None:
        link = (ctx.cfg.get("web.search_links", {}) or {}).get("spotify") or "https://open.spotify.com/search/{q}"
        win.shell_open(link.replace("{q}", quote(f"{what} {by}".strip(), safe="")))
        return Result(("The Spotify app isn't on this laptop, so I opened it in your browser. Press play there.",
                       "इस लैपटॉप पर स्पॉटिफ़ाई ऐप नहीं है, इसलिए ब्राउज़र में खोल दिया। वहाँ प्ले दबा दो।"))
    before = await hardware.playing_in("spotify")
    ctx.meanwhile(("Let me find that on Spotify.", "ज़रा स्पॉटिफ़ाई पर ढूँढते हैं।") if what else ("Let me put some music on.", "ज़रा गाने लगाते हैं।"))
    f, fits = await asyncio.to_thread(_search, what, by, kind) if what else (await asyncio.to_thread(_liked), 1.0)
    if f is None:
        if not what:
            raise Problem("I couldn't find your liked songs on Spotify. What would you like to hear?", "स्पॉटिफ़ाई पर पसंदीदा गाने नहीं मिले। क्या सुनना है?")
        raise Problem(f"Spotify didn't show anything for {short(what)}", f"स्पॉटिफ़ाई पर {short(what)} नहीं मिला",
                      data="Its window is open. If it shows a sign-in page, the user has to sign in there first.")
    if not (f.playing and before and before.playing):
        await asyncio.to_thread(win.push, f.button)
    now = await _starts(before, f)
    if now is None:
        raise Problem(f"I found {short(f.title)}, but Spotify didn't start it. Press play in its window", f"{short(f.title)} मिल गया, पर स्पॉटिफ़ाई ने चलाया नहीं। उसकी विंडो में प्ले दबा दो",
                      data="Don't say that it's playing.")
    song = f"{short(now.title)} by {short(now.artist)}" if now.artist else short(now.title)
    gaana = f"{short(now.artist)} का {short(now.title)}" if now.artist else short(now.title)
    if what and kind == "song" and fits < 0.5:
        return Result((f"The closest I found is {song}.", f"सबसे मिलता-जुलता यह मिला: {gaana}।"), outside=True)
    return Result((f"Playing {song}.", f"{gaana} चला दिया।"), outside=True)
