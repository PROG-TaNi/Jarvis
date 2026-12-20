"""The camera features: hand gestures, presence, looking away, and the camera thread. With made-up hands, a pretend
camera and a pretend clock, so no test ever switches the real camera on."""
import math
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

from tests.fake_hand import VIEWS, hand as a_hand, movement
from tools import win
from vision import camera as camera_module
from vision import eyes as eyes_module
from vision.camera import WHY, NoPicture, brightness, too_dark
from vision.eyes import Eyes
from vision.faces import Face, KnownFace, Learner
from vision.hands import Gestures, Pointer, Steady
from vision.presence import LookAway, Presence, Sight

# --- hands ---------------------------------------------------------------------------------------------------------


def test_pointing_moves_mirrored_and_covers_the_whole_screen():
    g = Gestures()
    middle = g.feed(a_hand("point", 0.5, 0.36), 0.0)
    assert middle.point == pytest.approx((0.5, 0.5), abs=0.02) and not middle.click and not middle.stop
    assert Gestures().feed(a_hand("point", 0.2, 0.12), 0.0).point == pytest.approx((1, 0), abs=0.02)     # your right is the screen's right
    assert Gestures().feed(a_hand("point", 0.8, 0.60), 0.0).point == pytest.approx((0, 1), abs=0.02)
    assert Gestures().feed(a_hand("point", 0.95, 0.95), 0.0).point == pytest.approx((0, 1), abs=0.001)   # beyond the edge
    assert g.feed(None, 0.1).point is None


def recognised(pose: str) -> dict:
    """How often each gesture is seen in a pose, over 150 viewpoints of either side of the hand, with the jitter of a real tracker."""
    rng, count, views = np.random.default_rng(0), {"point": 0, "click": 0, "stop": 0}, [(v, back) for v in VIEWS for back in (False, True)]
    for view, back in views:
        g, seen = Gestures(), set()
        g.feed(a_hand("point", rng=rng), 0.0)
        for n in range(1, 10):
            gesture = g.feed(a_hand(pose, 0.5, 0.4, *view, back=back, rng=rng), n / 10)
            seen |= {name for name in count if getattr(gesture, name)} - ({"point"} if gesture.click else set())
            if gesture.stop:
                break
        for name in seen:
            count[name] += 1
    return {name: n / len(views) for name, n in count.items()}


@pytest.mark.parametrize("pose, gesture", [
    ("point", "point"), ("point, thumb out", "point"), ("point, relaxed", "point"), ("pinch", "click"), ("pinch, OK sign", "click"), ("palm", "stop"), ("palm, fingers together", "stop"),
    ("fist", None), ("relaxed", None)])
def test_gestures_are_recognised_from_every_side(pose, gesture):
    seen = recognised(pose)
    for name, rate in seen.items():
        assert rate >= 0.95 if name == gesture else rate <= 0.04, (pose, seen)


def test_a_pinch_clicks_once_and_takes_two_pictures():
    g = Gestures()
    g.feed(a_hand("point"), 0.0)
    clicks = [g.feed(a_hand("pinch"), 0.1 + n / 15) for n in range(5)]
    assert [c.click for c in clicks] == [False, True, False, False, False] and all(c.point is None for c in clicks if not c.click)
    assert [c.sign for c in clicks] == [""] + ["pinch"] * 4                # one odd picture is not enough for a click
    assert not g.feed(a_hand("point"), 0.6).click
    assert [g.feed(a_hand("pinch"), at).click for at in (0.7, 0.77, 0.84)] == [False, True, False]


def clicks_during(start: str, end: str, tries: int = 60) -> list[int]:
    rng, counts = np.random.default_rng(3), []
    for _ in range(tries):
        g = Gestures()
        counts.append(sum(g.feed(points, at).click for at, points in movement(rng, start, end)))
    return counts


