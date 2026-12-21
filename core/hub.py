"""What the app sees: Jarvis's state, the conversation, tasks, documents, activity, timers and limits.

The hub stands in for the console window. It keeps the latest state and sends every change to the app
through core/link.py. While no app is connected it does no work beyond keeping its lists, so it costs nothing.
Nothing here leaves the laptop. Tasks (your requests, and the steps Jarvis took for them) are kept in
data/tasks.json so the app can show them after a restart. The conversation is only written down for your phones (once
they are set up), and then only encrypted: see core/cloud.py.
"""
from __future__ import annotations

import asyncio
import itertools
import json
import logging
import math
import os
import re
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable

from core import describe
from core.paths import DATA, LOGS
from tools.base import TOOLS, Call

log = logging.getLogger("jarvis.hub")

_KEEP_TASKS = 100
# Quick controls: in the activity list, but no task of their own. Looking something up isn't one either.
_NOT_A_TASK = {"volume", "brightness", "media", "mouse", "press_keys", "window", "clipboard", "jarvis_app", "dictation", "look", "camera_feature"}
_TIMING = re.compile(r"^(?P<total>[\d.]+) s to start answering.*?, (?P<model>.+)$")
_QUIET_NOTES = ("listening", "interrupted, listening", "say yes or no", "waiting for", "okay, waiting", "heard something")
STATES = {
    "idle": 'Say "Hey Jarvis"', "listening": "Listening…", "hearing": "Got it…", "thinking": "Thinking…",
    "acting": "Working on it…", "speaking": "Speaking", "asking": "Waiting for your yes or no",
    "dictating": 'Dictation: say "stop dictation" to end', "paused": "Not listening: microphone paused",
}


def _loudness(samples) -> float:
    """0 to 1, on a scale that suits speech."""
    import numpy as np

    if samples is None or len(samples) == 0:
        return 0.0
    rms = float(np.sqrt(np.mean(np.square(samples.astype(np.float32)))))
    return max(0.0, min(1.0, math.log(max(rms, 1.0) / 60.0) / math.log(60.0)))


