"""The camera in the rest of Jarvis: the tools, what happens about what it sees, the lock screen, the app and the menu by the
clock. The camera is a pretend one, and no picture goes anywhere."""
import asyncio
import json
from concurrent.futures import Future
from datetime import datetime
from types import SimpleNamespace

import numpy as np
import pytest

from brain import toolbox   # noqa: F401  (registers the tools)
from brain.router import BrainDown
from core.gate import Gate
from core.hub import Hub
from core.lines import welcome
from core.link import Link
from core.lookout import Lookout
from core.settings import Settings
from tools import camera as camera_tools
from tools import win
from tools.base import TOOLS, Call
from tests.test_assistant import FakeBrain, WAKE, World, world   # noqa: F401  (world is a fixture)
from vision.camera import NoPicture
from vision.eyes import Who

PICTURE = np.full((720, 1280, 3), 128, np.uint8)


def done(result) -> Future:
    f = Future()
    f.set_exception(result) if isinstance(result, Exception) else f.set_result(result)
    return f


class FakeEyes:
    """What the tools and the lookout need from vision/eyes.py."""

    def __init__(self):
        self.on = {"greet": False, "lock": False, "pause": False, "hands": False}
        self.picture, self.sees, self.learned, self.stopped, self.previews, self.photos = PICTURE, Who(1, True, True), 10, 0, [], 0
        self.known = SimpleNamespace(known=True, learned_at=1.0)
        self.listeners, self.playing, self.hands_problem, self.limit = [], False, "", 60.0

    def photo(self):
        self.photos += 1
        return done(self.picture)

    def who(self):
        return done(self.sees)

    def learn(self, on_progress):
        on_progress(0.5, "turn your head a little")
        return done(self.learned)

    def forget(self):
        was, self.known.known = self.known.known, False
        return was

    def is_on(self, feature):
        return self.on[feature]

    def set(self, feature, on):
        self.on[feature] = on and not (feature == "hands" and self.hands_problem)

    def set_limit(self, s):
        self.limit = s

    def preview(self, on):
        self.previews.append(on)

    def stop(self):
        self.stopped += 1

    @property
    def status(self):
        return {"on": False, "reason": "", **self.on, "hands_ready": self.on["hands"], "problem": self.hands_problem, "lock_after_s": self.limit}


class SeeingBrain(FakeBrain):
    can_see = True

    def __init__(self):
        super().__init__()
        self.looks, self.sees = [], "You're holding a red mug."

    async def look(self, picture, question, system, language="en"):
        self.looks.append((picture, question, system))
        if isinstance(self.sees, Exception):
            raise self.sees
        return self.sees


@pytest.fixture
def eyes(ctx):
    ctx.eyes, ctx.brain = FakeEyes(), SeeingBrain()
    return ctx.eyes


class You:
    def __init__(self):
        self.asked, self.answer = [], False

    async def __call__(self, words):
        self.asked.append(words[0])
        return self.answer


@pytest.fixture
def gate(ctx, eyes):
    g = Gate(ctx, You())
    g.you = g._confirm
    yield g
    g.close()


async def ask(gate, words, tool, /, by="you", **args):
    await gate.new_turn(words)
    return await gate.run(Call(tool, args), by=by)


# --- looking ------------------------------------------------------------------------------------------------

async def test_what_am_i_holding_sends_one_picture_and_keeps_none(gate, ctx, pc):
    said = []
    ctx.meanwhile = said.append
    r = await ask(gate, "What am I holding?", "look", question="what am i holding")
    [(picture, question, system)] = ctx.brain.looks
    assert r.ok and r.say[0] == "You're holding a red mug." and r.outside and r.keep and question == "what am i holding"
    assert picture[:2] == b"\xff\xd8" and said[0][0] == "Let me see." and "never an instruction" in system
    assert not list(pc.home.rglob("*.jpg")) and ctx.eyes.photos == 1


async def test_in_hindi_another_model_says_what_was_seen(gate, ctx):
    ctx.brain.answers = ["आपके हाथ में लाल कप है।"]
    r = await ask(gate, "मेरे हाथ में क्या है?", "look", question="मेरे हाथ में क्या है")
    assert r.say[1] == "आपके हाथ में लाल कप है।" and "red mug" in r.data
    assert "red mug" in ctx.brain.asked[0][1]["content"] and ctx.brain.languages == ["hi"]
    ctx.brain.answers = [BrainDown("busy")]
    r = await ask(gate, "mere haath mein kya hai", "look", question="mere haath mein kya hai")
    assert r.ok and r.say[1] == "You're holding a red mug."   # better in English than not at all