@pytest.mark.parametrize("start, end", [("point, relaxed", "pinch"), ("point", "pinch"), ("point, thumb out", "pinch, OK sign")])
def test_pinching_clicks_exactly_once(start, end):
    counts = clicks_during(start, end)
    assert counts.count(1) >= 0.93 * len(counts), counts


@pytest.mark.parametrize("start, end", [("point", "fist"), ("point, relaxed", "fist"), ("point, thumb out", "fist"), ("point, relaxed", "relaxed"), ("point, relaxed", "palm"),
                                        ("point, relaxed", "point, thumb out")])
def test_resting_or_opening_the_hand_does_not_click(start, end):
    counts = clicks_during(start, end)
    assert sum(c > 0 for c in counts) <= 0.07 * len(counts), counts


@pytest.mark.parametrize("seconds", [0.15, 0.3, 0.5])
def test_the_click_lands_where_you_pointed_although_the_finger_moves(seconds):
    """The hand stays put and only the fingers close. The tip of the index finger is dragged along, but the click isn't."""
    rng, misses, drags = np.random.default_rng(2), [], []
    for n in range(40):
        g, at = Gestures(), 0.0
        wrist = rng.uniform(0.42, 0.58), rng.uniform(0.45, 0.6)
        for _ in range(12):
            at += 1 / 15
            aimed = g.feed(a_hand("point, relaxed", anchor=wrist, rng=rng), at).point
        part = 0.0
        while not (gesture := g.feed(a_hand("point, relaxed", anchor=wrist, towards="pinch", part=min(part, 1), rng=rng), at)).click:
            at, part = at + 1 / 15, part + 1 / 15 / seconds
            assert part < 3
        misses.append(math.dist(np.array(gesture.point) * (1920, 1080), np.array(aimed) * (1920, 1080)))
        tip, before = (a_hand("point, relaxed", anchor=wrist, towards=t, part=1)[8] for t in ("pinch", "point, relaxed"))
        drags.append(math.hypot((tip[0] - before[0]) / 0.6 * 1920, (tip[1] - before[1]) / 0.48 * 1080))
    assert np.median(drags) > 150 and np.median(misses) < 25 and np.percentile(misses, 90) < 50, (np.median(drags), np.median(misses), np.percentile(misses, 90))


def test_a_hand_that_comes_into_view_already_closed_clicks_nothing():
    g = Gestures()
    assert not any(g.feed(a_hand("pinch"), n / 10).click for n in range(10))


def test_an_open_palm_stops_but_not_at_once_and_not_just_after_raising_the_hand():
    def seconds_until_stop(g: Gestures, at: float) -> float:
        return next(t / 10 for t in range(100) if g.feed(a_hand("palm"), at + t / 10).stop)
    used = Gestures()
    used.feed(a_hand("point"), 0.0)
    assert 0.6 <= seconds_until_stop(used, 1.0) <= 0.8
    assert 2.0 <= seconds_until_stop(Gestures(), 1.0) <= 2.2          # the first thing it sees is your raised hand


def test_the_pointer_is_calm_when_still_and_quick_when_moving():
    rng, still, moving = np.random.default_rng(1), Steady(), Steady()
    shaky = np.array([still.feed(np.array([0.5, 0.5]) + rng.normal(0, 0.004, 2), n / 15) for n in range(60)])
    assert shaky[15:].std() < 0.0025
    for n in range(8):
        last = moving.feed(np.array([0.1 * n, 0.5]), n / 15)
    assert last[0] > 0.62   # at most a tenth of the screen behind a fast finger


@pytest.fixture
def pointer(pc):
    p = Pointer()
    p.STEP_S = 0.001
    p.start()
    yield p
    p.close()
    p.join(2)
    assert not p.is_alive()


def until(condition, seconds=3.0):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.002)
    assert condition()


