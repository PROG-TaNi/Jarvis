"""The desktop pet: where it stands, how it reacts, what it passes on to Jarvis, and that it draws without a warning."""
import asyncio
import json
import os
import subprocess
import sys

import pytest

from brain import intents
from core.paths import ROOT
from core.settings import Settings
from tests.test_link import running  # noqa: F401
from tests.test_notebook import world  # noqa: F401
from ui.app import pet


def test_it_comes_back_where_you_left_it(tmp_path):
    file = tmp_path / "pet.json"
    assert pet.load(file) == {"place": None, "size": pet.NORMAL, "talks": True}
    pet.save((900, 120), 190, False, file)
    assert pet.load(file) == {"place": (900, 120), "size": 190, "talks": False}
    file.write_text('{"x": 5, "y": 6, "size": 9999}', encoding="utf-8")
    assert pet.load(file) == {"place": (5 - 34, 6 - 34), "size": pet.BIGGEST, "talks": True}     # from before the window grew: its middle stays where it was
    for broken in ("", "[]", '{"x": "left", "y": 1}', '{"size": null}'):
        file.write_text(broken, encoding="utf-8")
        assert pet.load(file)["place"] is None


def test_it_never_ends_up_where_you_cannot_see_it():
    laptop, second = (0, 0, 1536, 816), (1536, 0, 1920, 1040)
    assert pet.fit_on_screen((2000, 300), 190, [laptop, second]) == (2000, 300)
    assert pet.fit_on_screen((2000, 300), 190, [laptop]) == (1536 - 190 - 24, 816 - 190 - 24)     # the second screen was unplugged
    assert pet.fit_on_screen((-40, -40), 190, [laptop]) == (-40, -40)                             # half over the edge is where you put it
    assert pet.fit_on_screen(None, 190, [laptop]) == (1322, 602)


def test_what_jarvis_is_told_about_dropped_files():
    assert pet.request(" open downloads ", []) == "open downloads"
    assert pet.request("Summarise this.", [r"C:\a b\notes.pdf"]) == 'Summarise this (the file: "C:\\a b\\notes.pdf")'
    assert pet.request("Mail this to rohan@example.com", [r"C:\a.pdf", r"C:\b.jpg"]) == 'Mail this to rohan@example.com (the files: "C:\\a.pdf"; "C:\\b.jpg")'


def test_what_it_offers_fits_the_file(tmp_path):
    assert [o["label"] for o in pet.offers([r"C:\notes.pdf"])] == ["Summarise", "Mail it"]
    assert [o["label"] for o in pet.offers([r"C:\class.M4A"])] == ["What's said in it?", "Mail it"]
    assert pet.offers([str(tmp_path)]) == []


@pytest.mark.parametrize("old, new, how", [("running", "done", "done"), ("waiting", "done", "done"), ("running", "failed", "sorry"), ("running", "stopped", ""), (None, "done", ""), ("done", "done", "")])
def test_its_mood_after_a_task(old, new, how):
    assert pet.reaction(old, new) == how


async def test_the_pet_is_not_the_app(running):  # noqa: F811
    """Else "open your app" would only tell the pet, and no window would come."""
    link, hub, info = running
    reader, writer = await asyncio.open_connection("127.0.0.1", link.port)
    writer.write((json.dumps({"hello": info["token"], "app": "jarvis-pet"}) + "\n").encode())
    assert json.loads(await asyncio.wait_for(reader.readline(), 3))["type"] == "snapshot"
    assert link.clients == 0 and hub.connected.is_set()
    hub.send({"type": "state", "state": "thinking"})
    assert json.loads(await asyncio.wait_for(reader.readline(), 3))["state"] == "thinking"
    writer.close()


@pytest.mark.parametrize("text, show", [("show the pet", True), ("turn on the desktop pet", True), ("hide your pet", False), ("turn the desktop pet off", False), ("pet chhupao", False), ("पेट दिखाओ", True), ("close the golden orb", False)])
def test_by_voice(ctx, text, show):
    assert [(c.name, c.args) for c in intents.match(text, ctx)] == [("desktop_pet", {"show": show})]


async def test_the_switch(world, ctx, cfg, tmp_path):  # noqa: F811
    ctx.settings = Settings(cfg, tmp_path / "settings.json")
    heard = []
    ctx.settings.on_change = lambda key, value: heard.append((key, value))
    assert await world.say("show the desktop pet") == ["Here I am. Put me wherever you like."] and cfg.get("app.pet") is True and ctx.settings.public()["pet"] is True
    await world.say("hide the desktop pet")
    assert cfg.get("app.pet") is False and world.asked == [] and world.brain.requests == []


