"""Jarvis as a friend: what it says of its own accord, when it keeps quiet, and ideas at the end of an answer."""
import json
from dataclasses import replace
from datetime import datetime, timedelta

import pytest

from brain import intents
from brain.conversation import Conversation
from core import friend as friend_module
from core.friend import HOW_OFTEN, LINES, Friend, Suggestions, _clock, _hours
from core.settings import Settings
from tools import win
from tts.feeling import FEELINGS


class Cfg(dict):
    def get(self, key, default=None):
        return dict.get(self, key, default)


class Someone:
    """The assistant, as far as the friend needs it."""
    speaks_hindi = False

    def __init__(self):
        self.said, self.free = [], True

    def chat_up(self, words, feels=""):
        if self.free:
            self.said.append((words[0], feels))
        return self.free


@pytest.fixture
def day(pc, tmp_path, monkeypatch):
    """A pretend day: day.at(14) moves the clock to 2 pm, with you at the laptop all the time."""
    class Day:
        now = datetime(2026, 3, 10, 8, 0)
        cfg, assistant, notes, taken, calls, quiet = Cfg({"friend.speaks_up": "sometimes"}), Someone(), [], False, False, False

        def make(self):
            return Friend(self.assistant, self, self.cfg, tmp_path / "friend.json", lambda: self.now, pick=lambda c: c[0], quiet=lambda: self.quiet)

        def show(self, text):
            self.notes.append(text)

        async def at(self, hour, minute=0, days=0):
            self.now = datetime(2026, 3, 10 + days, hour, minute)
            return await self.friend.look()
    d = Day()
    d.friend = d.make()
    pc.song = replace(pc.song, playing=False)
    monkeypatch.setattr(win, "screen_is_taken", lambda: d.taken)
    monkeypatch.setattr(friend_module, "used_by_others", lambda what: d.calls)
    return d


async def test_a_day_with_a_friend(day):
    assert await day.at(8) == "morning" and day.assistant.said[0][1] == "happy" and "morning" in day.assistant.said[0][0].lower()
    assert await day.at(9) == ""
    assert await day.at(10, 30) == "long" and "two and a half hours" in day.assistant.said[-1][0]
    assert await day.at(11, 30) == ""                # a break was suggested an hour ago
    assert await day.at(13, 30) == "lunch"
    assert await day.at(14) == ""                    # not again so soon
    assert await day.at(19) == "long"
    assert await day.at(20, 30) == "evening"
    assert await day.at(21, 59) == ""                # four times is enough for "sometimes"
    assert len(day.assistant.said) == 5 and json.loads(day.friend._file.read_text())["count"] == 4


async def test_late_at_night_it_worries_and_then_it_gets_cross(day):
    day.friend._since = datetime(2026, 3, 10, 22, 0)
    assert await day.at(0, 15, days=1) == "late" and day.assistant.said[-1] == ("It's midnight. Whatever it is, it'll still be there tomorrow. Get some sleep?", "caring") or "twelve" in day.assistant.said[-1][0]
    assert await day.at(1, 0, days=1) == ""
    assert await day.at(2, 5, days=1) == "very_late" and day.assistant.said[-1][1] == "angry"
    assert await day.at(3, 30, days=1) == ""


async def test_when_it_keeps_quiet(day, pc):
    for attribute in ("taken", "calls", "quiet"):   # a full-screen film, a call, the microphone switched off
        setattr(day, attribute, True)
        assert await day.at(8) == "" and day.assistant.said == [] and day.notes == []
        setattr(day, attribute, False)
    pc.idle = 90.0                                  # nobody there
    assert await day.at(8) == ""
    pc.idle, pc.locked = 0.0, True
    assert await day.at(8) == ""
    pc.locked = False
    day.cfg["friend.speaks_up"] = "never"
    assert await day.at(8) == "" and day.assistant.said == []
    day.cfg["friend.speaks_up"] = "sometimes"
    day.cfg["camera.greet"] = True                  # the camera says hello already
    assert await day.at(8) == ""


async def test_with_music_on_it_only_writes(day, pc):
    pc.song = replace(pc.song, playing=True)
    assert await day.at(8) == "morning" and day.assistant.said == [] and len(day.notes) == 1
    pc.song = replace(pc.song, playing=False)
    day.assistant.free = False                      # you're talking to Jarvis already
    assert await day.at(11) == "long" and len(day.notes) == 2


async def test_a_break_counts(day, pc):
    await day.at(8)
    pc.idle = 600.0
    await day.at(9, 50)
    pc.idle = 0.0
    assert await day.at(10) == "" and await day.at(11, 30) == "" and await day.at(12, 10) == "long"