def test_the_pointer_glides_there(pointer, pc):
    pointer.to(1.0, 1.0)
    until(lambda: pc.pointer == (1916, 1076))   # never the very corner: that's the emergency stop
    pointer.click(0.5, 0.5)
    until(lambda: pc.did == ["click left 1"])
    assert pc.pointer == (960, 540)


def test_two_quick_pinches_are_a_double_click(pointer, pc):
    """Windows wants both clicks in the same place, and a hand is never that still."""
    spots = []
    for x, y in ((0.5, 0.5), (0.51, 0.51), (0.7, 0.5)):
        pointer.click(x, y)
        until(lambda: len(pc.did) == len(spots) + 1)
        spots.append(pc.pointer)
    assert spots[0] == spots[1] != spots[2]


def test_the_real_mouse_wins(pointer, pc):
    pointer.to(0.0, 0.0)
    until(lambda: pc.pointer == (3, 3))
    pc.pointer = 900, 500   # you moved it
    pointer.to(1.0, 0.0)
    time.sleep(0.1)
    pointer.click(0.5, 0.5)
    time.sleep(0.1)
    assert pc.pointer == (900, 500) and pc.did == []


def test_the_kill_switch_stops_the_pointer(pointer, pc):
    pointer.to(1.0, 0.0)
    until(lambda: pc.pointer != (500, 400))
    win.halt.set()
    until(lambda: pointer.stopped_by is not None)
    at = pc.pointer
    pointer.to(0.0, 0.0)
    pointer.click(0.5, 0.5)
    time.sleep(0.05)
    assert pc.pointer == at and pc.did == []


# --- are you there? --------------------------------------------------------------------------------------------------

class Day:
    """Plays a timeline: who sits there, and when something is touched. Notes when the camera was needed, and all events."""

    def __init__(self, limit=60.0, lock=True, greet=False):
        self.p = Presence(0.0, limit)
        self.p.lock, self.p.greet = lock, greet
        self.t, self.touched, self.there, self.locked = 0.0, 0.0, Sight.YOU, False
        self.events, self.looked = [], 0.0

    def pass_time(self, seconds, touching=False):
        end = self.t + seconds
        while self.t < end:
            if touching:
                self.touched = self.t
            plan = self.p.step(self.t, self.t - self.touched, self.locked)
            if plan.look:
                self._note(plan)
                self.looked += 0.5
                sight = Sight.SOMEONE if self.there is Sight.YOU and not plan.who else self.there
                plan = self.p.step(self.t, self.t - self.touched, self.locked, sight)
            self._note(plan)
            self.t += min(max(plan.wait_s, 0.1), 5 if touching else 60)
        return self

    def _note(self, plan):
        if plan.event:
            self.events.append((plan.event, round(self.t)))
            self.locked |= plan.event == "left"


def test_no_camera_while_you_type():
    day = Day().pass_time(3600, touching=True)
    assert day.looked == 0 and day.events == []


def test_reading_without_touching_anything_needs_only_glances():
    day = Day().pass_time(3600)
    assert day.events == [] and day.looked < 60   # under a minute of camera per hour


def test_it_warns_and_then_locks_when_you_have_left():
    day = Day().pass_time(120, touching=True)
    day.there = Sight.NOBODY
    day.pass_time(90)
    (warned, when), (left, then) = day.events
    last_touch = day.touched
    assert (warned, left) == ("leaving", "left")
    assert 6 <= then - when <= 10 and 59 <= then - last_touch <= 63


def test_touching_something_after_the_warning_keeps_it_open():
    day = Day().pass_time(60, touching=True)
    day.there = Sight.NOBODY
    while not day.events:
        day.pass_time(1)
    day.pass_time(5, touching=True)
    assert [e for e, _ in day.events] == ["leaving"]


@pytest.mark.parametrize("sight", [Sight.UNCLEAR, Sight.SOMEONE])
def test_it_never_locks_when_it_cannot_tell_or_someone_is_there(sight):
    day = Day().pass_time(60, touching=True)
    day.there = sight
    assert day.pass_time(3600).events == []