class Hub:
    def __init__(self, cfg, *, echo=None, settings=None, data: Path = DATA, logs: Path = LOGS):
        self.cfg, self._echo, self.settings = cfg, echo, settings
        self._data, self._logs = data, logs
        self.assistant = None                     # set by attach()
        self.cloud = None                         # the line to your phones (core/cloud.py)
        self.brain = None
        self.ears = None
        self.paused = False                       # the microphone is off
        self.on_command: dict[str, Callable] = {}  # extra commands, e.g. "pause", added by the app wiring
        self.send: Callable[[dict], None] = lambda message: None   # set by the link
        self.connected = asyncio.Event()          # set while at least one app is connected
        self._ids = itertools.count(1)
        self.chat: deque[dict] = deque(maxlen=150)
        self._answer: dict | None = None          # Jarvis's reply that is being spoken
        self.tasks: dict[str, dict] = self._load_tasks()
        self._request: dict | None = None         # the request being handled: {"text", "task"}
        self.activity: deque[dict] = deque(self._read_activity(), maxlen=300)
        self.question: dict | None = None
        self._working: set[asyncio.Task] = set()
        self._last_status: tuple = ()
        self._usage_sent = ""

    # --- wiring ------------------------------------------------------------------------------------

    def attach(self, assistant, *, brain=None, ears=None) -> None:
        self.assistant, self.brain, self.ears = assistant, brain, ears
        context = assistant.context
        assistant.gate.watchers.append(self._action)
        context.jobs.listeners.append(self._job)
        context.notebook.listeners.append(lambda: self.send({"type": "notebook", "items": context.notebook.all()}))
        context.people.listeners.append(lambda: self.send({"type": "people", "items": context.people.all()}))
        context.library.listeners.append(lambda entry: self.send({"type": "document", "item": self._document(entry)}))
        if self.settings:   # also when you change one by voice
            self.settings.listeners.append(lambda key, value: self.send({"type": "settings", "item": self.settings.public()}))

    def log_handler(self) -> logging.Handler:
        """Feeds logs/actions.log lines into the activity list as they are written."""
        hub = self

        class Activity(logging.Handler):
            def emit(self, record: logging.LogRecord) -> None:
                try:
                    action, details = record.args if isinstance(record.args, tuple) and len(record.args) == 2 else (str(record.msg), "{}")
                    item = hub._activity_item(record.created, action, json.loads(details))
                except Exception:  # noqa: BLE001
                    return
                if item:
                    hub.activity.append(item)
                    hub.send({"type": "activity", "item": item})
        return Activity(level=logging.INFO)

    # --- the console: what you and Jarvis said ----------------------------------------------------------

    def you(self, text: str) -> None:
        if self._echo:
            self._echo.you(text)
        self._answer = None
        self._say("you", text)

    def jarvis(self, text: str, feels: str = "") -> None:
        if self._echo:
            self._echo.jarvis(text)
        if self._answer is None:
            self._answer = self._say("jarvis", text, feels)
        else:
            gap = "" if self._answer["text"].endswith("—") else " "
            self._answer["text"] += gap + text
            self._answer["feels"] = feels or self._answer["feels"]
            self.send({"type": "chat", "item": self._answer})

    def note(self, text: str) -> None:
        if self._echo:
            self._echo.note(text)
        if m := _TIMING.match(text):
            last = next((c for c in reversed(self.chat) if c["who"] == "jarvis"), None)
            if last:
                model = m["model"].split("/")[-1]
                last["meta"] = f"{float(m['total']):.1f} s" + ("" if model == "no AI needed" else f" · {model}")
                self.send({"type": "chat", "item": last})
            return
        if not text.startswith(_QUIET_NOTES):
            self._say("note", text[:1].upper() + text[1:])

    def end_answer(self) -> None:
        if self._echo:
            self._echo.end_answer()
        if self._answer and self._request and self._request.get("task"):
            task = self.tasks.get(self._request["task"])
            if task is not None:
                task["answer"] = self._answer["text"]
                self._send_task(task)
        self._answer = None

    def notice(self, text: str) -> None:
        """Something Jarvis wants you to know, e.g. that the microphone sends only silence."""
        self.note(text)

    def _say(self, who: str, text: str, feels: str = "") -> dict:
        item = {"id": f"c{next(self._ids)}", "who": who, "text": text, "at": time.time(), "meta": "", "feels": feels}
        self.chat.append(item)
        self.send({"type": "chat", "item": item})
        return item

    # --- requests and their tasks -----------------------------------------------------------------------

    def request_started(self, text: str) -> None:
        self._request = {"text": text, "task": None}
        if self.assistant:
            self.assistant.context.jobs.request = None

    def request_ended(self, outcome: str) -> None:
        request, self._request = self._request, None
        if self.assistant:
            self.assistant.context.jobs.request = None
        task = self.tasks.get(request["task"]) if request and request.get("task") else None
        if task is None:
            return
        if any(j.running for j in self._jobs_of(task)):
            return self._send_task(task)
        steps = task["steps"]
        for step in steps:
            if step["status"] == "running":
                step["status"] = "stopped"
        last = steps[-1]["status"] if steps else "done"
        task["status"] = "stopped" if outcome == "stopped" else last
        task["ended"] = time.time()
        self._send_task(task, save=True)

    def _action(self, event: str, call, by: str, result, verdict: str) -> None:
        """From the gate: an action started or ended."""
        if call.name in ("take_down", "take_back"):   # dictation: one task for all of it would be noise
            return
        request = self._request
        if request is None:
            return
        tool = TOOLS.get(call.name)
        if request["task"] is None and (call.name in _NOT_A_TASK or (tool is not None and not tool.acts)):
            # Kept aside in case a real task follows, as in "find my CV and open it".
            _step(request.setdefault("before", []), event, call, result, verdict)
            return
        task = self._task_for_request(call)
        if task is None:
            return
        _step(task["steps"], event, call, result, verdict)
        if event == "start" and task["status"] not in ("running", "waiting"):
            task["status"], task["ended"] = "running", None
        self._send_task(task)

    def _task_for_request(self, call) -> dict | None:
        request = self._request
        if request is None:
            return None
        if request["task"] is None:
            task = {"id": f"t{int(time.time() * 1000)}{next(self._ids)}", "title": request["text"],
                    "kind": "document" if call.name in ("write_document", "make_resume") else "action", "status": "running", "detail": "",
                    "progress": None, "started": time.time(), "ended": None, "steps": request.pop("before", []), "files": [],
                    "jobs": [], "answer": ""}
            self.tasks[task["id"]] = task
            request["task"] = task["id"]
            if self.assistant:
                self.assistant.context.jobs.request = task["id"]
        return self.tasks.get(request["task"])

    def _jobs_of(self, task: dict) -> list:
        jobs = self.assistant.context.jobs if self.assistant else None
        return [j for i in task.get("jobs", []) if jobs and (j := jobs.get(i))]

    def _job(self, job) -> None:
        """From the background jobs: one started, moved on or ended."""
        task = self.tasks.get(job.request or "") or self.tasks.get(job.id)
        if task is None:   # started on its own, e.g. from the app's "Write a document"
            task = {"id": job.id, "title": job.title, "kind": job.kind, "status": "running", "detail": "", "progress": None,
                    "started": job.started, "ended": None, "steps": [], "files": [], "jobs": [], "answer": ""}
            self.tasks[task["id"]] = task
        if job.id not in task["jobs"]:
            task["jobs"].append(job.id)
        task["kind"] = job.kind
        task["detail"], task["progress"] = job.detail, job.progress
        task["files"] = sorted(set(task["files"]) | set(job.files))
        if job.running:
            task["status"], task["ended"] = "running", None
        elif not any(j.running for j in self._jobs_of(task)) and (self._request is None or self._request.get("task") != task["id"]):
            task["status"], task["ended"] = job.status, job.ended
        self._send_task(task, save=not job.running)

    def _send_task(self, task: dict, save: bool = False) -> None:
        self.send({"type": "task", "item": task})
        if save:
            self._save_tasks()

    def forget_tasks(self) -> None:
        """The app's "Clear finished"."""
        for key in [k for k, t in self.tasks.items() if t["status"] not in ("running", "waiting")]:
            del self.tasks[key]
        self._save_tasks()
        self.send({"type": "tasks", "items": list(self.tasks.values())})

    # --- questions --------------------------------------------------------------------------------------

    def asking(self, text: str, seconds: float) -> None:
        self.question = {"text": text, "until": time.time() + seconds, "seconds": seconds}
        self.send({"type": "question", "item": self.question})
        if (task := self._current_task()) is not None:
            task["status"] = "waiting"
            self._send_task(task)

    def asked(self) -> None:
        self.question = None
        self.send({"type": "question", "item": None})
        if (task := self._current_task()) is not None and task["status"] == "waiting":
            task["status"] = "running"
            self._send_task(task)

    def _current_task(self) -> dict | None:
        return self.tasks.get(self._request["task"]) if self._request and self._request.get("task") else None

    # --- what the app gets ---------------------------------------------------------------------------------

    def snapshot(self) -> dict:
        state, text, level = self._status()
        context = self.assistant.context if self.assistant else None
        return {"type": "snapshot", "status": {"state": state, "text": text, "level": level},
                "chat": list(self.chat), "tasks": list(self.tasks.values()), "question": self.question,
                "documents": [self._document(e) for e in (context.library.all() if context else [])],
                "activity": list(self.activity)[-200:], "timers": self._timers(), "usage": self._usage(), "health": self._health(),
                "settings": self.settings.public() if self.settings else {}, "info": self._info(),
                "camera": context.eyes.status if context and context.eyes else {}, "notebook": context.notebook.all() if context else [], "people": context.people.all() if context else [],
                "phone": self.cloud.status() if self.cloud else {}}

    async def run(self) -> None:
        """Keep a connected app up to date: the state ten times a second, the rest once a second."""
        next_pulse = 0.0
        while True:
            if not self.connected.is_set():
                self._last_status = ()
                await self.connected.wait()
            now = time.monotonic()
            try:
                state, text, level = self._status()
                last = self._last_status
                if not last or (state, text) != last[:2] or abs(level - last[2]) > 0.02:
                    self._last_status = (state, text, level)
                    self.send({"type": "status", "item": {"state": state, "text": text, "level": round(level, 3)}})
                if now >= next_pulse:
                    next_pulse = now + 1.0
                    self.send({"type": "pulse", "timers": self._timers(), "health": self._health()})
                    usage = self._usage()
                    if (sent := json.dumps(usage)) != self._usage_sent:
                        self._usage_sent = sent
                        self.send({"type": "usage", "items": usage})
            except Exception:  # noqa: BLE001  (the app showing old news is no reason to stop)
                log.exception("could not update the app")
                await asyncio.sleep(1)
            await asyncio.sleep(0.1)

    def _status(self) -> tuple[str, str, float]:
        a = self.assistant
        if a is None:
            return "idle", STATES["idle"], 0.0
        speaker = getattr(a._mouth, "speaker", None)
        talking = bool(speaker and speaker.busy)
        turn = a._turn is not None and not a._turn.done()
        if self.paused:
            state = "paused"
        elif a._asking:
            state = "asking"
        elif a.context.dictating:
            state = "dictating"
        elif a.gate.acting:
            state = "acting"
        elif talking:
            state = "speaking"
        elif turn:
            state = "hearing" if a.stage == "hearing" else "thinking"
        elif self.ears is not None and self.ears.listening:
            state = "listening"
        else:
            state = "idle"
        level = 0.0
        if talking and speaker is not None:
            now = time.perf_counter()
            if (at := speaker.position(now)) is not None and hasattr(speaker, "played"):
                level = _loudness(speaker.played(at - 960, 960))
        elif state in ("listening", "dictating", "asking") and self.ears is not None:
            level = _loudness(getattr(self.ears, "last_frame", None))
        text = STATES[state]
        if state == "acting" and self._request and (task := self._current_task()) and task["steps"]:
            text = task["steps"][-1]["label"] + "…"
        return state, text, level

    def _timers(self) -> list[dict]:
        if not self.assistant:
            return []
        return [{"id": f"timer{t.number}", "label": t.label, "total": t.seconds, "left": round(left, 1)}
                for t, left in self.assistant.context.timers.left()]

    def _usage(self) -> list[dict]:
        brain = self.brain
        if brain is None:
            return []
        usage, clients = brain._usage, brain._clients
        out = []
        for m in brain.models:
            resting = usage.resting(m.provider) or usage.resting(m.key)
            out.append({"key": m.key, "provider": m.provider, "model": m.id, "used": usage.used(m.key), "limit": m.per_day,
                        "has_key": clients.has_key(m.provider), "resting_s": round(resting[0]) if resting else 0,
                        "why": resting[1] if resting else ""})
        for e in getattr(self.assistant._transcriber, "cloud", ()) if self.assistant else ():
            if e.left is not None and e.allowed is not None:   # known once something has been transcribed
                out.append({"key": e.model, "provider": "speech", "model": e.model, "used": max(e.allowed - e.left, 0), "limit": e.allowed,
                            "has_key": True, "resting_s": 0, "why": ""})
        return sorted(out, key=lambda row: not row["has_key"])   # the ones in use first

    def _health(self) -> dict:
        import psutil

        me = psutil.Process()
        with me.oneshot():
            cpu = me.cpu_percent(None) / (psutil.cpu_count() or 1)
            ram = me.memory_info().rss / 1e6
        battery = psutil.sensors_battery()
        memory = psutil.virtual_memory()
        return {"cpu": round(cpu, 1), "ram_mb": round(ram), "system_cpu": round(psutil.cpu_percent(None)), "system_ram": round(memory.percent),
                "free_ram_gb": round(memory.available / 1e9, 1),
                "battery": round(battery.percent) if battery else None, "plugged": bool(battery.power_plugged) if battery else None}

    def _info(self) -> dict:
        keys = {name: self.cfg.has_key(name) for name in self.cfg.get("brain.order", [])} | {"gmail": self.cfg.mail_login() is not None}
        a = self.assistant
        timings = list(a.timings)[-20:] if a else []
        return {"name": self.cfg.get("assistant.name", "Jarvis"), "keys": keys, "pid": os.getpid(),
                "kill_switch": self.cfg.get("safety.kill_switch_hotkey", ""),
                "answer_times": [round(t.total, 2) for t in timings if t.total],
                "documents_folder": str(_documents_folder())}

    def _document(self, entry: dict) -> dict:
        path = Path(entry["path"])
        return entry | {"id": entry["path"], "folder": str(path.parent), "exists": entry.get("exists", path.exists())}

    # --- activity -----------------------------------------------------------------------------------------

    def _activity_item(self, at: float, action: str, details: dict) -> dict | None:
        if action == "answered":
            return None   # every answer is in the conversation; the list is for things Jarvis did
        result = str(details.get("result", ""))
        return {"id": f"a{at:.3f}{next(self._ids)}", "at": at, "action": action, "icon": describe.icon(action),
                "text": describe.label(action, details), "result": describe.outcome(result, None) if result else "",
                "by": details.get("by", "")}

    def _read_activity(self) -> list[dict]:
        """The last part of logs/actions.log, so the list isn't empty when the app opens."""
        path = self._logs / "actions.log"
        try:
            with open(path, "rb") as f:
                f.seek(max(0, os.path.getsize(path) - 120_000))
                lines = f.read().decode("utf-8", errors="replace").splitlines()[1:]
        except OSError:
            return []
        out = []
        for line in lines[-400:]:
            m = re.match(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)[.,](\d{3}) \S+\s+jarvis\.actions: (\w+) (\{.*\})$", line)
            if not m:
                continue
            try:
                at = time.mktime(time.strptime(m[1], "%Y-%m-%d %H:%M:%S")) + int(m[2]) / 1000
                if item := self._activity_item(at, m[3], json.loads(m[4])):
                    out.append(item)
            except (ValueError, OverflowError):
                continue
        return out[-300:]

    # --- tasks on disk ----------------------------------------------------------------------------------------

    def _load_tasks(self) -> dict[str, dict]:
        try:
            items = json.loads((self._data / "tasks.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        tasks = {}
        for t in items if isinstance(items, list) else []:
            if isinstance(t, dict) and t.get("id"):
                if t.get("status") in ("running", "waiting"):   # Jarvis was closed while it was going on
                    t["status"], t["detail"] = "stopped", t.get("detail") or "Jarvis was closed."
                tasks[t["id"]] = t
        return tasks

    def _save_tasks(self) -> None:
        keep = list(self.tasks.values())[-_KEEP_TASKS:]
        self.tasks = {t["id"]: t for t in keep}
        try:
            self._data.mkdir(parents=True, exist_ok=True)
            temp = self._data / "tasks.tmp"
            temp.write_text(json.dumps(keep, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(temp, self._data / "tasks.json")
        except OSError as e:
            log.warning("could not save the tasks: %s", e)

    # --- commands from the app ----------------------------------------------------------------------------------

    async def command(self, message: dict) -> dict | None:
        """Do what the app asked. Returns a reply for the app, if there is one."""
        cmd = str(message.get("cmd", ""))
        a = self.assistant
        if cmd in self.on_command:
            result = self.on_command[cmd](message)
            if asyncio.iscoroutine(result):
                result = await result
            return result
        if a is None:
            return None
        if cmd == "say" and (text := " ".join(str(message.get("text", "")).split())[:2000]):
            a.request(text)
        elif cmd == "answer":
            a.answer_question(bool(message.get("yes")))
        elif cmd == "stop":
            from core.assistant import Killed

            a.post(Killed())
        elif cmd == "cancel":
            which = str(message.get("task", ""))
            if which.startswith("timer"):
                if which[5:].isdigit():
                    a.context.timers.stop(int(which[5:]))
            else:
                task = self.tasks.get(which)
                for job_id in (task or {}).get("jobs", []) or [which]:
                    a.context.jobs.cancel(job_id)
        elif cmd == "write":
            args = {k: str(message[k]) for k in ("topic", "details", "length", "kind", "language") if message.get(k)}
            self.request_started(f"Write a document about {args.get('topic', '')}")
            try:
                await a.do(Call("write_document", args))
            finally:
                self.request_ended("answered")
        elif cmd == "camera":
            self._later(self.camera(str(message.get("feature")), bool(message.get("on"))))
        elif cmd == "camera_preview" and a.context.eyes:
            a.context.eyes.preview(bool(message.get("on")))
        elif cmd == "face" and a.context.eyes:
            self._later(self._face(bool(message.get("forget"))))
        elif cmd == "keep_note":
            try:
                a.context.notebook.save(str(message.get("text", "")), str(message.get("about", "")), str(message.get("id", "")))
            except ValueError as e:
                self.send({"type": "notebook", "items": a.context.notebook.all()})   # so the app shows the old text again
                return {"type": "error", "text": f"Not saved: {e}."}
        elif cmd == "drop_note":
            a.context.notebook.remove([str(message.get("id", ""))])
        elif cmd == "keep_person":
            try:
                a.context.people.save(str(message.get("name", "")), str(message.get("mail", "")), str(message.get("id", "")))
            except ValueError as e:
                self.send({"type": "people", "items": a.context.people.all()})
                return {"type": "error", "text": f"Not saved: {e}."}
        elif cmd == "drop_person":
            a.context.people.remove([str(message.get("id", ""))])
        elif cmd == "forget_tasks":
            self.forget_tasks()
        elif cmd == "clear_chat":
            self.chat.clear()
            self.send({"type": "chat_cleared"})
        elif cmd == "set" and self.settings:
            try:
                self.settings.change(str(message.get("key")), message.get("value"))
            except (KeyError, ValueError, TypeError) as e:
                return {"type": "error", "text": f"That setting can't be changed: {e}"}
        else:
            log.warning("the app sent an unknown command: %s", cmd[:40])
        return None

    async def camera(self, feature: str, on: bool):
        """A camera feature, switched in the app or in the menu by the clock. Hand control takes a few seconds to start."""
        result = await self.assistant.do(Call("camera_feature", {"feature": feature, "on": on}))
        self.send({"type": "toast", "text": result.say[0]})
        if eyes := self.assistant.context.eyes:   # if it was refused, the app's switch has to go back
            self.send({"type": "camera", "item": eyes.status})
        return result

    async def _face(self, forget: bool) -> None:
        result = await self.assistant.do(Call("learn_face", {"forget": True} if forget else {"again": True}))
        self.send({"type": "toast", "text": result.say[0]})

    def _later(self, work) -> None:
        """Without keeping the app waiting: it may want to press Stop in the meantime."""
        task = asyncio.ensure_future(work)
        self._working.add(task)
        task.add_done_callback(self._working.discard)


def _step(steps: list[dict], event: str, call, result, verdict: str) -> None:
    """A step of a task starts, or ends with what came of it."""
    if event == "start":
        steps.append({"label": describe.label(call.name, call.args or {}), "icon": describe.icon(call.name),
                      "status": "running", "text": ""})
    elif steps:
        step = next((s for s in reversed(steps) if s["status"] == "running"), steps[-1])
        step["status"] = describe.outcome(verdict, getattr(result, "ok", None))
        said = getattr(result, "say", None)
        step["text"] = (said[0] if said else "") or (getattr(result, "data", "") or "")[:160]


def _documents_folder() -> Path:
    from tools.writer import folder

    try:
        return folder()
    except Exception:  # noqa: BLE001
        return Path.home() / "Documents" / "Jarvis"
