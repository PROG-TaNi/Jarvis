"""Made-up data, to look at the app without Jarvis running (app.pyw --demo) and to draw its pictures."""
from __future__ import annotations

import base64
import math
import random
import time
from pathlib import Path

from PySide6.QtCore import QObject, QTimer

from core.hub import STATES


def snapshot(*, asking: bool = False, state: str = "speaking") -> dict:
    from core.settings import voices

    now = time.time()
    folder = Path.home() / "Documents" / "Jarvis"
    chat = [("you", "Hey Jarvis, what's the weather like?", 1500, ""),
            ("jarvis", "It's 27 degrees and clear in Pune. It drops to 18 tonight, and tomorrow looks rainy.", 1498, "1.2 s · gpt-oss-120b"),
            ("you", "Set a timer for ten minutes for the tea", 600, ""),
            ("jarvis", "Ten minute timer set for the tea.", 599, "0.1 s"),
            ("you", "मौसम कल कैसा रहेगा?", 300, ""),
            ("jarvis", "कल पुणे में हल्की बारिश हो सकती है, छाता साथ रखना।", 298, "1.4 s · gpt-oss-120b"),
            ("you", "Write a report on solar energy in India", 130, ""),
            ("jarvis", "I'm writing it now, and I'll tell you when it's ready.", 128, "1.3 s · gpt-oss-120b")]

    def step(label, icon, status, text=""):
        return {"label": label, "icon": icon, "status": status, "text": text}

    tasks = [
        ("t6", "Open Notepad and write a short poem about the rain", "action", "done", 3300, 3290, "", None,
         [step("Open Notepad", "open", "done", "Opening Notepad."), step("Type text", "keyboard", "done")], [], "There you go: a little poem about the rain."),
        ("t5", "Find my resume and open it", "action", "done", 2400, 2396, "", None,
         [step("Find files: resume", "search", "done", "I found 2 files."), step("Open Resume 2026.pdf", "open", "done")], [], "Opening Resume 2026.pdf."),
        ("t4", "Shut down the laptop", "action", "declined", 1900, 1890, "", None, [step("Shut down", "power", "declined")], [], "Okay, I won't."),
        ("t3", "Add eggs and butter to my shopping list", "action", "done", 1000, 997, "", None,
         [step("Change Shopping list.txt", "edit", "done", "Your list now has milk, bread, eggs and butter.")], [str(folder / "Shopping list.txt")], ""),
        ("t2", "Set a timer for ten minutes for the tea", "action", "done", 600, 599, "", None, [step("Set a 10 min timer", "timer", "done")], [], ""),
        ("t1", "Write a report on solar energy in India", "document", "running", 130, None, "Writing… 540 of about 900 words", 0.6,
         [step("Write a document: Solar energy in India", "doc", "running")], [], ""),
    ]
    tasks = [{"id": i, "title": title, "kind": kind, "status": status, "started": now - s, "ended": now - e if e else None,
              "detail": detail, "progress": progress, "steps": steps, "files": files, "jobs": [], "answer": answer}
             for i, title, kind, status, s, e, detail, progress, steps, files, answer in tasks]
    documents = [("The Mughal Empire.docx", "written", 86400 * 2, {"words": 1240, "about": "The Mughal empire, for a history project"}),
                 ("Shopping list.txt", "edited", 1000, {}),
                 ("Meeting notes.md", "created", 5400, {}),
                 ("Leave letter.docx", "written", 86400 * 5, {"words": 310, "about": "A leave letter to my manager"})]
    documents = [{"id": str(folder / n), "path": str(folder / n), "name": n, "kind": n.rsplit(".", 1)[1], "how": how, "at": now - ago,
                  "exists": True, "folder": str(folder), **info} for n, how, ago, info in sorted(documents, key=lambda d: d[2])]
    activity = [("startup", "Jarvis started", "", 7200), ("open_anything", "Open Notepad", "done", 3298), ("type_text", "Type text", "done", 3292),
                ("find_files", "Find files: resume", "done", 2398), ("open_anything", "Open Resume 2026.pdf", "done", 2396),
                ("power", "Shut down", "declined", 1890), ("edit_file", "Change Shopping list.txt", "done", 997),
                ("volume", "Volume to 30%", "done", 800), ("timer", "Set a 10 min timer", "done", 599),
                ("search_web", "Search youtube: arijit singh", "done", 420), ("write_document", "Write a document: Solar energy in India", "", 128)]
    from core.describe import icon

    activity = [{"id": f"a{n}", "at": now - ago, "action": a, "icon": icon(a), "text": text, "result": result, "by": "voice"}
                for n, (a, text, result, ago) in enumerate(activity)]
    usage = [{"key": "groq:openai/gpt-oss-120b", "provider": "groq", "model": "openai/gpt-oss-120b", "used": 32, "limit": 100, "has_key": True, "resting_s": 0, "why": ""},
             {"key": "groq:openai/gpt-oss-20b", "provider": "groq", "model": "openai/gpt-oss-20b", "used": 100, "limit": 100, "has_key": True, "resting_s": 12000, "why": "limit"},
             {"key": "groq:qwen/qwen3.8-27b", "provider": "groq", "model": "qwen/qwen3.8-27b", "used": 0, "limit": 100, "has_key": True, "resting_s": 0, "why": ""},
             {"key": "gemini:gemini-3.5-flash-lite", "provider": "gemini", "model": "gemini-3.5-flash-lite", "used": 0, "limit": None, "has_key": False, "resting_s": 0, "why": ""},
             {"key": "openrouter:free", "provider": "openrouter", "model": "deepseek-chat:free", "used": 0, "limit": 50, "has_key": False, "resting_s": 0, "why": ""}]
    settings = {"user_name": "", "mail_from": "asha.rao@example.com", "feelings": 1.0, "friendly": "sometimes", "follow_up_seconds": 5, "wake_threshold": 0.5, "speed": 1.05, "chime": True, "notifications": True,
                "open_with_jarvis": False, "colour": "#FF961E", "colour_follows": "one", "lock_after_s": 60, "voice_en": "en_GB-jenny_dioco-medium", "voice_hi": "hi_IN-priyamvada-medium", "voices": voices(),
                "kill_switch": "ctrl+alt+j", "answer_timeout_s": 10}
    return {"type": "snapshot", "status": {"state": state, "text": STATES.get(state, ""), "level": 0.4},
            "chat": [{"id": f"c{n}", "who": w, "text": t, "at": now - ago, "meta": meta} for n, (w, t, ago, meta) in enumerate(chat)],
            "tasks": tasks, "documents": documents, "activity": activity,
            "timers": [{"id": "timer1", "label": "tea", "total": 600, "left": 252}], "usage": usage,
            "health": {"cpu": 0.6, "ram_mb": 412, "system_cpu": 14, "system_ram": 86, "free_ram_gb": 2.2, "battery": 78, "plugged": False},
            "camera": {"on": True, "why": "preview", "reason": "showing you its picture", "greet": True, "lock": True, "pause": False, "hands": True, "hands_ready": True,
                       "preview": True, "face_known": True, "learned_at": now - 86400 * 1.5, "learning": -1, "hint": "", "problem": "", "problem_text": "", "lock_after_s": 60},
            "notebook": [{"id": f"n{n}", "about": about, "text": text, "at": now - 86400 * n} for n, (about, text) in enumerate((
                ("Name", "Asha Rao"), ("Birthday", "14 June 2001"), ("College", "City College, Pune"), ("Degree", "B.Sc. in Physics"), ("", "The spare key is with Rohan"),
                ("", "The Wi-Fi bill is due on the 5th of every month, and it can be paid online or at the shop next to the bakery")))],
            "people": [{"id": f"p{n}", "name": name, "mail": mail, "at": now} for n, (name, mail) in enumerate((
                ("Priya Nair", "priya.nair@example.com"), ("Rohan Mehta", "rohan@example.com"), ("Mum", "mum@example.com"), ("Professor Iyer", "r.iyer@citycollege.example")))],
            "settings": settings, "question": {"text": "Shut down the laptop?", "until": now + 7, "seconds": 10} if asking else None,
            "info": {"name": "Jarvis", "keys": {"groq": True, "cloudflare": False, "gemini": False, "openrouter": False, "gmail": False}, "pid": 0, "kill_switch": "ctrl+alt+j",
                     "answer_times": [1.2, 0.9, 1.4, 1.1, 0.0, 1.3], "documents_folder": str(folder)}}