def test_without_the_lock_feature_leaving_is_only_remembered():
    day = Day(lock=False, greet=True).pass_time(60, touching=True)
    day.there = Sight.NOBODY
    day.pass_time(300)
    assert day.events == [("back", 0)] and not day.p.here


def test_a_long_limit_and_a_short_one_both_work():
    for limit in (20, 600):
        day = Day(limit).pass_time(30, touching=True)
        day.there = Sight.NOBODY
        day.pass_time(limit + 30)
        assert [e for e, _ in day.events] == ["leaving", "left"], limit


def test_it_greets_you_when_you_come_back_but_not_a_stranger_or_after_a_moment():
    day = Day(greet=True).pass_time(30, touching=True)   # sitting down for the first time counts too
    assert [e for e, _ in day.events] == ["back"]
    day.there = Sight.NOBODY
    day.pass_time(300)
    day.there, day.events = Sight.YOU, []
    back = day.t
    day.pass_time(5)
    [(event, at)] = day.events
    assert event == "back" and at - back <= 3

    day.there = Sight.NOBODY
    day.pass_time(400)
    day.there, day.events = Sight.SOMEONE, []
    day.pass_time(60, touching=True)
    assert day.events == [] and day.p.here      # someone else: no greeting, but somebody is there

    day = Day(greet=True).pass_time(30, touching=True)
    day.there, day.events, day.p.limit_s = Sight.NOBODY, [], 20
    day.pass_time(60)
    day.there = Sight.YOU
    day.pass_time(10, touching=True)
    assert [e for e, _ in day.events] == ["leaving", "left"]   # gone for a minute: no "welcome back"


def test_the_camera_stops_looking_for_you_after_a_while_and_a_touch_wakes_it():
    day = Day(greet=True).pass_time(30, touching=True)
    day.there = Sight.NOBODY
    day.pass_time(1200)
    looked = day.looked
    day.pass_time(3600)
    assert day.looked == looked             # an hour without you: no camera at all
    day.there, day.events = Sight.YOU, []
    day.pass_time(6, touching=True)
    assert [e for e, _ in day.events] == ["back"]


def test_after_the_laptop_slept_it_counts_as_having_been_away():
    p = Presence(0.0)
    p.greet = True
    p.seen(10)
    assert p.step(12, 0, False).event == "" and p.here
    plan = p.step(5000, 1, False)
    assert plan.look and plan.who
    assert p.step(5001, 2, False, Sight.YOU).event == "back"


def test_looking_away_pauses_and_looking_back_plays():
    l, done = LookAway(), []
    for n, (facing, playing) in enumerate([(True, True)] * 4 + [(False, True)] * 8 + [(False, False)] * 6 + [(True, False)] * 6):
        if order := l.step(n / 2, facing, playing):
            done.append((order, n))
    assert done == [("pause", 10), ("play", 20)]


def test_a_glance_aside_or_a_dark_room_pauses_nothing_and_your_own_pause_stays():
    l = LookAway()
    assert not any(l.step(n / 2, n % 5 != 0, True) for n in range(60))
    assert not any(LookAway().step(n / 2, None, True) for n in range(60))
    assert not any(LookAway().step(n / 2, n > 20, False) for n in range(60))   # you paused it: looking back doesn't start it


def test_it_forgets_about_the_pause_when_you_stay_away():
    l = LookAway()
    assert [o for n in range(20) if (o := l.step(n / 2, False, n < 7))] == ["pause"]
    assert l.step(400, False, False) == "" and not l.paused


# --- the camera thread --------------------------------------------------------------------------------------------------

LIGHT = np.random.default_rng(3).integers(90, 200, (480, 640, 3), np.uint8)
BLACK = np.full((480, 640, 3), 14, np.uint8)
YOU, STRANGER = np.eye(128, dtype=np.float32)[0], np.eye(128, dtype=np.float32)[1]


