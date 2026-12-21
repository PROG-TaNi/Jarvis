"""The hub: what the app is told about Jarvis, and what the app may ask Jarvis to do."""
import asyncio
import copy
import json
import logging
from collections import deque
from types import SimpleNamespace

import pytest

import brain.toolbox  # noqa: F401  (registers every tool, as in Jarvis itself)
from core import describe
from core.hub import Hub
from core.logging_setup import ACTION_LOGGER, log_action
from core.settings import Settings
from tools.base import Call, Result


class FakeGate:
    def __init__(self):
        self.watchers, self.acting, self.ran = [], False, []

    def tell(self, event, call, by="ai", result=None, verdict=""):
        for w in self.watchers:
            w(event, call, by, result, verdict)

    async def run(self, call, by="ai"):
        self.ran.append((call, by))
        self.tell("start", call, by)
        result = Result(("Done.", "हो गया।"))
        self.tell("end", call, by, result, "allowed")
        return result


class FakeAssistant:
    def __init__(self, ctx):
        self.context, self.gate = ctx, FakeGate()
        self._mouth = SimpleNamespace(speaker=None)
        self._turn, self._asking, self.stage = None, False, ""
        self.timings = deque()
        self.requests, self.answers, self.posted = [], [], []

    def request(self, text):
        self.requests.append(text)

    def answer_question(self, yes):
        self.answers.append(yes)

    def post(self, event):
        self.posted.append(event)

    async def do(self, call):
        return await self.gate.run(call, by="you")


@pytest.fixture
def hub(cfg, ctx, tmp_path):
    h = Hub(cfg, data=tmp_path / "data", logs=tmp_path / "logs")
    h.sent = []
    h.send = h.sent.append
    h.attach(FakeAssistant(ctx))
    return h


async def settle():
    for _ in range(5):
        await asyncio.sleep(0)


def test_the_conversation_joins_spoken_pieces_and_shows_how_long_it_took(hub):
    hub.you("what's the time")
    hub.jarvis("It's")
    hub.jarvis("ten past six.")
    hub.end_answer()
    hub.note("1.23 s to start answering (heard 0.40 + thought 0.83), openai/gpt-oss-120b")
    hub.note("listening")   # too ordinary to show
    assert [(c["who"], c["text"]) for c in hub.chat] == [("you", "what's the time"), ("jarvis", "It's ten past six.")]
    assert hub.chat[1]["meta"] == "1.2 s · gpt-oss-120b"
    assert hub.sent[-1] == {"type": "chat", "item": hub.chat[1]}


async def test_looking_something_up_or_a_quick_control_is_not_a_task(hub):
    gate = hub.assistant.gate
    for words, call in [("what's the time", Call("clock", {})), ("volume up", Call("volume", {"action": "up"})),
                        ("how's my battery", Call("computer_status", {}))]:
        hub.request_started(words)
        await gate.run(call)
        hub.request_ended("answered")
    assert hub.tasks == {}


async def test_a_look_up_that_leads_to_a_real_action_is_a_step_of_its_task(hub):
    gate = hub.assistant.gate
    hub.request_started("find my CV and open it")
    await gate.run(Call("find_files", {"name": "CV"}))
    await gate.run(Call("open_anything", {"name": "CV.pdf"}))
    hub.request_ended("answered")
    [task] = hub.tasks.values()
    assert [s["icon"] for s in task["steps"]] == [describe.icon("find_files"), describe.icon("open_anything")]
    assert task["status"] == "done"


def test_a_plain_question_makes_no_task(hub):
    hub.request_started("what's the time")
    hub.jarvis("Ten past six.")
    hub.end_answer()
    hub.request_ended("answered")
    assert hub.tasks == {}


