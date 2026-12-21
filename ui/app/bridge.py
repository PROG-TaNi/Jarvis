"""The app's side of the line to Jarvis: keeps the screens' lists up to date and passes your clicks on.

If Jarvis isn't running when the app opens, the app starts it. Jarvis itself never depends on the app.
"""
from __future__ import annotations

import base64
import json
import logging
import math
import os
import subprocess
import time
from collections import deque
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtNetwork import QAbstractSocket, QTcpSocket

from core import look
from core.paths import DATA, LOGS, ROOT
from ui.app.models import ItemModel

log = logging.getLogger("jarvis.app")

_CHAT = ["who", "text", "at", "meta", "time"]
_TASKS = ["title", "kind", "status", "detail", "progress", "started", "ended", "steps", "files", "jobs", "answer"]
_DOCS = ["path", "name", "kind", "how", "at", "words", "about", "exists", "folder"]
_ACTIVITY = ["at", "action", "icon", "text", "result", "by", "day", "time"]
_NOTES = ["about", "text", "at"]
_PEOPLE = ["name", "mail", "at"]
_TIMERS = ["label", "total", "remaining"]   # "left" is taken in QML
_USAGE = ["key", "provider", "modelName", "used", "limit", "has_key", "resting_s", "why", "alert", "service", "serviceName"]   # "model" means something else in QML
_VOICES = ["name", "label", "about", "gender", "language", "file"]


def _day(at: float) -> str:
    then, now = datetime.fromtimestamp(at), datetime.now()
    days = (now.date() - then.date()).days
    return "Today" if days == 0 else "Yesterday" if days == 1 else then.strftime("%A %d %B")


def _clock(at: float) -> str:
    return datetime.fromtimestamp(at).strftime("%H:%M")