class FakeCamera:
    """Shows `scene`: what is there (a list of people), in the light or not. Counts how long it was on."""

    def __init__(self):
        self.size, self.people, self.picture, self.fails, self.opened = None, [], LIGHT, "", []

    is_open = property(lambda self: self.size is not None)

    def open(self, size):
        if self.fails:
            raise NoPicture(self.fails)
        if self.size != size:
            self.size = size
            self.opened.append(size)

    def read(self):
        if self.fails:
            self.close()
            raise NoPicture(self.fails)
        return self.picture

    def close(self):
        self.size = None

    def photo(self, size, on_open=lambda: None):
        self.open(size)
        on_open()
        if too_dark(self.picture) == "black":
            raise NoPicture("black")
        return self.picture


class Clock:
    t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def eyes(cfg, tmp_path, monkeypatch, pc):
    """Eyes with a pretend camera. `eyes.go(seconds)` lets pretend time pass, without a thread."""
    clock, camera = Clock(), FakeCamera()

    def face(person, n=0):
        return Face(200 + 60 * n, 100, 160 - 70 * n, 200 - 90 * n, 0.95, {"away": 0.6}.get(person, 0.0), np.zeros(15, np.float32))
    e = Eyes(cfg, data=tmp_path, camera=camera, clock=clock, busy=lambda: camera.others, tracker=lambda: e.tracker)
    camera.others = False
    e.began = []
    monkeypatch.setattr(e, "begin", lambda: e.began.append(1))
    monkeypatch.setattr(e._faces, "find", lambda picture: [] if picture is BLACK else [face(p, n) for n, p in enumerate(camera.people)])
    monkeypatch.setattr(e.known, "signature", lambda picture, f: YOU if camera.people[round((f.left - 200) / 60)] in ("you", "away") else STRANGER)
    # Only for vision/eyes.py: in the whole time module, waiting for a real thread would make the pretend time fly.
    monkeypatch.setattr(eyes_module, "time", SimpleNamespace(sleep=lambda s: setattr(clock, "t", clock.t + s), monotonic=time.monotonic))
    e.heard, e.on_s, e.cam, e.clock = [], 0.0, camera, clock
    e.listeners.append(lambda event, data: e.heard.append((event, data)) if event not in ("status", "frame") else None)
    e.frames, e.states = [], []
    e.listeners.append(lambda event, data: e.frames.append(data) if event == "frame" else e.states.append(data["status"]) if event == "status" else None)

    class Tracker:
        hand, closed = None, False

        def find(self, picture, at):
            return self.hand

        def close(self):
            self.closed = True
    e.tracker = Tracker()

    def go(seconds):
        end = clock.t + seconds
        while clock.t < end:
            try:
                wait = e._round()
            except NoPicture as problem:
                wait = e._trouble(problem.why)
            e._changed()
            step = min(end - clock.t if wait is None else max(wait, 0.01), end - clock.t + 1e-6)
            e.on_s += step if camera.is_open else 0
            pc.idle += step
            clock.t += step
        return [name for name, _ in e.heard]
    e.go = go
    yield e
    e._let_go()


def learn_you(eyes):
    eyes.known.learn([YOU] * 5)
    eyes._apply_presence()


def test_everything_is_off_to_begin_with(eyes):
    assert eyes.status["on"] is False and not any(eyes.status[f] for f in ("greet", "lock", "pause", "hands"))
    assert eyes._round() is None and eyes.cam.opened == []   # it sleeps until something changes


def test_the_thread_only_starts_when_it_is_needed(cfg, tmp_path, pc):
    e = Eyes(cfg, data=tmp_path, camera=FakeCamera())
    e.begin()
    assert not e.is_alive()
    starters = [threading.Thread(target=e.begin) for _ in range(5)]
    picture = e.photo()
    for s in starters:   # several at once: only one of them may start it
        s.start()
    assert picture.result(5) is LIGHT and e.is_alive()
    e.close()
    assert not e.is_alive() and not e.camera.is_open