def _run(code_or_args, **env):
    return subprocess.run([sys.executable, *code_or_args], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, cwd=ROOT,
                          env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", **env})


@pytest.mark.parametrize("args", [["--state", "speaking"], ["--state", "asking", "--asking"], ["--asleep"]], ids=["speaking", "asking", "asleep"])
def test_it_draws_without_warnings_on_a_see_through_window(tmp_path, args):
    pytest.importorskip("PySide6.QtQuick")
    from PySide6.QtGui import QImage

    picture = tmp_path / "pet.png"
    run = _run([str(ROOT / "pet.pyw"), "--preview", str(picture), *args])
    assert run.returncode == 0 and "QML" not in run.stderr and "Error" not in run.stderr, run.stderr[-2000:]
    image = QImage(str(picture))
    middle = image.pixelColor(image.width() // 2, image.height() // 2)
    assert image.pixelColor(1, 1).alpha() < 12 and middle.alpha() > 20
    assert (tmp_path / "pet-bubble.png").exists() == (args != ["--asleep"])


_USE = """
import sys
from PySide6.QtCore import QObject, QPoint, QPointF, Property, QMimeData, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest
from ui.app.bridge import Bridge
from ui.app.demo import snapshot
from ui.app.main import QML
from ui.app.sphere import register

register()
app = QGuiApplication([])
bridge = Bridge(demo=True)
bridge._send = lambda message: print("SENT", message)

class Pet(QObject):
    changed = Signal(); reacted = Signal(str); typingWanted = Signal()
    size = Property(int, lambda s: 140, notify=changed); talks = Property(bool, lambda s: True, notify=changed)
    files = Property("QVariantList", lambda s: [], notify=changed); offers = Property("QVariantList", lambda s: [], notify=changed)
    timerShare = Property(float, lambda s: -1.0, notify=changed)
    @Slot(result=QPointF)
    def pointer(self): return QPointF(0, 0)
    @Slot()
    def moved(self): print("MOVED")
    @Slot()
    def menu(self): print("MENU")
    @Slot()
    def letGo(self): pass
    @Slot(int)
    def grow(self, step): print("GROW", step)
    @Slot(str)
    def ask(self, words): print("ASKED", words)

pet, engine = Pet(), QQmlApplicationEngine()
for name, value in {"bridge": bridge, "pet": pet, "previewMode": False}.items():
    engine.rootContext().setContextProperty(name, value)
engine.load(QUrl.fromLocalFile(str(QML / "Pet.qml")))
window = engine.rootObjects()[0]
box = window.findChild(QObject, "box")
bridge.receive(snapshot())
window.setPosition(200, 200); window.show()
bubble = window.findChild(QObject, "bubble")
QTest.qWait(900); print("OLD WORDS", bubble.property("words") == "" and bridge.lastLine != {})
bridge.receive({"type": "chat", "item": {"id": 99, "who": "jarvis", "text": "It is four o'clock.", "at": 1}}); QTest.qWait(50); print("NEW WORDS", bubble.property("words"), bubble.isVisible())
left, right, none, middle = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(112, 112)
print("FOCUS", bool(window.flags() & Qt.WindowType.WindowDoesNotAcceptFocus), bool(window.flags() & Qt.WindowType.WindowStaysOnTopHint))
QTest.mouseClick(window, left, none, middle); QTest.qWait(400); print("BOX", box.isVisible())
QTest.mouseClick(window, right, none, middle); QTest.qWait(50)
before = window.x()
QTest.mousePress(window, left, none, middle); QTest.mouseMove(window, middle + QPoint(30, 0)); QTest.qWait(30); QTest.mouseRelease(window, left, none, middle + QPoint(30, 0)); QTest.qWait(400)
print("DRAGGED", window.x() > before)
QTest.mouseClick(window, left, none, middle); QTest.qWait(40); QTest.mouseClick(window, left, none, middle); QTest.qWait(150); print("BOX", box.isVisible())
for letter in "hello": QTest.keyClick(box, letter)
QTest.keyClick(box, Qt.Key.Key_Return); QTest.qWait(50); print("BOX", box.isVisible())
"""


def test_click_drag_menu_and_typing():
    pytest.importorskip("PySide6.QtQuick")
    run = _run(["-c", _USE], QT_QPA_PLATFORM="offscreen", QT_QUICK_CONTROLS_STYLE="Basic", QT_QUICK_BACKEND="software")
    lines = [line for line in run.stdout.splitlines() if line.split()[0] in ("OLD", "NEW", "FOCUS", "SENT", "BOX", "MENU", "MOVED", "DRAGGED", "ASKED")]
    assert lines == ["OLD WORDS True", "NEW WORDS It is four o'clock. True", "FOCUS True True", "SENT {'cmd': 'talk'}", "BOX False", "MENU", "MOVED", "DRAGGED True", "BOX True", "ASKED hello", "BOX False"], run.stdout[-1500:] + run.stderr[-2000:]