async def test_a_request_that_does_something_becomes_a_task_with_steps(hub, tmp_path):
    hub.request_started("open notepad")
    await hub.assistant.gate.run(Call("open_anything", {"name": "Notepad"}))
    hub.jarvis("Opened Notepad.")
    hub.end_answer()
    hub.request_ended("answered")
    [task] = hub.tasks.values()
    assert (task["title"], task["kind"], task["status"], task["answer"]) == ("open notepad", "action", "done", "Opened Notepad.")
    assert [(s["status"], s["text"]) for s in task["steps"]] == [("done", "Done.")]
    assert task["ended"] and task["steps"][0]["label"]
    saved = json.loads((tmp_path / "data" / "tasks.json").read_text(encoding="utf-8"))
    assert [t["id"] for t in saved] == [task["id"]]


async def test_a_question_puts_the_task_on_hold_and_a_no_shows_as_declined(hub):
    gate, call = hub.assistant.gate, Call("power", {"action": "shutdown"})
    hub.request_started("shut down the laptop")
    gate.tell("start", call)
    hub.asking("Shut down the laptop?", 10)
    [task] = hub.tasks.values()
    assert task["status"] == "waiting"
    assert hub.question["text"] == "Shut down the laptop?" and hub.question["seconds"] == 10
    assert {"type": "question", "item": hub.question} in hub.sent
    hub.asked()
    assert hub.question is None and hub.sent[-2] == {"type": "question", "item": None}
    gate.tell("end", call, result=Result(("Okay, I won't.", "")), verdict="you said no")
    hub.request_ended("answered")
    assert task["status"] == "declined" and task["steps"][0]["text"] == "Okay, I won't."


async def test_stopping_marks_the_task_stopped(hub):
    hub.request_started("type a long letter")
    hub.assistant.gate.tell("start", Call("type_text", {"text": "Dear Sir"}))
    hub.request_ended("stopped")
    [task] = hub.tasks.values()
    assert task["status"] == "stopped" and task["steps"][0]["status"] == "stopped"


async def test_a_background_job_keeps_its_task_going_after_the_answer(hub):
    gate, jobs = hub.assistant.gate, hub.assistant.context.jobs
    release = asyncio.Event()

    async def work(job):
        jobs.update(job, detail="Writing…", progress=0.5)
        await release.wait()
        job.files.append("C:/Users/me/Documents/Jarvis/Tea.docx")

    call = Call("write_document", {"topic": "tea"})
    hub.request_started("write a report on tea")
    gate.tell("start", call)
    job = jobs.start("document", "Tea", work)
    gate.tell("end", call, result=Result(("I'm writing it now.", "")), verdict="allowed")
    hub.request_ended("answered")
    await settle()
    task = hub.tasks[job.request]
    assert (task["kind"], task["status"], task["detail"], task["progress"]) == ("document", "running", "Writing…", 0.5)
    assert task["jobs"] == [job.id]
    release.set()
    await settle()
    assert task["status"] == "done" and task["files"] == ["C:/Users/me/Documents/Jarvis/Tea.docx"] and task["ended"]


async def test_cancelling_a_task_from_the_app_stops_its_job(hub):
    jobs = hub.assistant.context.jobs

    async def work(job):
        await asyncio.sleep(30)

    job = jobs.start("document", "Tea", work)
    await settle()
    await hub.command({"cmd": "cancel", "task": job.id})
    await settle()
    assert job.status == "stopped" and hub.tasks[job.id]["status"] == "stopped"


async def test_cancelling_a_timer_from_the_app(hub):
    timers = hub.assistant.context.timers
    tea = timers.set(600, "tea")
    timers.set(900, "eggs")
    assert [(t["label"], t["total"]) for t in hub.snapshot()["timers"]] == [("tea", 600), ("eggs", 900)]
    await hub.command({"cmd": "cancel", "task": f"timer{tea.number}"})
    await hub.command({"cmd": "cancel", "task": "timerX"})
    assert [t.label for t, _ in timers.left()] == ["eggs"]
    timers.cancel()


async def test_what_the_app_may_ask(hub):
    a = hub.assistant
    await hub.command({"cmd": "say", "text": "  open   notepad "})
    await hub.command({"cmd": "say", "text": "   "})
    await hub.command({"cmd": "answer", "yes": True})
    await hub.command({"cmd": "stop"})
    assert a.requests == ["open notepad"] and a.answers == [True]
    assert [type(e).__name__ for e in a.posted] == ["Killed"]
    assert await hub.command({"cmd": "format_the_disk"}) is None