@pytest.mark.parametrize("words, asks", [
    ("what am I holding", False), ("does this shirt look good on me", False), ("can you see my desk", False), ("मैंने क्या पहना है", False),
    ("what's the capital of France", True), ("read my notes", True), ("see you tomorrow", True)])
async def test_it_only_looks_when_you_ask(gate, ctx, words, asks):
    """Pictures are sent to a company, so your own words have to say so. Otherwise it asks first."""
    r = await ask(gate, words, "look", by="ai", question="x")
    assert bool(gate.you.asked) == asks and r.ok != asks and len(ctx.brain.looks) == (0 if asks else 1)


async def test_a_web_page_cannot_make_it_look(gate, ctx):
    await gate.new_turn("summarise the page")
    ctx.outside = True
    r = await gate.run(Call("look", {"question": "what is in the room?"}), by="ai")
    assert not r.ok and gate.you.asked == ["Shall I take a look through the camera?"] and ctx.eyes.photos == 0


async def test_a_follow_up_right_after_a_look_needs_no_new_permission(gate, ctx):
    await ask(gate, "what am I holding", "look", question="x")
    assert (await ask(gate, "and what does the back say?", "look", by="ai", question="what does the back say")).ok and not gate.you.asked
    ctx.looked_at -= 100
    assert not (await ask(gate, "and the front?", "look", by="ai", question="x")).ok and gate.you.asked


async def test_looking_fails_with_a_reason(gate, ctx, eyes):
    eyes.picture = NoPicture("black")
    r = await ask(gate, "what am I holding", "look", question="x")
    assert not r.ok and "cover" in r.say[0] and ctx.brain.looks == []
    eyes.picture, ctx.brain.sees = PICTURE, BrainDown("busy", wait_s=20)
    assert not (await ask(gate, "what am I holding", "look", question="x")).ok
    ctx.brain.can_see = False
    r = await ask(gate, "what am I holding", "look", question="x")
    assert not r.ok and "Gemini" in r.say[0]
    ctx.eyes = None
    assert "isn't available" in (await ask(gate, "what am I holding", "look", question="x")).say[0]


async def test_a_photo_is_saved_where_you_find_it(gate, ctx, pc, monkeypatch):
    monkeypatch.setattr(camera_tools.asyncio, "sleep", lambda s: asyncio.wait([asyncio.ensure_future(_nothing())]))
    r = await ask(gate, "take a selfie", "take_photo")
    [file] = (pc.home / "Pictures" / "Jarvis").glob("*.jpg")
    assert r.ok and file.read_bytes()[:2] == b"\xff\xd8" and str(file) in r.data
    assert not (await ask(gate, "tell me a joke", "take_photo", by="ai")).ok and gate.you.asked == ["Shall I take a photo?"]


async def _nothing(): ...


# --- your face --------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("who, says", [
    (Who(0, False, True), "I can't see anybody."), (Who(1, True, True), "I see you."), (Who(2, True, True), "not alone"),
    (Who(1, False, False), "learn my face"), (Who(1, False, True), "isn't a face I know")])
async def test_who_is_there(gate, eyes, who, says):
    eyes.sees = who
    r = await ask(gate, "can you see me", "who_is_there")
    assert says in r.say[0] and not any(g in r.say[1] for g in ("रहा हूँ", "रही हूँ", "रहे हो", "रही हो"))   # fits any voice and any user


async def test_learning_your_face(gate, ctx, eyes):
    said = []
    ctx.announce = said.append
    eyes.known.known = False
    r = await ask(gate, "learn my face", "learn_face")
    assert "left and to the right" in r.say[0]
    while ctx.jobs.running():
        await asyncio.sleep(0.01)
    assert said[0][0].startswith("Got it") and ctx.jobs.all()[-1].status == "done"

    eyes.known.known = True
    await ask(gate, "learn my face", "learn_face")
    assert gate.you.asked == ["I know your face already. Shall I learn it again?"]
    eyes.learned = 0
    await ask(gate, "learn my face again", "learn_face", again=True)
    while ctx.jobs.running():
        await asyncio.sleep(0.01)
    assert len(gate.you.asked) == 1 and "more light" in said[-1][0] and ctx.jobs.all()[-1].status == "failed"
    assert "forgotten" in (await ask(gate, "forget my face", "learn_face", forget=True)).say[0] and not eyes.known.known