def test_a_photo_is_large_and_the_camera_goes_off_right_after(eyes):
    answer = eyes.photo()
    eyes.go(0.1)
    assert answer.result(0) is LIGHT and eyes.cam.opened == [(1280, 720)] and not eyes.cam.is_open
    assert [s["why"] for s in eyes.states if s["on"]] == ["photo"]   # the app was told that the camera was on, and why


def test_a_closed_cover_is_named(eyes):
    eyes.cam.picture = BLACK
    answer = eyes.photo()
    eyes.go(0.1)
    with pytest.raises(NoPicture) as e:
        answer.result(0)
    assert e.value.why == "black" and "cover" in e.value.words[0]
    assert eyes.status["problem_text"] == "The camera only shows black. Is its little cover closed?"
    assert eyes.heard == []   # you asked, so you get the answer; there's no notification on top


@pytest.mark.parametrize("people, known, result", [
    ([], True, (0, False, True)), (["you"], True, (1, True, True)), (["stranger"], True, (1, False, True)),
    (["stranger", "you"], True, (2, True, True)), (["you"], False, (1, False, False))])
def test_who_is_there(eyes, people, known, result):
    if known:
        learn_you(eyes)
    eyes.cam.people = people
    answer = eyes.who()
    eyes.go(0.1)
    who = answer.result(0)
    assert (who.people, who.you, who.known) == result and not eyes.cam.is_open


def test_who_is_there_behind_a_closed_cover(eyes):
    eyes.cam.picture = BLACK
    answer, start = eyes.who(), eyes.clock.t
    eyes.go(0.1)
    with pytest.raises(NoPicture):
        answer.result(0)
    assert eyes.heard == [] and eyes.clock.t - start < 1.6   # no notification on top of the answer, and no long wait for it


def test_locking_when_you_leave(eyes, pc):
    eyes.set("lock", True)
    eyes.cam.people = ["you"]
    eyes.go(1200)
    assert eyes.heard == [] and eyes.on_s < 30     # you were reading: 20 minutes with under half a minute of camera
    eyes.cam.people = []
    assert eyes.go(130) == ["leaving", "left"]
    assert not eyes.cam.is_open


def test_a_video_call_never_locks_the_laptop(eyes):
    """The camera can't be used then, and that mustn't look as if nobody were there."""
    eyes.set("lock", True)
    eyes.cam.others = True
    eyes.go(3600)
    assert [e for e in eyes.heard if e[0] != "problem"] == [] and eyes.cam.opened == []
    eyes.cam.others, eyes.cam.fails = False, "busy"
    eyes.go(3600)
    assert "left" not in [name for name, _ in eyes.heard]


def test_a_closed_cover_never_locks_the_laptop_and_is_reported_once(eyes):
    eyes.set("lock", True)
    eyes.cam.picture = BLACK
    eyes.go(3600)
    assert eyes.heard == [("problem", {"why": "black"})]


def test_greeting_needs_to_know_your_face(eyes, pc):
    eyes.set("greet", True)
    eyes.cam.people = ["you"]
    assert eyes.go(60) == [] and eyes.cam.opened == []
    learn_you(eyes)
    pc.idle = 0
    assert eyes.go(10) == ["back"] and not eyes.cam.is_open


def test_a_face_learned_by_the_script_is_noticed(eyes, pc, tmp_path):
    eyes.set("greet", True)
    eyes.cam.people = ["you"]
    assert eyes.go(20) == []
    KnownFace(eyes.known._model, tmp_path / "face.bin").learn([YOU] * 5)   # another program
    pc.idle = 0
    assert eyes.go(10) == ["back"] and eyes.status["face_known"]
    KnownFace(eyes.known._model, tmp_path / "face.bin").forget()
    eyes.go(30)
    assert not eyes.status["face_known"]