async def test_writing_from_the_app_goes_through_the_safety_gate_as_your_own_request(hub):
    await hub.command({"cmd": "write", "topic": "Tea", "length": "short", "sneaky": "x", "kind": ""})
    [(call, by)] = hub.assistant.gate.ran
    assert (call.name, call.args, by) == ("write_document", {"topic": "Tea", "length": "short"}, "you")
    [task] = hub.tasks.values()
    assert task["title"] == "Write a document about Tea"


async def test_extra_commands_from_the_wiring(hub):
    hub.on_command["pause"] = lambda m: {"type": "paused", "on": m.get("on")}

    async def later(m):
        return {"type": "done"}

    hub.on_command["talk"] = later
    assert await hub.command({"cmd": "pause", "on": True}) == {"type": "paused", "on": True}
    assert await hub.command({"cmd": "talk"}) == {"type": "done"}


async def test_settings_from_the_app_and_safety_ones_refused(hub, cfg, tmp_path):
    mine = copy.deepcopy(cfg)
    hub.settings = Settings(mine, tmp_path / "settings.json")
    hub.attach(hub.assistant)
    assert await hub.command({"cmd": "set", "key": "tts.length_scale", "value": 1.2}) is None
    assert mine.get("tts.length_scale") == 1.2
    assert hub.sent[-1]["type"] == "settings" and hub.sent[-1]["item"]["speed"] == 1.2
    reply = await hub.command({"cmd": "set", "key": "safety.kill_switch_hotkey", "value": ""})
    assert reply["type"] == "error"
    assert mine.get("safety.kill_switch_hotkey") == cfg.get("safety.kill_switch_hotkey")


async def test_clear_finished_tasks_and_the_conversation(hub):
    hub.tasks = {"a": {"id": "a", "status": "done"}, "b": {"id": "b", "status": "running"}}
    await hub.command({"cmd": "forget_tasks"})
    assert list(hub.tasks) == ["b"] and hub.sent[-1] == {"type": "tasks", "items": [{"id": "b", "status": "running"}]}
    hub.you("hello")
    await hub.command({"cmd": "clear_chat"})
    assert not hub.chat and hub.sent[-1] == {"type": "chat_cleared"}


def test_tasks_survive_a_restart_and_unfinished_ones_show_as_stopped(cfg, tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "tasks.json").write_text(json.dumps([{"id": "t1", "status": "running", "detail": ""},
                                                 {"id": "t2", "status": "done", "detail": "ok"}]), encoding="utf-8")
    h = Hub(cfg, data=data, logs=tmp_path / "logs")
    assert (h.tasks["t1"]["status"], h.tasks["t1"]["detail"]) == ("stopped", "Jarvis was closed.")
    assert h.tasks["t2"]["status"] == "done"
    (data / "tasks.json").write_text("[{oops", encoding="utf-8")
    assert Hub(cfg, data=data, logs=tmp_path / "logs").tasks == {}


def test_the_activity_list_starts_from_the_action_log(cfg, tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "actions.log").write_text("\n".join([
        "the first line may be cut off",
        '2026-12-19 18:00:01.250 INFO    jarvis.actions: open_app {"name": "Notepad", "by": "ai", "result": "allowed"}',
        '2026-12-19 18:00:02.000 INFO    jarvis.actions: answered {"words": 12}',
        '2026-12-19 18:00:03.000 INFO    jarvis.actions: power {"action": "shutdown", "result": "you said no"}',
        "not a log line",
    ]), encoding="utf-8")
    h = Hub(cfg, data=tmp_path / "data", logs=logs)
    assert [(a["action"], a["result"]) for a in h.activity] == [("open_app", "done"), ("power", "declined")]
    assert h.activity[0]["by"] == "ai" and h.activity[0]["text"]


def test_new_actions_reach_the_app_as_they_happen(hub):
    logger = logging.getLogger(ACTION_LOGGER)
    handler, level = hub.log_handler(), logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        log_action("set_volume", level=30, by="you", result="allowed")
        log_action("answered", words=3)
    finally:
        logger.removeHandler(handler)
        logger.setLevel(level)
    items = [m["item"] for m in hub.sent if m["type"] == "activity"]
    assert [(i["action"], i["result"], i["by"]) for i in items] == [("set_volume", "done", "you")]