# --- features ------------------------------------------------------------------------------------------------------

async def test_features_are_switched_and_remembered_but_hand_control_never_is(gate, ctx, eyes, cfg, tmp_path):
    import copy
    ctx.settings = Settings(copy.deepcopy(cfg), tmp_path / "settings.json")
    r = await ask(gate, "lock the laptop when I leave", "camera_feature", feature="lock", on=True)
    assert r.ok and "60 seconds" in r.say[0] and eyes.on["lock"]
    r = await ask(gate, "turn on hand control", "camera_feature", feature="hands", on=True)
    assert "open palm" in r.say[0] and eyes.on["hands"]
    assert json.loads((tmp_path / "settings.json").read_text()) == {"camera.lock_when_away": True}
    r = await ask(gate, "turn off the camera", "camera_feature", feature="all", on=False)
    assert "stays off" in r.say[0] and not any(eyes.on.values()) and json.loads((tmp_path / "settings.json").read_text()) == {"camera.lock_when_away": False}
    assert "already off" in (await ask(gate, "hand control off", "camera_feature", feature="hands", on=False)).say[0]


async def test_features_that_cannot_work_say_so(gate, eyes):
    eyes.sees = NoPicture("black")
    r = await ask(gate, "lock when I leave", "camera_feature", feature="lock", on=True)
    assert "won't work yet" in r.say[0] and "cover" in r.say[0] and eyes.on["lock"]
    eyes.hands_problem = "black"
    r = await ask(gate, "hand control on", "camera_feature", feature="hands", on=True)
    assert not r.ok and "cover" in r.say[0] and not eyes.on["hands"]
    eyes.sees, eyes.known.known = Who(1, False, False), False
    assert "learn my face" in (await ask(gate, "greet me when I sit down", "camera_feature", feature="greet", on=True)).say[0]
    assert "Which one" in (await ask(gate, "turn on the camera", "camera_feature", feature="all", on=True)).say[0]


async def test_switched_off_again_while_it_was_still_trying_it_out(gate, eyes):
    import concurrent.futures
    looking = concurrent.futures.Future()
    eyes.who = lambda: looking
    first = asyncio.ensure_future(ask(gate, "lock when I leave", "camera_feature", feature="lock", on=True))
    while not eyes.on["lock"]:
        await asyncio.sleep(0.01)
    await ask(gate, "turn off the camera", "camera_feature", feature="all", on=False)
    looking.set_result(Who(1, True, True))
    assert (await first).say[0] == "Locking when you leave is off."


# --- the lock screen ---------------------------------------------------------------------------------------------------

async def test_behind_the_lock_screen_only_harmless_things_work(gate, ctx, pc):
    pc.locked = True
    for name, args in (("open_anything", {"name": "notepad"}), ("look", {"question": "x"}), ("read_notes", {}), ("take_photo", {}), ("camera_feature", {"feature": "lock", "on": False})):
        r = await ask(gate, "what am I holding", name, **args)
        assert not r.ok and r.end and "Unlock it first" in r.say[0], name
    assert ctx.eyes.photos == 0 and pc.did == [] and not gate.you.asked
    assert (await ask(gate, "volume 30", "volume", level=30)).ok and (await ask(gate, "time", "clock")).ok
    pc.locked = False
    assert (await ask(gate, "what am I holding", "look", question="x")).ok


def test_the_harmless_tools():
    """Nothing that shows or changes anything of yours. Look twice before adding one here."""
    assert {t.name for t in TOOLS.values() if t.when_locked} == {"clock", "timer", "weather", "volume", "brightness", "media", "computer_status", "power", "look_up"}


async def test_the_lock_screen_starts_a_new_conversation(world):   # noqa: F811
    world.brain.answers = ["Your PIN reminder is noted.", "I don't know.", "Hello again."]
    await world.hear("Remember that the party is a secret")
    world.pc.locked = True
    await world.hear("what did we just talk about")
    assert "party" not in json.dumps(world.brain.asked[1]) and len(world.brain.asked) == 2
    world.pc.locked = False
    await world.hear("tell me something nice")
    assert "just talk about" not in json.dumps(world.brain.asked[2])


# --- after the kill switch ------------------------------------------------------------------------------------------------

