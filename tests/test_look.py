"""Jarvis's colour and its body: names of colours, the mood of an answer, the time of day, and the sphere in 3D."""
import colorsys
import time

import numpy as np
import pytest

from brain import intents
from core import look
from core.settings import Settings
from tests.test_notebook import world  # noqa: F401
from ui.app.holo import Hologram, colours, glass, turn


def hue(hexed: str) -> tuple[float, float, float]:
    h, s, v = colorsys.rgb_to_hsv(*(int(hexed[i:i + 2], 16) / 255 for i in (1, 3, 5)))
    return h * 360, s, v


@pytest.mark.parametrize("said, expected", [("blue", "#2E7BFF"), ("नीला", "#2E7BFF"), ("Laal", "#FF3A30"), ("सफ़ेद", "#C9DAF2"), ("the colour purple", "#9B5CFF"), ("dark green", "#25E07A"), ("#1af", "#11AAFF"), ("12ab9f", "#12AB9F")])
def test_names_of_colours(said, expected):
    assert look.colour(said) == expected


def test_anything_else_is_no_colour():
    for said in ("", "banana", "#12345", "rgb(1,2,3)", None):
        with pytest.raises(ValueError):
            look.colour(said)
    assert look.name_of("#2E7BFF") == "Arc blue" and look.name_of("#123456") == ""


def test_gold_in_the_morning_blue_at_night_and_never_grey_in_between():
    for h in (8, 10, 12.5, 15):
        assert 25 <= hue(look.of_the_day(h))[0] <= 48, h
    for h in (22, 23.9, 0, 3):
        assert 215 <= hue(look.of_the_day(h))[0] <= 235, h
    day = [look.of_the_day(m / 60) for m in range(0, 1440, 5)]
    assert all(hue(c)[1] > 0.55 and hue(c)[2] > 0.75 for c in day)
    steps = [max(abs(int(a[i:i + 2], 16) - int(b[i:i + 2], 16)) for i in (1, 3, 5)) for a, b in zip(day, day[1:] + day[:1])]
    assert max(steps) <= 34                                    # it glides: no jump in five minutes, not at midnight either
    assert look.of_the_day(24) == look.of_the_day(0)


@pytest.mark.parametrize("text, mood", [
    ("Congratulations, that's great news!", "happy"), ("जन्मदिन मुबारक हो!", "happy"), ("India won by six wickets.", "happy"), ("Shabash, bahut badhiya!", "happy"),
    ("I'm sorry, I couldn't find that file.", "sorry"), ("माफ़ करना, फ़ाइल नहीं मिली।", "sorry"), ("Unfortunately that didn’t work.", "sorry"),
    ("Be careful, this mail looks like a scam.", "warning"), ("सावधान, यह मेल धोखा हो सकता है।", "warning"), ("Your battery is running low.", "warning"),
    ("Good night, sleep well.", "caring"), ("Tension mat lo, apna khayal rakhna.", "caring"), ("Why did the scarecrow win? He was outstanding in his field. Haha!", "funny"),
    ("Did you know octopuses have three hearts?", "curious"),
    ("It's 27 degrees and clear in Pune.", "calm"), ("Opening Spotify.", "calm"), ("No problem, the volume is at 30.", "calm"), ("The Great Wall of China is 21,000 km long.", "calm"),
    ("कल पुणे में हल्की बारिश हो सकती है।", "calm"), ("It's not dangerous.", "calm"), ("", "calm")])
def test_the_mood_of_an_answer(text, mood):
    assert look.mood_of(text) == mood


def test_a_long_answer_costs_no_time():
    began = time.perf_counter()
    look.mood_of("the weather is great and nothing went wrong " * 400)
    assert time.perf_counter() - began < 0.1


# --- by voice -----------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("text, args", [
    ("change your colour to blue", {"colour": "blue"}), ("turn your color to purple", {"colour": "violet"}), ("make the pet pink", {"colour": "pink"}), ("अपना रंग नीला करो", {"colour": "blue"}),
    ("laal ho jao", {"colour": "red"}), ("change your colour with the time of day", {"follow": "day"}), ("change your color as per your mood", {"follow": "mood"})])
def test_by_voice(ctx, text, args):
    assert [(c.name, c.args) for c in intents.match(text, ctx)] == [("jarvis_colour", args)]


async def test_the_command_is_kept(world, ctx, cfg, tmp_path):  # noqa: F811
    ctx.settings = Settings(cfg, tmp_path / "settings.json")
    assert ctx.settings.public()["colour"] == look.GOLD and ctx.settings.public()["colour_follows"] == "one"
    await world.say("change your colour with the time of day")
    assert cfg.get("look.follow") == "day"
    assert await world.say("turn blue") == ["How do I look?"]
    assert (cfg.get("look.colour"), cfg.get("look.follow")) == ("#2E7BFF", "one") and world.asked == [] and world.brain.requests == []
    for key, value in (("look.colour", "banana"), ("look.follow", "the moon")):
        with pytest.raises(ValueError):
            ctx.settings.change(key, value)
    assert cfg.get("look.colour") == "#2E7BFF"


# --- in the app and the pet ----------------------------------------------------------------------------------------------------

@pytest.fixture
def bridge():
    pytest.importorskip("PySide6.QtQuick")
    from PySide6.QtCore import QCoreApplication

    from ui.app.bridge import Bridge
    from ui.app.demo import snapshot

    _ = QCoreApplication.instance() or QCoreApplication([])
    b = Bridge(demo=True)
    b.receive(snapshot(state="idle"))
    yield b
    b.deleteLater()