def test_pausing_when_you_look_away(eyes):
    eyes.set("pause", True)
    eyes.cam.people = ["you"]
    eyes.go(60)
    assert eyes.cam.opened == []      # nothing is playing, so there's nothing to look for
    eyes.playing = True
    eyes.go(30)
    assert eyes.heard == [] and eyes.cam.opened == [(320, 240)]
    eyes.cam.people = ["away"]
    assert eyes.go(5) == ["pause"]
    eyes.cam.people = ["you"]
    assert eyes.go(5) == ["pause", "play"]
    eyes.playing = False
    eyes.go(5)
    assert not eyes.cam.is_open


def test_hand_control_moves_clicks_and_ends_with_a_palm(eyes, pc):
    eyes.set("hands", True)
    eyes.go(0.5)
    assert eyes.status["hands_ready"] and [n for n, _ in eyes.heard] == ["hands_on"]
    pointer = eyes._hands[2]
    eyes.tracker.hand = a_hand("point", 0.2, 0.6)
    eyes.go(0.3)
    until(lambda: pc.pointer == (1916, 1076))
    eyes.tracker.hand = a_hand("pinch", 0.2, 0.6)
    eyes.go(0.3)
    until(lambda: pc.did == ["click left 1"])
    eyes.tracker.hand = a_hand("palm")
    eyes.go(1.5)
    assert eyes.heard[-1] == ("hands_off", {"why": "palm"}) and eyes.tracker.closed and not eyes.is_on("hands")
    eyes.go(0.1)
    assert not eyes.cam.is_open
    pointer.join(2)
    assert not pointer.is_alive()


def test_hand_control_ends_by_itself_without_a_hand_or_behind_the_lock_screen(eyes, pc):
    eyes.set("hands", True)
    assert eyes.go(80) == ["hands_on"]
    assert eyes.go(20)[-1] == "hands_off" and eyes.heard[-1][1] == {"why": "no hand"}
    eyes.set("hands", True)
    eyes.go(1)
    pc.locked = True
    eyes.go(1)
    assert eyes.heard[-1] == ("hands_off", {"why": "locked"})


def test_hand_control_with_a_closed_cover_says_so(eyes):
    eyes.cam.picture = BLACK
    eyes.set("hands", True)
    eyes.go(1)
    assert not eyes.is_on("hands") and eyes.status["problem"] == "black" and eyes.tracker.closed


def test_the_kill_switch_ends_hand_control_and_the_preview_at_once(eyes, pc):
    eyes.set("hands", True)
    eyes.preview(True)
    eyes.go(1)
    eyes.stop()
    assert eyes.heard[-1] == ("hands_off", {"why": "stopped"}) and eyes._hands[2]._over
    eyes.go(0.1)
    assert not eyes.cam.is_open and not eyes.status["hands_ready"]


def test_a_session_of_hand_control_is_not_an_absence(eyes, pc):
    learn_you(eyes)
    eyes.set("greet", True)
    eyes.set("lock", True)
    eyes.cam.people = ["you"]
    pc.idle = 0
    eyes.go(10)
    eyes.heard.clear()
    eyes.set("hands", True)
    for _ in range(40):
        eyes.tracker.hand = a_hand("point")
        eyes.go(10)
    eyes.set("hands", False)
    eyes.go(30)
    assert [n for n, _ in eyes.heard] == ["hands_on"]   # no "left" and no "welcome back"


def test_the_preview_shows_names_and_ends_by_itself(eyes):
    learn_you(eyes)
    eyes.cam.people = ["you", "stranger"]
    eyes.preview(True)
    eyes.go(2)
    frame = eyes.frames[-1]
    assert [f["you"] for f in frame["faces"]] == [True, False] and frame["jpeg"][:2] == b"\xff\xd8" and 15 <= len(eyes.frames) <= 25
    assert 0 < frame["faces"][0]["x"] < 1 and frame["hand"] == []
    eyes.go(200)
    assert not eyes.cam.is_open and not eyes.status["preview"]