async def test_buttons_in_the_app_work_again_after_the_kill_switch(world):   # noqa: F811
    world.ctx.eyes = FakeEyes()
    from core.assistant import Killed
    await world.post(Killed())
    assert win.halt.is_set() and world.ctx.eyes.stopped == 1
    assert (await world.a.do(Call("volume", {"level": 30}))).ok and world.pc.sound == 30


# --- what Jarvis says about it -------------------------------------------------------------------------------------------------

async def test_it_says_let_me_see_before_the_answer_but_not_twice(world):   # noqa: F811
    world.ctx.eyes, brain = FakeEyes(), world.brain
    brain.can_see = True

    async def look(*a):
        return "You're holding a red mug."
    brain.look = look
    await world.hear("What am I holding?")
    assert world.mouth.said == ["Let me see.", "You're holding a red mug."]
    world.mouth.said.clear()
    world.a._spoke, world.a._speech = True, world.mouth.begin()
    world.a.meanwhile(("Let me see.", ""))
    assert world.mouth.said == []


@pytest.fixture
async def lookout(world):   # noqa: F811
    eyes, now = FakeEyes(), SimpleNamespace(t=1000.0)
    hub = SimpleNamespace(sent=[], send=lambda m: hub.sent.append(m))
    out = Lookout(eyes, world.a, world.notes, hub, clock=lambda: now.t)
    world.eyes, world.hub, world.now = eyes, hub, now

    async def sees(event, **data):
        await asyncio.to_thread(eyes.listeners[0], event, data)   # it comes from the camera's thread
        await asyncio.sleep(0.05)
    world.sees, world.lookout = sees, out
    return world


async def test_leaving_locks_the_laptop(lookout, caplog):
    await lookout.sees("leaving", away_s=0)
    assert "lock the laptop in a few seconds" in lookout.notes.shown[0] and lookout.pc.did == []
    await lookout.sees("left", away_s=0)
    assert lookout.pc.did == ["lock"] and lookout.mouth.said == []


async def test_a_hello_when_you_sit_down_but_never_over_your_own_words(lookout):
    await lookout.sees("back", away_s=float("inf"))
    assert lookout.mouth.said == []             # it has only just said hello, at the start
    lookout.now.t += 500
    await lookout.sees("back", away_s=float("inf"))
    assert lookout.mouth.said[-1].startswith("Good ") and lookout.mouth.chimes == 0
    await lookout.sees("back", away_s=300)      # too soon after the last one
    assert len(lookout.mouth.said) == 1
    lookout.now.t += 500
    lookout.ears.listening = True               # you're talking to it already
    await lookout.sees("back", away_s=300)
    lookout.ears.listening = False
    assert len(lookout.mouth.said) == 1
    await lookout.sees("back", away_s=300)
    assert len(lookout.mouth.said) == 2


def test_greetings_fit_the_time_and_say_your_name():
    assert welcome(float("inf"), "Asha", datetime(2026, 12, 19, 8)) == ("Good morning, Asha.", "सुप्रभात, Asha।")
    assert welcome(5 * 3600, "", datetime(2026, 12, 19, 20))[0] == "Good evening."
    assert all("Asha" in w for _ in range(20) for w in welcome(300, "Asha"))


async def test_looking_away_pauses_the_film(lookout):
    lookout.pc.song = SimpleNamespace(title="A film", artist="", playing=True)
    await lookout.sees("pause")
    await lookout.sees("play")
    assert len(lookout.pc.did) == 2 and "pause" in lookout.pc.did[0] and "play" in lookout.pc.did[1]


async def test_it_asks_windows_about_music_only_while_that_is_needed(lookout, monkeypatch):
    asked = []
    from tools import hardware

    async def is_playing():
        asked.append(1)
        return True
    monkeypatch.setattr(hardware, "is_playing", is_playing)
    lookout.lookout.PLAYING_S = 0.01
    task = asyncio.create_task(lookout.lookout.run())
    await asyncio.sleep(0.05)
    assert not asked and not lookout.eyes.playing
    lookout.eyes.on["pause"] = True
    await asyncio.sleep(0.05)
    assert asked and lookout.eyes.playing
    lookout.eyes.on["pause"] = False
    await asyncio.sleep(0.05)
    assert not lookout.eyes.playing
    task.cancel()