def test_documents_reach_the_app(hub, tmp_path):
    f = tmp_path / "Tea.docx"
    f.write_bytes(b"x")
    hub.assistant.context.library.add(f, "written", words=420)
    m = hub.sent[-1]
    assert m["type"] == "document"
    assert (m["item"]["name"], m["item"]["folder"], m["item"]["exists"], m["item"]["words"]) == ("Tea.docx", str(tmp_path), True, 420)
    assert hub.snapshot()["documents"][0]["id"] == str(f)


async def test_the_state_shown_follows_what_jarvis_is_doing(hub):
    a = hub.assistant
    state = lambda: hub._status()[0]  # noqa: E731
    assert state() == "idle"
    hub.ears = SimpleNamespace(listening=True, last_frame=None)
    assert state() == "listening"
    a._turn = asyncio.get_running_loop().create_future()
    a.stage = "hearing"
    assert state() == "hearing"
    a.stage = "thinking"
    assert state() == "thinking"
    a._mouth.speaker = SimpleNamespace(busy=True, position=lambda now: None)
    assert state() == "speaking"
    a.gate.acting = True
    hub.request_started("open notepad")
    a.gate.tell("start", Call("open_anything", {"name": "Notepad"}))
    assert state() == "acting" and hub._status()[1].endswith("…")
    a.context.dictating = True
    assert state() == "dictating"
    a._asking = True
    assert state() == "asking"
    hub.paused = True
    assert state() == "paused"


def test_the_snapshot_has_everything_the_app_draws_and_travels_as_json(hub):
    s = hub.snapshot()
    assert set(s) == {"type", "status", "chat", "tasks", "question", "documents", "activity", "timers", "usage", "notebook", "people", "health", "phone",
                      "settings", "info", "camera"}
    assert set(s["health"]) >= {"cpu", "ram_mb", "system_cpu", "system_ram", "free_ram_gb", "battery", "plugged"}
    assert s["info"]["kill_switch"] and isinstance(s["info"]["keys"], dict)
    assert all(isinstance(v, bool) for v in s["info"]["keys"].values())   # whether a key is set, never the key
    json.dumps(s)


async def test_the_app_gets_news_only_while_it_is_connected(hub):
    runner = asyncio.create_task(hub.run())
    try:
        await asyncio.sleep(0.15)
        assert hub.sent == []
        hub.connected.set()
        await asyncio.sleep(0.25)
        kinds = [m["type"] for m in hub.sent]
        assert kinds.count("status") == 1 and kinds.count("pulse") == 1 and kinds.count("usage") == 1
        hub.paused = True
        await asyncio.sleep(0.15)
        assert [m["item"]["state"] for m in hub.sent if m["type"] == "status"] == ["idle", "paused"]
    finally:
        runner.cancel()


async def test_people_are_kept_from_the_app(hub, ctx):
    shown = lambda: [m["items"] for m in hub.sent if m["type"] == "people"][-1]   # noqa: E731
    await hub.command({"cmd": "keep_person", "name": "Rohan Mehta", "mail": "rohan@example.com"})
    assert [(p["name"], p["mail"]) for p in shown()] == [("Rohan Mehta", "rohan@example.com")] and hub.snapshot()["people"] == shown()
    uid = shown()[0]["id"]
    await hub.command({"cmd": "keep_person", "id": uid, "name": "Rohan M.", "mail": "rohan.m@example.com"})
    assert [(p["id"], p["name"], p["mail"]) for p in shown()] == [(uid, "Rohan M.", "rohan.m@example.com")]
    answer = await hub.command({"cmd": "keep_person", "name": "Priya", "mail": "priya at home"})
    assert answer["type"] == "error" and "isn't a whole mail ID" in answer["text"] and len(shown()) == 1
    await hub.command({"cmd": "drop_person", "id": uid})
    assert shown() == [] and ctx.people.all() == []