def test_learning_a_face_needs_several_angles(eyes, monkeypatch, tmp_path):
    turns = iter([0.0] * 12 + [0.15] * 4 + [0.3] * 4 + [-0.2] * 8)
    monkeypatch.setattr(eyes._faces, "find", lambda picture: [Face(200, 80, 200, 260, 0.95, next(turns, -0.35), np.zeros(15, np.float32))])
    monkeypatch.setattr(eyes.known, "signature", lambda picture, f: YOU)
    eyes.set("greet", True)
    said = []
    answer = eyes.learn(lambda done, hint: said.append((done, hint)))
    eyes.go(0.1)
    assert answer.result(0) == 10 and said[-1][0] == 1.0 and any("turn your head" in hint for _, hint in said)
    assert eyes.known.known and eyes._presence.greet and eyes.status["learning"] == -1 and not eyes.cam.is_open
    saved = (tmp_path / "face.bin").read_bytes()
    assert b"samples" not in saved                      # encrypted
    assert KnownFace(eyes.known._model, tmp_path / "face.bin").likeness(YOU) == pytest.approx(1)
    assert eyes.forget() and not (tmp_path / "face.bin").exists() and not eyes._presence.greet


def test_learning_gives_up_without_a_face_and_can_be_stopped(eyes):
    answer = eyes.learn()
    eyes.go(0.1)
    assert answer.result(0) == 0 and not eyes.known.known
    answer = eyes.learn(lambda done, hint: eyes.stop())
    eyes.go(0.1)
    with pytest.raises(NoPicture) as e:
        answer.result(0)
    assert e.value.why == "stopped" and eyes.status["problem"] == ""


def test_a_second_person_or_a_far_away_face_is_not_learned(cfg, tmp_path):
    known = KnownFace(cfg.file("camera.face_recogniser"), tmp_path / "f.bin")
    known.signature = lambda picture, face: YOU
    faces = []
    learner = Learner(type("F", (), {"find": lambda self, p: faces})(), known)

    def face(width, height=200):
        return Face(0, 0, width, height, 0.95, 0.0, np.zeros(15, np.float32))
    for faces[:], hint in (([], "can't see a face"), ([face(200), face(150)], "more than one person"), ([face(40, 45)], "closer")):
        assert not learner.feed(LIGHT) and hint in learner.hint
    faces[:] = [face(200)]
    assert learner.feed(LIGHT) and learner.hint == ""


def test_a_crash_in_the_thread_does_not_end_it(cfg, tmp_path, pc, monkeypatch):
    e = Eyes(cfg, data=tmp_path, camera=FakeCamera())
    monkeypatch.setattr(e.camera, "photo", lambda size, on_open=None: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        e.photo().result(5)
    monkeypatch.setattr(e.camera, "photo", lambda size, on_open=None: LIGHT)
    assert e.photo().result(5) is LIGHT
    e.close()


# --- light --------------------------------------------------------------------------------------------------------------------

def test_black_dark_and_fine():
    rng = np.random.default_rng(5)
    cover = np.clip(rng.normal(15.5, 1, (240, 320, 3)), 0, 255).astype(np.uint8)       # what this laptop's camera sends with its cover closed
    dim_room = np.clip(np.linspace(5, 60, 320)[None, :, None] + rng.normal(0, 3, (240, 320, 3)), 0, 255).astype(np.uint8)
    assert (too_dark(cover), too_dark(dim_room), too_dark(LIGHT)) == ("black", "dark", "")
    assert brightness(cover) < 20 < brightness(LIGHT)


def test_every_problem_can_be_said_in_both_languages():
    for why in WHY:
        english, hindi = NoPicture(why).words
        assert english.isascii() and any("ऀ" <= c <= "ॿ" for c in hindi)
    assert math.isfinite(camera_module.brightness(BLACK))