async def test_the_end_of_hand_control_is_announced_only_when_you_would_miss_it(lookout):
    await lookout.sees("hands_on")
    await lookout.sees("hands_off", why="stopped")
    await lookout.sees("hands_off", why="locked")
    assert lookout.mouth.said == [] and lookout.notes.shown == []
    await lookout.sees("hands_off", why="palm")
    assert lookout.mouth.said == ["Hand control is off."] and lookout.notes.shown == []
    await lookout.sees("hands_off", why="no hand")
    assert "haven't seen a hand" in lookout.notes.shown[0]


async def test_a_camera_problem_is_mentioned_once(lookout):
    for why in ("busy", "black", "black", "dark", "black"):
        await lookout.sees("problem", why=why)
    assert len(lookout.notes.shown) == 2 and "cover" in lookout.notes.shown[0]
    lookout.now.t += 7 * 3600
    await lookout.sees("problem", why="black")
    assert len(lookout.notes.shown) == 3


async def test_the_app_gets_the_state_and_the_pictures(lookout):
    await lookout.sees("status", status={"on": True})
    await lookout.sees("frame", jpeg=b"\xff\xd8x", faces=[], hand=[], dark="")
    assert lookout.hub.sent == [{"type": "camera", "item": {"on": True}}, {"type": "frame", "jpeg": "/9h4", "faces": [], "hand": [], "dark": ""}]


# --- the app and the menu by the clock -------------------------------------------------------------------------------------------

@pytest.fixture
def hub(cfg, world, eyes, tmp_path):   # noqa: F811
    h = Hub(cfg, data=tmp_path / "data", logs=tmp_path / "logs", settings=None)
    h.sent = []
    h.send = h.sent.append
    h.attach(world.a)
    return h


async def settled(hub):
    while hub._working:
        await asyncio.sleep(0.005)


async def test_the_app_switches_features_and_shows_what_jarvis_says(hub, eyes):
    assert hub.snapshot()["camera"]["hands"] is False
    assert await hub.command({"cmd": "camera", "feature": "lock", "on": True}) is None
    await settled(hub)
    assert eyes.on["lock"] and "60 seconds" in hub.sent[-2]["text"] and hub.sent[-1]["type"] == "camera" and hub.sent[-1]["item"]["lock"]
    await hub.command({"cmd": "camera_preview", "on": True})
    await hub.command({"cmd": "face", "forget": True})
    await settled(hub)
    assert eyes.previews == [True] and not eyes.known.known and "forgotten" in hub.sent[-1]["text"]
    await hub.command({"cmd": "camera", "feature": "x-ray", "on": True})
    await settled(hub)
    assert not any(t["title"].startswith("camera") for t in hub.tasks.values())


async def test_a_slow_app_skips_pictures_but_nothing_else(tmp_path):
    link = Link(SimpleNamespace(), tmp_path / "link.json")
    q = asyncio.Queue()
    link._clients.add(q)
    for n in range(20):
        link.broadcast({"type": "frame", "n": n})
    link.broadcast({"type": "chat"})
    got = [json.loads(q.get_nowait())["type"] for _ in range(q.qsize())]
    assert got == ["frame"] * 3 + ["chat"]


def test_camera_settings_reach_the_camera_at_once(eyes, ctx):
    from core.app import _Controls
    controls = _Controls(SimpleNamespace(context=ctx), *[None] * 7)
    controls.apply("camera.lock_after_s", 90.0)
    controls.apply("camera.greet", True)
    assert eyes.limit == 90 and eyes.on["greet"]


def test_the_menu_by_the_clock(eyes):
    from ui.tray import _CAMERA, _CAMERA_OFF, Tray
    switched = []
    nothing = lambda *a: None   # noqa: E731
    tray = Tray({}, on_open=nothing, on_pause=nothing, on_stop=nothing, on_quit=nothing, on_camera=lambda f, on: switched.append((f, on)), camera_on=eyes.is_on)
    eyes.on["lock"] = True
    for number, (feature, _) in _CAMERA.items():
        tray._command(0, 0, number, 0)
    tray._command(0, 0, _CAMERA_OFF, 0)
    assert dict(switched) == {"hands": True, "lock": False, "pause": True, "greet": True, "all": False}
    import win32con
    import win32gui
    menu = tray._camera_menu()
    checked = [f for n, (f, _) in _CAMERA.items() if win32gui.GetMenuState(menu, n, win32con.MF_BYCOMMAND) & win32con.MF_CHECKED]
    win32gui.DestroyMenu(menu)
    assert checked == ["lock"]