def picture() -> dict:
    """What the camera might show: a drawn figure that points at something."""
    from PySide6.QtCore import QBuffer, QPointF, Qt
    from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter

    image = QImage(480, 360, QImage.Format.Format_RGB32)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    room = QLinearGradient(0, 0, 480, 360)
    room.setColorAt(0, QColor("#27384A"))
    room.setColorAt(1, QColor("#0E1722"))
    p.fillRect(image.rect(), room)
    for colour, shape in (("#1A2A3A", lambda: p.drawRect(20, 30, 110, 150)), ("#3E6C8C", lambda: p.drawRoundedRect(130, 250, 220, 160, 60, 60)),
                          ("#C99A78", lambda: p.drawEllipse(QPointF(240, 165), 56, 72)), ("#2A1D18", lambda: p.drawChord(180, 84, 120, 110, 0, 180 * 16)),
                          ("#C99A78", lambda: p.drawEllipse(QPointF(388, 250), 30, 36))):
        p.setBrush(QColor(colour))
        shape()
    p.end()
    memory = QBuffer()
    memory.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(memory, "JPG", 85)
    hand = [(.80, .78), (.76, .74), (.745, .70), (.75, .66), (.765, .64), (.775, .64), (.765, .55), (.76, .49), (.757, .43), (.80, .63), (.80, .58), (.797, .63),
            (.80, .67), (.825, .64), (.827, .60), (.82, .65), (.82, .68), (.847, .66), (.85, .63), (.842, .67), (.84, .69)]
    return {"type": "frame", "jpeg": base64.b64encode(bytes(memory.data())).decode(), "hand": [list(point) for point in hand], "sign": "point", "dark": "",
            "faces": [{"x": 0.375, "y": 0.25, "w": 0.25, "h": 0.42, "you": True, "facing": True}]}


class Demo(QObject):
    """Feeds the made-up data to the bridge, and makes the voice meter move."""

    def __init__(self, bridge, *, asking: bool = False, asleep: bool = False, state: str = "speaking"):
        super().__init__(bridge)
        self._bridge, self._state, self._t = bridge, state, 0.0
        rng = random.Random(4)
        bridge._cpu.extend(round(0.3 + rng.random() * 0.9 + (2.5 if 40 < i < 46 else 0), 2) for i in range(60))
        bridge._levels.extend(self._wave(i * 0.1) for i in range(-48, 0))
        if asleep:
            bridge._demo = False
            bridge.changed.emit()
            return
        bridge.receive(snapshot(asking=asking, state=state))
        bridge.receive(picture())
        self._timer = QTimer(self, interval=100, timeout=self._step)
        self._timer.start()

    @staticmethod
    def _wave(t: float) -> float:
        return max(0.0, min(1.0, 0.38 + 0.3 * math.sin(t * 7.1) * math.sin(t * 2.3) + 0.12 * math.sin(t * 17.0)))

    def _step(self) -> None:
        self._t += 0.1
        self._bridge.receive({"type": "status", "item": {"state": self._state, "text": STATES.get(self._state, ""), "level": self._wave(self._t)}})
