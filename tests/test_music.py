"""Playing music by name, with a pretend Spotify: the right result is chosen, and Jarvis only says what is really playing."""
import pytest

from tools import hardware, music, win
from tools.base import Problem
from tools.hardware import Playing
from tools.win import App, Piece


def row(title, about="", button=None, links=()):
    """One line of results, with its pieces in the order Spotify has them."""
    return [Piece("row", title), Piece("group", title), Piece("button", button or f"Play {title}", title), Piece("gridcell", title), Piece("link", title),
            *([Piece("gridcell", about)] if about else []), *(Piece("link", x) for x in links), Piece("button", f"More options for {title}")]


RESULTS = [*row("Shape of You - Dance Mix", "Song • Somebody"), *row("Shape of You", "Song • Ed Sheeran", "Play"), *row("Shape of You Hits", "Playlist • Anna"),
           *row("Ed Sheeran", "Artist"), *row("÷ (Deluxe)", "Album • Ed Sheeran"), *row("Perfect", links=("Ed Sheeran",))]


class Spotify:
    """Shows `results[query]` after a few looks, and plays what is pressed."""

    def __init__(self, pc):
        self.pc, self.results, self.shown, self.title, self.slow, self.ignores = pc, {}, [], "", 2, False
        self.now: Playing | None = None
        self.pressed, self.waiting, self.late = [], None, 0

    def open(self, target):
        self.pc.did.append(f"open {target}")
        if not any(w.program == "Spotify" for w in self.pc.open):
            self.pc.window("Spotify")
        query = target.removeprefix("spotify:search:").replace("%20", "+")
        self.waiting, self.late = (("Spotify – Liked Songs", self.results.get("liked", [])) if target == "spotify:collection" else (f"Search for {query} | Spotify", self.results.get(query, []))), self.slow

    def look(self, window):
        if self.waiting:
            self.title = self.waiting[0]   # the title comes first, above the old results
            if self.late <= 0:
                self.shown, self.waiting = self.waiting[1], None
            self.late -= 1
        return self.title, self.shown

    def push(self, piece):
        self.pressed.append(piece.name)
        self.old, self.ticks = self.now, 3
        if not self.ignores:
            f = next((f for f in music.found_in(self.shown) if f.button is piece), music.Found("My song"))   # or the button above the list
            self.next = Playing(f.title, f.by or "Someone", True)

    async def playing_in(self, program):
        if self.pressed and not self.ignores:   # Windows names the old song for a moment
            self.ticks -= 1
            return self.next if self.ticks < 0 else self.old and Playing(self.old.title, self.old.artist, True)
        return self.now


@pytest.fixture
def spotify(pc, ctx, monkeypatch):
    s = Spotify(pc)
    monkeypatch.setattr(win, "shell_open", s.open), monkeypatch.setattr(win, "read_page", s.look), monkeypatch.setattr(win, "push", s.push)
    monkeypatch.setattr(hardware, "playing_in", s.playing_in)
    monkeypatch.setattr(ctx.apps, "find", lambda name: App("Spotify", "Spotify"))
    for name, value in {"_OPENS_S": 1.5, "_SETTLES_S": 0.3, "_STARTS_S": 1.5, "_SURE_S": 0.15, "_AGAIN_S": 0.5}.items():
        monkeypatch.setattr(music, name, value)
    s.results = {"Shape+of+You+Ed+Sheeran": RESULTS, "Shape+of+You": RESULTS, "Ed+Sheeran": RESULTS, "liked": [Piece("button", "Play Liked Songs"), *row("My song")]}
    return s


def test_reading_the_results():
    found = music.found_in(RESULTS)
    assert [(f.title, f.kind, f.by) for f in found] == [("Shape of You - Dance Mix", "song", "Somebody"), ("Shape of You", "song", "Ed Sheeran"), ("Shape of You Hits", "playlist", "Anna"),
                                                        ("Ed Sheeran", "artist", ""), ("÷ (Deluxe)", "album", "Ed Sheeran"), ("Perfect", "", "Ed Sheeran")]
    assert music.found_in([Piece("button", "Play"), Piece("row", "no button")]) == []


@pytest.mark.parametrize("what, by, kind, title", [
    ("Shape of You", "", "song", "Shape of You"), ("shape of you", "ed sheeran", "song", "Shape of You"), ("Shape of You Ed Sheeran", "", "song", "Shape of You"),
    ("shape of you dance mix", "", "song", "Shape of You - Dance Mix"), ("Ed Sheeran", "", "artist", "Ed Sheeran"), ("shape of you", "", "playlist", "Shape of You Hits"),
    ("perfect", "Ed Sheeran", "song", "Perfect")])
def test_the_original_is_chosen_unless_you_ask_for_something_else(what, by, kind, title):
    assert music.best(music.found_in(RESULTS), what, by, kind)[0].title == title


async def test_a_song_by_name(ctx, spotify):
    heard = []
    ctx.meanwhile = lambda words: heard.append(words[0])
    r = await music.play_music(ctx, "Shape of You", "Ed Sheeran")
    assert r.say == ("Playing Shape of You by Ed Sheeran.", "Ed Sheeran का Shape of You चला दिया।") and spotify.pressed == ["Play"]
    assert heard == ["Let me find that on Spotify."] and spotify.pc.did == ["open spotify:search:Shape%20of%20You%20Ed%20Sheeran"]


async def test_the_old_results_are_not_played_and_the_old_song_is_not_named(ctx, spotify):
    spotify.title, spotify.shown, spotify.now = "Search for Kesariya | Spotify", row("Kesariya", "Song • Pritam"), Playing("Kesariya", "Pritam", True)
    spotify.pc.window("Spotify")
    assert (await music.play_music(ctx, "Shape of You")).say[0] == "Playing Shape of You by Ed Sheeran."
    assert spotify.pressed == ["Play"]


async def test_just_some_music(ctx, spotify):
    assert (await music.play_music(ctx)).say[0] == "Playing My song by Someone." and spotify.pressed == ["Play Liked Songs"]


async def test_when_nothing_starts_jarvis_does_not_say_that_it_plays(ctx, spotify):
    spotify.ignores = True
    with pytest.raises(Problem, match="didn't start it"):
        await music.play_music(ctx, "Shape of You")
    spotify.pressed, spotify.now = [], Playing("Kesariya", "Pritam", True)   # the old song simply goes on
    with pytest.raises(Problem, match="didn't start it"):
        await music.play_music(ctx, "Shape of You")


async def test_nothing_found(ctx, spotify):
    with pytest.raises(Problem, match="didn't show anything for Xyzzy"):
        await music.play_music(ctx, "Xyzzy")
    assert spotify.pressed == []


async def test_something_else_is_said_to_be_something_else(ctx, spotify):
    spotify.results["Qwertz"] = row("Blue Moon", "Song • Elvis Presley")
    assert (await music.play_music(ctx, "Qwertz")).say[0] == "The closest I found is Blue Moon by Elvis Presley."


async def test_the_kill_switch_stops_the_search(ctx, spotify):
    win.halt.set()
    with pytest.raises(win.Stopped):
        await music.play_music(ctx, "Shape of You")
    assert spotify.pressed == []


async def test_without_the_app_it_opens_in_the_browser(ctx, pc, monkeypatch):
    monkeypatch.setattr(ctx.apps, "find", lambda name: None)
    r = await music.play_music(ctx, "Kesariya")
    assert "isn't on this laptop" in r.say[0] and pc.did == ["open https://open.spotify.com/search/Kesariya"]
