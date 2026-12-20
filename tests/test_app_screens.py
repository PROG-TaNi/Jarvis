"""Every screen of the app loads without a single QML warning, in each state (drawn off-screen, with made-up data)."""
import os
import subprocess
import sys

import pytest

pytest.importorskip("PySide6.QtQuick")

from core.paths import ROOT


@pytest.mark.parametrize("args", [
    ["--page", "home"],
    ["--page", "tasks", "--asking", "--state", "asking"],
    ["--page", "settings", "--asleep", "--size", "1040x660"],
    ["--page", "settings", "--look", "mood"],
    ["--page", "camera", "--state", "idle", "--outdated"],
    ["--page", "guide", "--section", "keys", "--size", "1040x660"],
    ["--page", "notebook", "--size", "1040x660"],
], ids=["home", "tasks-asking", "settings-asleep-small", "settings-mood", "camera", "guide-small", "notebook-small"])
def test_the_app_draws_without_warnings(tmp_path, args):
    picture = tmp_path / "app.png"
    run = subprocess.run([sys.executable, str(ROOT / "app.pyw"), "--preview", str(picture), *args],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180, cwd=ROOT,
                         env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    assert run.returncode == 0, run.stderr[-2000:]
    assert "QML" not in run.stderr and "Error" not in run.stderr, run.stderr[-2000:]
    assert picture.stat().st_size > 100_000   # a real picture, not a blank window


_CLICK = """
import sys
from PySide6.QtCore import QPoint, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtTest import QTest
import ui.app.bridge as module
from ui.app.demo import snapshot
from ui.app.frames import CameraPictures
from ui.app.main import QML
from ui.app.sphere import register

register()
app = QGuiApplication([])
module.QDesktopServices = type("Desktop", (), {"openUrl": staticmethod(lambda url: print("OPENED", url.toString()))})
bridge, engine = module.Bridge(demo=True), QQmlApplicationEngine()
engine.addImageProvider("camera", CameraPictures(bridge))
for name, value in {"bridge": bridge, "previewMode": True, "startPage": 0, "startSection": "", "startWidth": 1280, "startHeight": 780}.items():
    engine.rootContext().setContextProperty(name, value)
engine.load(QUrl.fromLocalFile(str(QML / "Main.qml")))
window = engine.rootObjects()[0]
bridge.receive(snapshot())
window.show()
QTest.qWait(300)

def signs(item):
    return ([item] if item.objectName() == "limitAlert" and item.isVisible() else []) + [s for c in item.childItems() for s in signs(c)]

found = signs(window.contentItem())
print("SIGNS", len(found))
at = found[0].mapToScene(found[0].boundingRect().center())
QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(round(at.x()), round(at.y())))
QTest.qWait(50)
"""


def test_clicking_the_warning_sign_opens_the_key_page():
    run = subprocess.run([sys.executable, "-c", _CLICK], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, cwd=ROOT,
                         env={**os.environ, "PYTHONUTF8": "1", "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_CONTROLS_STYLE": "Basic", "QT_QUICK_BACKEND": "software"})
    assert "SIGNS 1" in run.stdout and "OPENED https://console.groq.com/keys" in run.stdout, run.stdout[-500:] + run.stderr[-2000:]