def says(bridge, text, who="jarvis"):
    bridge.receive({"type": "chat", "item": {"id": "x", "who": who, "text": text, "at": time.time(), "meta": ""}})
    return bridge.tint.name().upper()


def test_one_colour_stays_whatever_it_says(bridge):
    bridge.setSetting("look.colour", "#2E7BFF")
    assert says(bridge, "Congratulations!") == "#2E7BFF"
    bridge.tryColour("#FF3A30")
    assert bridge.tint.name().upper() == "#FF3A30"


def test_its_mood_shows_until_you_talk_or_it_has_passed(bridge):
    bridge.setSetting("look.follow", "mood")
    assert says(bridge, "It's 27 degrees.") == look.GOLD
    assert says(bridge, "Congratulations, well done!") == look.MOODS["happy"][1] and bridge.feeling == "happy"
    assert says(bridge, "What about tomorrow?", "you") == look.GOLD
    assert says(bridge, "I'm sorry, I couldn't find it.") == look.MOODS["sorry"][1] and bridge._calm_down.isActive()
    bridge._calm_down.timeout.emit()
    assert bridge.tint.name().upper() == look.GOLD and bridge.feeling == "calm"


def test_the_time_of_day_moves_it(bridge, monkeypatch):
    import ui.app.bridge as module

    class Clock(module.datetime):
        at = 8

        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 20, cls.at, 0)
    monkeypatch.setattr(module, "datetime", Clock)
    bridge.setSetting("look.follow", "day")
    assert bridge.tint.name().upper() == look.of_the_day(8)
    Clock.at = 23
    bridge._daylight.timeout.emit()
    assert bridge.tint.name().upper() == look.of_the_day(23)


# --- the sphere -----------------------------------------------------------------------------------------------------------------

GOLD = (255, 150, 30)


def alpha(pixels):
    return (pixels >> 24).astype(int)


def test_turning_is_really_in_space():
    m = turn((0, 1, 0), 90)
    assert np.allclose(m @ np.array([1, 0, 0]), [0, 0, -1], atol=1e-6) and np.allclose(m @ m.T, np.eye(3), atol=1e-6)


def test_it_moves_glows_and_stays_inside_its_picture():
    h = Hologram(200)
    h.step(0.1)
    first = h.picture(colours(GOLD))[0].copy()
    h.step(0.5)
    second = h.picture(colours(GOLD))[0].copy()
    assert first.shape == (200, 200) and (first != second).mean() > 0.2
    for a in (alpha(first), alpha(second)):
        assert a[100, 100] > 240 and a[90:110, 40:160].mean() > 60
        assert max(a[0].max(), a[-1].max(), a[:, 0].max(), a[:, -1].max()) <= 25      # nothing is cut off at the edge


def test_the_rings_revolve_and_can_have_a_colour_of_their_own():
    h = Hologram(200)
    widths = set()
    for _ in range(6):
        h.step(0.9)
        body, rings = h.picture(colours(GOLD), colours((57, 208, 255)))
        a = alpha(rings) > 90
        widths.add((int(a.any(0).sum()), int(a[100].sum())))
        blue, red = (rings & 255)[a].mean(), (rings >> 16 & 255)[a].mean()
        assert blue > red and ((body >> 16 & 255)[alpha(body) > 90]).mean() > (body & 255)[alpha(body) > 90].mean()
    assert len(widths) == 6                                  # a ring that only spun in the plane would always look the same


def test_the_back_is_dimmer_than_the_front():
    h = Hologram(200)
    h.picture(colours(GOLD))
    z, share = h._p[2], h._b / h._bright
    still = slice(0, h._edge)
    assert share[still][z[still] > 0.5].mean() > 2.5 * share[still][z[still] < -0.5].mean()


def test_it_looks_where_you_point_and_reacts_to_the_voice():
    h = Hologram(200)
    left = alpha(h.picture(colours(GOLD), gaze=(-1, 0))[0])[100]
    right = alpha(h.picture(colours(GOLD), gaze=(1, 0))[0])[100]
    assert left[70:100].sum() > right[70:100].sum() and right[100:130].sum() > left[100:130].sum()
    quiet = alpha(h.picture(colours(GOLD), level=0.0)[0]).sum()
    assert alpha(h.picture(colours(GOLD), level=1.0)[0]).sum() > quiet * 1.1


@pytest.mark.parametrize("rgb", [GOLD, (46, 123, 255), (201, 218, 242), (0, 0, 0), (255, 255, 255)])
def test_colours_are_valid_see_through_pixels(rgb):
    for pixels in (colours(rgb), glass(64, rgb)):
        a = pixels >> 24
        assert all(((pixels >> shift & 255) <= a + 1).all() for shift in (0, 8, 16))     # multiplied with the transparency, as Qt wants it
    palette = colours(rgb)
    assert palette[0] == 0 and (palette[-1] >> 24) > 250 and (np.diff((palette >> 24).astype(int)) >= 0).all()


def test_a_new_size_keeps_the_pose():
    small, big = Hologram(100), Hologram(160)
    small.step(3.3)
    big.take_pose(small)
    assert big._angle == small._angle and big.run == small.run and big.clock == small.clock