async def test_a_low_battery(day, pc):
    pc.power = replace(pc.power, percent=12, plugged=False)
    assert await day.at(15) == "battery" and "12 percent" in day.assistant.said[-1][0] and day.assistant.said[-1][1] == "warning"
    assert await day.at(15, 10) != "battery"
    assert await day.at(18, 30) == "battery"


async def test_it_remembers_after_a_restart_and_calls_you_by_your_name(day):
    day.cfg["assistant.user_name"] = "Asha"
    await day.at(8)
    assert "Asha" in day.assistant.said[0][0]
    day.friend = day.make()
    assert await day.at(9) == ""                    # it has said good morning already
    assert await day.at(8, days=1) == "morning" and day.assistant.said[-1][0] != day.assistant.said[0][0]   # in other words
    day.friend._file.write_text("[]", encoding="utf-8")
    assert day.make()._state == {}


def test_every_line_works_in_both_languages():
    facts = {"name": ", Asha", "percent": 12, "clock": "two", "hours": "two hours", "Hours": "Two hours"}
    for kind, lines in LINES.items():
        for feels, (english, hindi) in lines:
            assert feels in FEELINGS and english.format(**facts) and any("\u0900" <= c <= "\u097f" for c in hindi.format(**facts)), kind
    assert [_clock(datetime(2026, 3, 10, h, m))[0] for h, m in ((13, 5), (13, 30), (13, 50), (23, 55), (2, 10))] == ["one o'clock", "half past one", "two o'clock", "midnight", "two in the morning"]
    assert _clock(datetime(2026, 3, 10, 13, 30))[1] == "डेढ़" and _hours(2.6 * 3600) == ("two and a half hours", "ढाई घंटे") and _hours(3 * 3600)[0] == "three hours"


def test_ideas_come_only_now_and_then():
    time = [0.0]
    s = Suggestions(Cfg(), lambda: time[0], lambda: 0.0)
    got = []
    for _ in range(40):
        time[0] += 60
        got.append(s.now())
    assert got[:3] == [False] * 3 and got[3] and 3 <= sum(got) <= 5
    unlucky = Suggestions(Cfg(), lambda: 1e9, lambda: 0.9)
    assert not any(unlucky.now() for _ in range(40))
    never = Suggestions(Cfg({"friend.speaks_up": "never"}), lambda: 1e9, lambda: 0.0)
    assert not any(never.now() for _ in range(40))


def test_you_can_answer_what_it_said_by_itself():
    now = [0.0]
    c = Conversation(clock=lambda: now[0])
    c.jarvis_added("Shall I put on some of your songs?")
    assert c.ended_with_a_question
    c.you_said("yes please")
    said = c.messages("system", "It is evening.")[-1]["content"]
    assert 'you said to them of your own accord: "Shall I put on some of your songs?"' in said and said.endswith("yes please") and "It is evening." in said
    c.jarvis_said("Here you go."), c.you_said("louder")
    assert "own accord" not in c.messages("system", "")[-1]["content"]
    c.forget_everything()
    c.jarvis_added("How was your day?")
    now[0] += 3600
    c.you_said("what's the time")
    assert "own accord" not in c.messages("system")[-1]["content"]


def test_how_often_it_speaks_up_is_yours_to_say(cfg, ctx, tmp_path):
    for said, often in (("stop giving me suggestions", "never"), ("don't talk to me unless I ask you", "never"), ("talk to me more often", "often"), ("बिना पूछे मत बोलो", "never"), ("talk to me sometimes", "sometimes")):
        assert [(c.name, c.args) for c in intents.match(said, ctx)] == [("speak_up", {"how_often": often})], said
    assert not intents.match("suggest me a movie", ctx)   # that one is for the AI
    s = Settings(Cfg2(cfg), tmp_path / "settings.json")
    assert s.change("friend.speaks_up", "often") == "often" and set(HOW_OFTEN) == {"never", "sometimes", "often"}
    with pytest.raises(ValueError):
        s.change("friend.speaks_up", "always")


class Cfg2:
    """A copy to change, so that the other tests keep theirs."""

    def __init__(self, cfg):
        self._cfg, self._own = cfg, {}

    def get(self, key, default=None):
        return self._own.get(key, self._cfg.get(key, default))

    def set(self, key, value):
        self._own[key] = value


def test_time_away_is_not_counted_as_work():
    assert friend_module.Friend.BREAK_S < friend_module.Friend.LONG_S and timedelta(seconds=friend_module.Friend.LONG_S) >= timedelta(hours=1)