class Bridge(QObject):
    changed = Signal()            # state, question, settings, health ...
    levelChanged = Signal()       # ten times a second while Jarvis is listening or talking
    levelsChanged = Signal()
    connectedChanged = Signal()
    watchingChanged = Signal()
    cameraChanged = Signal()
    frameChanged = Signal()       # a new picture from the camera, up to ten a second while you look at them
    tintChanged = Signal()        # Jarvis's colour
    toast = Signal(str)
    showRequested = Signal()
    hideRequested = Signal()
    phoneChanged = Signal()       # the paired phones, and the code for a new one
    renew = Signal()              # Jarvis was started again and this program's own files are newer than it: time for a new one

    def __init__(self, *, demo: bool = False, start_jarvis: bool = True, name: str = "jarvis-app", parent=None):
        super().__init__(parent)
        self.chat = ItemModel(_CHAT, limit=300, parent=self)
        self.tasks = ItemModel(_TASKS, newest_first=True, limit=150, parent=self)
        self.documents = ItemModel(_DOCS, newest_first=True, limit=300, parent=self)
        self.activity = ItemModel(_ACTIVITY, newest_first=True, limit=400, parent=self)
        self.timers = ItemModel(_TIMERS, parent=self)
        self.facts = ItemModel(_NOTES, parent=self)                     # the notebook: about you,
        self.notes = ItemModel(_NOTES, newest_first=True, parent=self)  # and what to remember
        self.people = ItemModel(_PEOPLE, parent=self)                   # who you write to
        self._phone: dict = {}                                          # core/cloud.py status(): ready, online, url, devices
        self._phone_code: dict = {}                                     # {code, link, qr, until} or {error}
        self.usage = ItemModel(_USAGE, key="key", parent=self)
        self.voices = ItemModel(_VOICES, key="name", parent=self)
        self._state, self._state_text, self._level = "asleep", "Jarvis is asleep", 0.0
        self._levels: deque[float] = deque([0.0] * 48, maxlen=48)
        self._cpu: deque[float] = deque([0.0] * 60, maxlen=60)
        self._question: dict | None = None
        self._settings: dict = {}
        self._health: dict = {}
        self._info: dict = {}
        self._camera: dict = {}
        self.jpeg = b""              # the camera's latest picture. Only in memory, and gone when you stop looking
        self._frame, self._faces, self._hand, self._sign = 0, [], [], ""
        self._connected = False
        self._waking = False         # the app started Jarvis and is waiting for it
        self._said_bye = False       # Jarvis was closed on purpose: don't start it again by itself
        self._demo, self._name = demo, name
        self._feeling, self._tint = "calm", look.GOLD
        self._calm_down = QTimer(self, interval=7000, singleShot=True, timeout=lambda: self._feel("calm"))
        self._daylight = QTimer(self, interval=30000, timeout=self._retint)
        self._daylight.start()
        if not demo:
            self._settings = _saved_look()   # until Jarvis says
            self._retint()
        self._buffer = b""
        self._socket = QTcpSocket(self)
        self._socket.connected.connect(self._on_connected)
        self._socket.disconnected.connect(self._on_disconnected)
        self._socket.readyRead.connect(self._on_read)
        self._socket.errorOccurred.connect(lambda e: None)
        self._retry = QTimer(self, interval=1500, timeout=self._connect)
        self._started_at = 0.0
        self._outdated = False       # Jarvis or its keys have changed since it was started
        self._restarting = False
        self._born, self._jarvis = time.time(), 0    # when this window was made, and the Jarvis it knows
        self._check = QTimer(self, interval=5000, timeout=self._look_for_changes)
        self._restart = QTimer(self, interval=250, timeout=self._restart_step)
        self._watching = False       # the window is on screen: worth drawing the voice
        self._sampler = QTimer(self, interval=100, timeout=self._sample)
        self._sampler.start()
        if not demo:
            self._retry.start()
            self._check.start()
            QTimer.singleShot(0, lambda: self._connect(start=start_jarvis))

    # --- connecting -------------------------------------------------------------------------------

    def _connect(self, start: bool = False) -> None:
        if self._demo or self._socket.state() != QAbstractSocket.SocketState.UnconnectedState:
            return
        link = _read_link()
        if link and _alive(link.get("pid")):
            self._token = str(link.get("token", ""))
            self._socket.connectToHost("127.0.0.1", int(link.get("port", 0)))
        elif start and not self._said_bye:
            self.wake()
        elif self._waking and time.time() - self._started_at > 60:
            self._waking = False
            self.toast.emit("Jarvis didn't start. Look in logs/jarvis.log to see why.")
            self.changed.emit()

    def _on_connected(self) -> None:
        self._socket.write((json.dumps({"hello": self._token, "app": self._name}) + "\n").encode())

    def _on_disconnected(self) -> None:
        self._buffer = b""
        if self._connected:
            self._connected = False
            self._state, self._state_text, self._level = "asleep", "Jarvis is asleep", 0.0
            self._set_camera({})
            self.connectedChanged.emit()
            self.changed.emit()

    def _on_read(self) -> None:
        self._buffer += bytes(self._socket.readAll())
        *lines, self._buffer = self._buffer.split(b"\n")
        for line in lines:
            if line.strip():
                try:
                    self.receive(json.loads(line))
                except (ValueError, TypeError, KeyError) as e:
                    log.warning("could not read a message from Jarvis: %s", e)

    def _send(self, message: dict) -> bool:
        if self._demo:
            return True
        if not self._connected:
            self.toast.emit("Jarvis isn't running yet.")
            return False
        self._socket.write((json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8"))
        return True

    # --- messages from Jarvis ------------------------------------------------------------------------

    def receive(self, m: dict) -> None:
        kind = m.get("type")
        if kind == "snapshot":
            self._connected, self._waking, self._said_bye = True, False, False
            self._set_status(m.get("status") or {})
            self.chat.reset(_with_time(c) for c in m.get("chat", []))
            self.tasks.reset(sorted(m.get("tasks", []), key=lambda t: t.get("started") or 0))
            self.documents.reset(reversed(m.get("documents", [])))
            self.activity.reset(_with_day(a) for a in m.get("activity", []))
            self.timers.reset(_timers(m.get("timers", [])))
            self.usage.refresh(_usage(m.get("usage", [])))
            self._set_notebook(m.get("notebook") or [])
            self.people.refresh(m.get("people") or [])
            self._phone = m.get("phone") or {}
            self.phoneChanged.emit()
            self._question = m.get("question")
            self._apply_settings(m.get("settings") or {})
            self._health, self._info = m.get("health") or {}, m.get("info") or {}
            self._is_it_the_same_jarvis()
            self._set_camera(m.get("camera") or {})
            self.connectedChanged.emit()
            self._look_for_changes()
        elif kind == "status":
            self._set_status(m.get("item") or {})
            return
        elif kind == "camera":
            return self._set_camera(m.get("item") or {})
        elif kind == "frame":
            return self._set_frame(m)
        elif kind == "chat":
            self.chat.upsert(_with_time(m["item"]))
            if m["item"].get("who") in ("you", "jarvis"):
                self._feel((m["item"].get("feels") or look.mood_of(m["item"].get("text", ""))) if m["item"]["who"] == "jarvis" else "calm")
        elif kind == "chat_cleared":
            self.chat.reset([])
        elif kind == "task":
            self.tasks.upsert(m["item"])
        elif kind == "tasks":
            self.tasks.reset(sorted(m.get("items", []), key=lambda t: t.get("started") or 0))
        elif kind == "question":
            self._question = m.get("item")
        elif kind == "document":
            self.documents.upsert(m["item"])
        elif kind == "activity":
            self.activity.upsert(_with_day(m["item"]))
        elif kind == "pulse":
            self._pulse_timers(_timers(m.get("timers", [])))
            self._health = m.get("health") or {}
            self._cpu.append(float(self._health.get("cpu") or 0))
        elif kind == "usage":
            self.usage.refresh(_usage(m.get("items", [])))
        elif kind == "settings":
            self._apply_settings(m.get("item") or {})
        elif kind == "notebook":
            self._set_notebook(m.get("items") or [])
        elif kind == "people":
            self.people.refresh(m.get("items") or [])
        elif kind == "phone":
            self._phone = m.get("item") or {}
            self.phoneChanged.emit()
        elif kind == "phone_code":
            self._phone_code = m.get("item") or {}
            self.phoneChanged.emit()
        elif kind == "show":
            self.showRequested.emit()
        elif kind == "hide":
            self.hideRequested.emit()
        elif kind == "bye":
            self._said_bye = True
        elif kind in ("error", "toast"):
            self.toast.emit(str(m.get("text", "Something went wrong.")))
        self._retint()
        self.changed.emit()

    # --- its colour -----------------------------------------------------------------------------------

    def _feel(self, mood: str) -> None:
        """How its latest answer feels. It lasts until some seconds after it has stopped talking."""
        self._feeling = mood
        if mood != "calm":
            self._calm_down.start()
        self._retint()

    def _retint(self) -> None:
        mode, tint = self._settings.get("colour_follows", "one"), self._settings.get("colour") or look.GOLD
        if mode == "day":
            now = datetime.now()
            tint = look.of_the_day(now.hour + now.minute / 60)
        elif mode == "mood" and self._feeling in look.MOODS:
            tint = look.MOODS[self._feeling][1]
        if tint != self._tint:
            self._tint = tint
            self.tintChanged.emit()

    @Property(QColor, notify=tintChanged)
    def tint(self) -> QColor:
        return QColor(self._tint)

    @Property(str, notify=tintChanged)
    def feeling(self) -> str:
        return self._feeling

    @Property("QVariantList", constant=True)
    def colours(self) -> list:
        return [{"name": name, "colour": c} for name, c, _ in look.PRESETS.values()]

    @Property("QVariantList", constant=True)
    def moods(self) -> list:
        return [{"key": key, "name": name, "colour": c} for key, (name, c) in look.MOODS.items()]

    @Property("QVariantList", constant=True)
    def dayColours(self) -> list:
        return [look.of_the_day(h / 2) for h in range(48)]

    @Slot(str)
    def tryColour(self, colour: str) -> None:
        """While you move the slider: only here, and not saved yet."""
        self._settings = self._settings | {"colour": look.colour(colour)}
        self._retint()

    def _set_notebook(self, items: list[dict]) -> None:
        self.facts.refresh([i for i in items if i.get("about")])
        self.notes.reset([i for i in items if not i.get("about")])

    def _sample(self) -> None:
        """The voice meter's history: one value every tenth of a second, while there is something to show."""
        if self._watching and (self._level > 0.004 or any(self._levels)):
            self._levels.append(self._level if self._connected or self._demo else 0.0)
            self.levelsChanged.emit()

    def _pulse_timers(self, items: list[dict]) -> None:
        """Every second: change the timers in place, so the screen doesn't rebuild them."""
        if [t.get("id") for t in items] != [t.get("id") for t in self.timers.items()]:
            self.timers.reset(items)
        else:
            for t in items:
                self.timers.upsert(t)

    def _is_it_the_same_jarvis(self) -> None:
        pid = int(self._info.get("pid") or 0)
        if self._jarvis and pid and pid != self._jarvis and self._born < _screens_changed_at() <= time.time():
            self.renew.emit()
        self._jarvis = pid or self._jarvis

    def _set_status(self, s: dict) -> None:
        state, text, level = str(s.get("state", "idle")), str(s.get("text", "")), float(s.get("level") or 0)
        moved = (state, text) != (self._state, self._state_text)
        self._state, self._state_text, self._level = state, text, level
        self.levelChanged.emit()
        if state == "speaking" and self._calm_down.isActive():
            self._calm_down.start()
        if moved:
            self.changed.emit()

    def _set_camera(self, status: dict) -> None:
        self._camera = status
        if not status.get("preview") and self._frame:
            self.jpeg, self._frame, self._faces, self._hand, self._sign = b"", 0, [], [], ""
            self.frameChanged.emit()
        self.cameraChanged.emit()

    def _set_frame(self, m: dict) -> None:
        if self._camera.get("preview"):   # one may still be on its way after the last
            self.jpeg = base64.b64decode(m.get("jpeg", ""))
            self._frame, self._faces, self._hand, self._sign = self._frame + 1, m.get("faces") or [], m.get("hand") or [], m.get("sign") or ""
            self.frameChanged.emit()

    def _apply_settings(self, settings: dict) -> None:
        self._settings = {k: v for k, v in settings.items() if k != "voices"}
        if "voices" in settings:
            self.voices.reset(settings["voices"])

    # --- what the screens read ----------------------------------------------------------------------------

    @Property(bool, notify=connectedChanged)
    def connected(self) -> bool:
        return self._connected

    @Property(bool, notify=changed)
    def waking(self) -> bool:
        return self._waking

    @Property(str, notify=changed)
    def state(self) -> str:
        return self._state

    @Property(str, notify=changed)
    def stateText(self) -> str:
        return self._state_text

    @Property(float, notify=levelChanged)
    def level(self) -> float:
        return self._level

    @Property("QVariantList", notify=levelsChanged)
    def levels(self) -> list:
        return list(self._levels)

    def _get_watching(self) -> bool:
        return self._watching

    def _set_watching(self, on: bool) -> None:
        if on != self._watching:
            self._watching = on
            self.watchingChanged.emit()

    watching = Property(bool, _get_watching, _set_watching, notify=watchingChanged)

    @Property("QVariantList", notify=changed)
    def cpuHistory(self) -> list:
        return list(self._cpu)

    @Property("QVariant", notify=changed)
    def question(self):
        return self._question

    @Property("QVariantMap", notify=changed)
    def settings(self) -> dict:
        return self._settings

    @Property("QVariantMap", notify=changed)
    def health(self) -> dict:
        return self._health

    @Property("QVariantMap", notify=changed)
    def info(self) -> dict:
        return self._info

    @Property("QVariantMap", notify=cameraChanged)
    def camera(self) -> dict:
        """What the camera is doing: see Eyes.status in vision/eyes.py."""
        return self._camera

    @Property(int, notify=frameChanged)
    def frame(self) -> int:
        return self._frame

    @Property("QVariantList", notify=frameChanged)
    def faces(self) -> list:
        return self._faces

    @Property("QVariantList", notify=frameChanged)
    def hand(self) -> list:
        return self._hand

    @Property(str, notify=frameChanged)
    def sign(self) -> str:
        """The gesture Jarvis recognises: "point", "pinch", "palm" or ""."""
        return self._sign

    @Property("QVariantMap", notify=changed)
    def lastLine(self) -> dict:
        """The last thing said, by you or by Jarvis."""
        return next(({"who": c["who"], "text": c["text"]} for c in reversed(self.chat.items()) if c.get("who") in ("you", "jarvis")), {})

    @Property(int, notify=changed)
    def runningTasks(self) -> int:
        return sum(t.get("status") in ("running", "waiting") for t in self.tasks.items())

    @Property(QObject, constant=True)
    def chatModel(self):
        return self.chat

    @Property(QObject, constant=True)
    def taskModel(self):
        return self.tasks

    @Property(QObject, constant=True)
    def documentModel(self):
        return self.documents

    @Property(QObject, constant=True)
    def activityModel(self):
        return self.activity

    @Property(QObject, constant=True)
    def factModel(self) -> QObject:
        return self.facts

    @Property(QObject, constant=True)
    def noteModel(self) -> QObject:
        return self.notes

    @Property(QObject, constant=True)
    def peopleModel(self) -> QObject:
        return self.people

    @Property(QObject, constant=True)
    def timerModel(self):
        return self.timers

    @Property(QObject, constant=True)
    def usageModel(self):
        return self.usage

    @Property(QObject, constant=True)
    def voiceModel(self):
        return self.voices

    @Property("QVariantList", constant=True)
    def guide(self) -> list:
        from core.config import load_config
        from ui.app.guide import sections

        return sections(load_config())

    @Property(bool, notify=changed)
    def startsWithWindows(self) -> bool:
        from ui.launch import starts_with_windows

        return starts_with_windows()

    @Property(str, constant=True)
    def documentsFolder(self) -> str:
        from tools.writer import folder

        try:
            return str(folder())
        except Exception:  # noqa: BLE001
            return str(Path.home() / "Documents" / "Jarvis")

    # --- what your clicks do -----------------------------------------------------------------------------

    @Slot(str)
    def say(self, text: str) -> None:
        if text.strip():
            self._send({"cmd": "say", "text": text.strip()})

    @Slot(bool)
    def answer(self, yes: bool) -> None:
        self._send({"cmd": "answer", "yes": yes})

    @Slot()
    def stop(self) -> None:
        self._send({"cmd": "stop"})

    @Slot()
    def talk(self) -> None:
        self._send({"cmd": "talk"})

    @Slot(bool)
    def pause(self, on: bool) -> None:
        self._send({"cmd": "pause", "on": on})

    @Slot(str, "QVariant")
    def setSetting(self, key: str, value) -> None:
        if self._send({"cmd": "set", "key": key, "value": value}):
            short = {"tts.length_scale": "speed", "wake_word.threshold": "wake_threshold", "assistant.follow_up_seconds": "follow_up_seconds",
                     "audio.chime": "chime", "safety.notifications": "notifications", "assistant.user_name": "user_name", "mail.ids": "mail_ids", "mail.from": "mail_from", "tts.feelings": "feelings", "friend.speaks_up": "friendly",
                     "app.open_with_jarvis": "open_with_jarvis", "app.pet": "pet", "look.colour": "colour", "look.follow": "colour_follows", "tts.voices.en": "voice_en", "tts.voices.hi": "voice_hi",
                     "camera.lock_after_s": "lock_after_s"}.get(key)
            if short:
                self._settings = self._settings | {short: value}
                self._retint()
                self.changed.emit()

    @Slot(str, bool)
    def setCamera(self, feature: str, on: bool) -> None:
        """Switch a camera feature: "hands", "lock", "pause" or "greet". The switch shows the truth once Jarvis has answered."""
        if self._send({"cmd": "camera", "feature": feature, "on": on}):
            self._set_camera(self._camera | {feature: on})
        else:
            self.cameraChanged.emit()

    @Slot(bool)
    def showCamera(self, on: bool) -> None:
        if self._connected:
            self._send({"cmd": "camera_preview", "on": on})

    @Slot()
    def learnFace(self) -> None:
        self._send({"cmd": "face"})

    @Slot()
    def forgetFace(self) -> None:
        self._send({"cmd": "face", "forget": True})

    @Slot(str)
    def previewVoice(self, name: str) -> None:
        self._send({"cmd": "preview", "voice": name})

    @Slot(str)
    def cancelTask(self, uid: str) -> None:
        self._send({"cmd": "cancel", "task": uid})

    @Slot(str, str, str)
    def keepNote(self, uid: str, about: str, text: str) -> None:
        """Write into the notebook, or change what is there."""
        self._send({"cmd": "keep_note", "id": uid, "about": about.strip(), "text": text.strip()})

    @Slot(str)
    def dropNote(self, uid: str) -> None:
        self._send({"cmd": "drop_note", "id": uid})

    @Slot(str, str, str)
    def keepPerson(self, uid: str, name: str, mail: str) -> None:
        """Someone you write to: add them, or change their name or mail ID."""
        self._send({"cmd": "keep_person", "id": uid, "name": name.strip(), "mail": mail.strip()})

    @Slot(str)
    def dropPerson(self, uid: str) -> None:
        self._send({"cmd": "drop_person", "id": uid})

    @Slot()
    def addPhone(self) -> None:
        """A code (and QR code) for pairing a phone, valid for ten minutes."""
        self._phone_code = {"waiting": True}
        self.phoneChanged.emit()
        self._send({"cmd": "phone_invite"})

    @Slot()
    def hidePhoneCode(self) -> None:
        self._phone_code = {}
        self.phoneChanged.emit()

    @Slot(str)
    def removePhone(self, uid: str) -> None:
        self._send({"cmd": "phone_remove", "id": uid})

    @Property("QVariantMap", notify=phoneChanged)
    def phone(self) -> dict:
        return self._phone

    @Property("QVariantMap", notify=phoneChanged)
    def phoneCode(self) -> dict:
        return self._phone_code

    @Slot(str)
    def tryFeeling(self, feeling: str) -> None:
        self._send({"cmd": "try_feeling", "feeling": feeling})

    @Slot()
    def forgetTasks(self) -> None:
        self._send({"cmd": "forget_tasks"})

    @Slot()
    def clearChat(self) -> None:
        self._send({"cmd": "clear_chat"})

    @Slot(str, str, str, str, str)
    def writeDocument(self, topic: str, details: str, length: str, kind: str, language: str) -> None:
        if topic.strip():
            self._send({"cmd": "write", "topic": topic.strip(), "details": details.strip(), "length": length, "kind": kind,
                        "language": language})

    @Slot(str)
    def openPath(self, path: str) -> None:
        if Path(path).exists():
            os.startfile(path)   # noqa: S606  (your own file, which you clicked)
        else:
            self.toast.emit("That file isn't there any more.")

    @Slot(str)
    def showInFolder(self, path: str) -> None:
        p = Path(path)
        if p.exists():
            subprocess.Popen(["explorer", "/select,", str(p)])
        elif p.parent.exists():
            os.startfile(str(p.parent))   # noqa: S606

    @Slot(str)
    def openFolder(self, path: str) -> None:
        p = Path(path)
        p.mkdir(parents=True, exist_ok=True) if p == Path(self.documentsFolder) else None
        if p.exists():
            os.startfile(str(p))   # noqa: S606

    @Slot()
    def openLogs(self) -> None:
        os.startfile(str(LOGS))   # noqa: S606

    @Slot()
    def openKeys(self) -> None:
        """The file with your AI keys, in Notepad. Its contents never pass through the app."""
        env, example = ROOT / ".env", ROOT / ".env.example"
        text = env.read_text(encoding="utf-8") if env.exists() else ""
        if new := _missing_keys(text, example.read_text(encoding="utf-8") if example.exists() else ""):   # lines for services added since
            with open(env, "a", encoding="utf-8", newline="\n") as f:
                f.write(("\n" if text and not text.endswith("\n") else "") + new)
        subprocess.Popen(["notepad.exe", str(env)])

    @Slot(str)
    def openUrl(self, url: str) -> None:
        if url.startswith("https://"):
            QDesktopServices.openUrl(QUrl(url))

    @Slot(str)
    def openKeyPage(self, service: str) -> None:
        """The page where this AI service makes a new key, in your browser."""
        from ui.app.guide import KEY_PAGES

        self.openUrl(KEY_PAGES.get(service, ""))

    @Slot()
    def wake(self) -> None:
        """Start Jarvis, if it isn't running."""
        if self._demo or self._connected or self._waking:
            return
        from ui.launch import start_jarvis

        self._said_bye = False
        self._waking, self._started_at = True, time.time()
        try:
            start_jarvis()
        except OSError as e:
            self._waking = False
            self.toast.emit(f"Couldn't start Jarvis: {e}")
        self.changed.emit()

    # A new key or a new feature only counts once Jarvis itself has been started again: closing this window isn't enough.

    @Property(bool, notify=changed)
    def outdated(self) -> bool:
        return self._outdated and self._connected

    @Property(bool, notify=changed)
    def restarting(self) -> bool:
        return self._restarting

    def _look_for_changes(self) -> None:
        pid = int(self._info.get("pid") or 0)
        if self._demo or not self._connected or not pid:
            return
        old = _changed_at() > _started(pid) > 0
        if old != self._outdated:
            self._outdated = old
            self.changed.emit()

    @Slot()
    def restartJarvis(self) -> None:
        if self._restarting or not self._connected:
            return
        self._restarting, self._old_pid, self._started_at = True, int(self._info.get("pid") or 0), time.time()
        self._send({"cmd": "quit"})
        self._restart.start()
        self.changed.emit()

    def _restart_step(self) -> None:
        """Once the old Jarvis has really gone, start the new one."""
        if self._connected or _alive(self._old_pid):
            if time.time() - self._started_at < 25:
                return
            self.toast.emit("Jarvis didn't stop. Try Settings > Quit Jarvis.")
        self._restart.stop()
        self._restarting = self._outdated = False
        self.wake()   # does nothing if the old one is still there
        self.changed.emit()

    @Slot()
    def quitJarvis(self) -> None:
        self._send({"cmd": "quit"})

    @Slot(bool)
    def setStartWithWindows(self, on: bool) -> None:
        from ui.launch import start_with_windows

        try:
            start_with_windows(on)
        except Exception as e:  # noqa: BLE001
            self.toast.emit(f"Couldn't change that: {e}")
        self.changed.emit()


def _saved_look() -> dict:
    """The colour from the last time, so the window doesn't turn from gold to blue while it's still connecting."""
    try:
        saved = json.loads((DATA / "settings.json").read_text(encoding="utf-8"))
        return {"colour": look.colour(saved.get("look.colour", look.GOLD)), "colour_follows": look.follows(saved.get("look.follow", "one"))}
    except (OSError, ValueError, AttributeError):
        return {}


def _timers(items) -> list[dict]:
    return [t | {"remaining": t.get("left", 0)} for t in items if isinstance(t, dict)]


def _usage(items) -> list[dict]:
    """The models with today's use, the ones that need you first."""
    from ui.app.guide import SERVICES

    rows = []
    for u in items:
        if isinstance(u, dict):
            service = "groq" if u.get("provider") == "speech" else str(u.get("provider", ""))   # only Groq says how much listening is left
            rows.append(u | {"modelName": str(u.get("model", "")).split("/")[-1], "alert": _alert(u), "service": service,
                             "serviceName": SERVICES.get(service, service.title()),
                             "resting_s": math.ceil(float(u.get("resting_s") or 0) / 60) * 60})   # whole minutes, so it isn't drawn again every second
    return sorted(rows, key=lambda r: not r["alert"])


def _alert(u: dict) -> str:
    """"limit": used up for now. "key": the service refuses the key. A pause of up to a minute is normal and nothing to act on."""
    if not u.get("has_key"):
        return ""
    if u.get("why") == "bad_key":
        return "key"
    out = u.get("limit") and (u.get("used") or 0) >= u["limit"]
    return "limit" if out or u.get("why") == "limit" and float(u.get("resting_s") or 0) > 60 else ""


def _with_time(item: dict) -> dict:
    return item | {"time": _clock(float(item.get("at") or time.time()))}


def _with_day(item: dict) -> dict:
    at = float(item.get("at") or time.time())
    return item | {"day": _day(at), "time": _clock(at)}


def _read_link() -> dict | None:
    try:
        return json.loads((DATA / "link.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _changed_at() -> float:
    """When Jarvis's own files or your keys were last changed. This window's files don't count."""
    files = [ROOT / n for n in ("main.py", "config.yaml", ".env")] + list((ROOT / "ui").glob("*.py"))
    files += [f for part in ("audio", "brain", "core", "stt", "tools", "tts", "vision") for f in (ROOT / part).rglob("*.py")]
    times = [0.0]
    for f in files:
        try:
            times.append(f.stat().st_mtime)
        except OSError:
            pass
    return max(times)


def _screens_changed_at() -> float:
    """When the files of the window and the pet were last changed."""
    files = [ROOT / "app.pyw", ROOT / "pet.pyw", *(ROOT / "core").glob("*.py"), *(ROOT / "ui").glob("*.py"), *(ROOT / "ui" / "app").rglob("*.py"), *(ROOT / "ui" / "app").rglob("*.qml")]
    return max((f.stat().st_mtime for f in files if f.exists()), default=0.0)


def _started(pid: int) -> float:
    try:
        import psutil

        return psutil.Process(pid).create_time()
    except Exception:  # noqa: BLE001
        return 0.0


def _alive(pid) -> bool:
    try:
        import psutil

        return bool(pid) and psutil.pid_exists(int(pid))
    except (ValueError, TypeError):
        return False


def _missing_keys(env: str, example: str) -> str:
    """The parts of .env.example whose keys aren't in .env yet, each with the comment above it."""
    have = {line.split("=")[0].strip() for line in env.splitlines() if "=" in line and not line.lstrip().startswith("#")}
    parts = [p for p in example.split("\n\n") if (names := [x.split("=")[0].strip() for x in p.splitlines() if "=" in x and not x.startswith("#")])
             and not have.intersection(names)]
    return "".join(f"\n{p.strip()}\n" for p in parts)
