"""Jarvis's desktop pet: the golden orb, always on top of your other windows, where you put it.

It's a program of its own, so it works without the app's window. It shows what Jarvis is doing and takes your clicks, your words
and the files you drop on it. Jarvis starts it when the switch "Desktop pet" is on.

    .venv\\Scripts\\pythonw pet.pyw                 the pet
    .venv\\Scripts\\python pet.pyw --demo           made-up data, without Jarvis
    .venv\\Scripts\\python pet.pyw --preview F.png  draw it off-screen into a picture, and quit
"""
from __future__ import annotations

import argparse
import getpass
import json
import logging
import os
import sys
import time
from pathlib import Path

from core.paths import DATA

log = logging.getLogger("jarvis.pet")

FILE = DATA / "pet.json"
SMALLEST, NORMAL, BIGGEST = 80, 140, 280
ROOM = 1.6           # the window is this much bigger than the sphere, for its rings, its glow and its jumps
_ROOM_BEFORE = 1.36  # in files without "room"
_LISTEN = (".mp3", ".m4a", ".wav", ".opus", ".ogg", ".flac", ".mp4", ".mkv", ".mov", ".webm", ".aac")


def load(file: Path = FILE) -> dict:
    """Where it stands, how big it is, and whether it shows Jarvis's words."""
    try:
        d = json.loads(file.read_text(encoding="utf-8"))
        size = min(max(int(d.get("size", NORMAL)), SMALLEST), BIGGEST)
        more = round((ROOM - float(d.get("room", _ROOM_BEFORE))) * size / 2)   # the window has grown since: keep the middle where it was
        place = (int(d["x"]) - more, int(d["y"]) - more) if "x" in d and "y" in d else None
        return {"place": place, "size": size, "talks": bool(d.get("talks", True))}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return {"place": None, "size": NORMAL, "talks": True}


def save(place, size: int, talks: bool, file: Path = FILE) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    temp = file.with_suffix(".tmp")
    temp.write_text(json.dumps({"x": place[0], "y": place[1], "size": size, "talks": talks, "room": ROOM}), encoding="utf-8")
    os.replace(temp, file)


def fit_on_screen(place, side: int, screens: list[tuple[int, int, int, int]]) -> tuple[int, int]:
    """The same place, if its middle is still on one of the screens (x, y, width, height). Else the lower right corner of the first one."""
    if place:
        x, y = place[0] + side / 2, place[1] + side / 2
        if any(sx <= x < sx + w and sy <= y < sy + h for sx, sy, w, h in screens):
            return place
    sx, sy, w, h = screens[0]
    return sx + w - side - 24, sy + h - side - 24


def request(words: str, files: list[str]) -> str:
    """What Jarvis is told when files were dropped on the pet: your words, and which files they are about."""
    if not files:
        return words.strip()
    names = "; ".join(f'"{f}"' for f in files)
    return f"{words.strip().rstrip('.')} ({'the file' if len(files) == 1 else 'the files'}: {names})"


def offers(files: list[str]) -> list[dict]:
    """Quick choices for what was dropped. One that ends in a space is only the beginning of a sentence."""
    if any(Path(f).is_dir() for f in files):
        return []
    if all(f.lower().endswith(_LISTEN) for f in files):
        return [{"label": "What's said in it?", "words": "Listen to this and tell me what's said in it"}, {"label": "Mail it", "words": "Mail this to "}]
    return [{"label": "Summarise", "words": "Summarise this"}, {"label": "Mail it", "words": "Mail this to "}]


def reaction(old: str | None, new: str) -> str:
    """How the pet reacts when a task goes from one status to another: "done", "sorry" or nothing."""
    if old == new or old not in ("running", "waiting"):
        return ""
    return {"done": "done", "failed": "sorry", "refused": "sorry"}.get(new, "")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="pet.pyw", description="Jarvis's desktop pet")
    ap.add_argument("--demo", action="store_true", help="show made-up data, without Jarvis")
    ap.add_argument("--preview", type=Path, metavar="PNG", help="draw it into this picture and quit")
    ap.add_argument("--state", default="idle", help="demo: what Jarvis is doing")
    ap.add_argument("--asking", action="store_true", help="demo: Jarvis is asking a question")
    ap.add_argument("--asleep", action="store_true", help="demo: Jarvis isn't running")
    ap.add_argument("--seconds", type=float, default=0, help="quit by itself after this time")
    args = ap.parse_args(argv)
    if sys.stdout is None or sys.stderr is None:   # started without a console (pythonw)
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    preview, pretend = args.preview is not None, args.demo or args.preview is not None
    if not pretend:
        from ui.app.main import _log_to_file

        _log_to_file()
    os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"   # for the sphere: more threads would only keep more of the processor awake
    os.environ.setdefault("QT_QUICK_BACKEND", "software")   # so small a picture needs no graphics chip: half the memory, and less heat

    from PySide6.QtCore import Property, QObject, QPointF, Qt, QTimer, QUrl, Signal, Slot
    from PySide6.QtGui import QCursor, QFont, QGuiApplication, QIcon
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow

    from ui.app import winfx
    from ui.app.bridge import Bridge
    from ui.app.main import ICON, QML
    from ui.app.sphere import register

    register()
    winfx.app_id("Jarvis.Assistant")
    QQuickWindow.setDefaultAlphaBuffer(True)
    app = QGuiApplication([sys.argv[0]])
    app.setApplicationName("Jarvis pet")
    app.setWindowIcon(QIcon(str(ICON)))
    app.setFont(QFont("Segoe UI Variable Text", 10))
    app.setQuitOnLastWindowClosed(False)

    server = None
    if not pretend:
        name = f"jarvis-pet-{getpass.getuser()}"
        other = QLocalSocket()
        other.connectToServer(name)
        if other.waitForConnected(400):   # there is one already: it says hello instead
            other.write(b"hello\n")
            other.flush()
            other.waitForBytesWritten(400)
            return 0
        QLocalServer.removeServer(name)
        server = QLocalServer()
        server.listen(name)

    class Pet(QObject):
        """What the pet's windows can't do in QML."""
        changed = Signal()
        reacted = Signal(str)        # "done", "sorry", "hello"
        typingWanted = Signal()

        def __init__(self, bridge: Bridge, parent=None):
            super().__init__(parent)
            self._bridge, kept = bridge, load() if not pretend else load(Path("-"))
            self._size, self._talks = kept["size"], kept["talks"]
            self._files: list[str] = []
            self._status: dict[str, str] = {}
            self._was_on = False
            self.window = None
            self._later = QTimer(self, interval=500, singleShot=True, timeout=self._save)
            self._on_top = QTimer(self, interval=3000, timeout=self._stay_on_top)
            app.screenRemoved.connect(lambda screen: QTimer.singleShot(800, self._back_on_screen))
            bridge.changed.connect(self._look_at_jarvis)
            self.place = fit_on_screen(kept["place"], self.side, self._screens())

        @staticmethod
        def _screens() -> list[tuple[int, int, int, int]]:
            first = QGuiApplication.primaryScreen()
            return [(g.x(), g.y(), g.width(), g.height()) for s in sorted(QGuiApplication.screens(), key=lambda s: s != first) for g in [s.availableGeometry()]]

        @property
        def side(self) -> int:
            return round(self._size * ROOM)

        @Property(int, notify=changed)
        def size(self) -> int:
            return self._size

        @Property(bool, notify=changed)
        def talks(self) -> bool:
            return self._talks

        @Property("QVariantList", notify=changed)
        def files(self) -> list:
            return [Path(f).name for f in self._files]

        @Property("QVariantList", notify=changed)
        def offers(self) -> list:
            return offers(self._files) if self._files else []

        @Property(float, notify=changed)
        def timerShare(self) -> float:
            """How much of the next timer is left, from 1 to 0; -1 if there is none."""
            running = [t for t in bridge.timers.items() if t.get("total")]
            t = min(running, key=lambda t: t.get("remaining") or 0, default=None)
            return max(0.0, min(1.0, (t.get("remaining") or 0) / t["total"])) if t else -1.0

        @Slot(result=QPointF)
        def pointer(self) -> QPointF:
            return QPointF(QCursor.pos())

        def appear(self, window) -> None:
            self.window = window
            window.setPosition(*self.place)
            self._stay_on_top()
            self._on_top.start()

        def _stay_on_top(self) -> None:
            if self.window and not preview:
                winfx.keep_on_top(int(self.window.winId()))

        def _back_on_screen(self) -> None:
            if self.window:
                self.window.setPosition(*fit_on_screen((self.window.x(), self.window.y()), self.side, self._screens()))

        @Slot()
        def moved(self) -> None:
            self._later.start()

        @Slot(int)
        def grow(self, step: int) -> None:
            """Bigger or smaller, around the same middle."""
            size = min(max(self._size + step, SMALLEST), BIGGEST)
            if size != self._size:
                before, self._size = self.side, size
                shift = (before - self.side) // 2
                self.window.setPosition(self.window.x() + shift, self.window.y() + shift)
                self.changed.emit()
                self._later.start()

        def _save(self) -> None:
            if self.window and not pretend:
                try:
                    save((self.window.x(), self.window.y()), self._size, self._talks)
                except OSError as e:
                    log.warning("could not save where the pet stands: %s", e)

        # --- what Jarvis is doing ---------------------------------------------------------------------

        def _look_at_jarvis(self) -> None:
            for t in bridge.tasks.items():
                if (how := reaction(self._status.get(t["id"]), t.get("status", ""))):
                    self.reacted.emit(how)
                self._status[t["id"]] = t.get("status", "")
            on = bridge.settings.get("pet")
            if bridge.connected and not pretend:
                if self._was_on and on is False:   # switched off in the app, by voice or in the menu by the clock
                    self._save()
                    app.quit()
                self._was_on = self._was_on or on is True
            self.changed.emit()

        # --- what you give it -----------------------------------------------------------------------------

        @Slot("QVariantList")
        def take(self, urls) -> None:
            """Files were dropped on it."""
            self._files = [u.toLocalFile() for u in (QUrl(x) for x in urls) if u.isLocalFile()][:5]
            self._files = [str(Path(f)) for f in self._files]
            self.changed.emit()

        @Slot()
        def letGo(self) -> None:
            self._files = []
            self.changed.emit()

        @Slot(str)
        def ask(self, words: str) -> None:
            if words.strip():
                bridge.say(request(words, self._files))
            self.letGo()

        @Slot()
        def openApp(self) -> None:
            if not pretend:
                from ui.launch import start_app

                winfx.let_others_take_focus()
                start_app()   # if it's open already, it comes forward

        @Slot()
        def hide(self) -> None:
            """Switched off in its own menu, until you switch it on again."""
            self._save()
            if bridge.connected:
                bridge.setSetting("app.pet", False)
            elif not pretend:
                from core.config import load_config
                from core.paths import ROOT
                from core.settings import Settings

                Settings(load_config(ROOT / "config.yaml"), DATA / "settings.json").change("app.pet", False)
            QTimer.singleShot(300, app.quit)

        @Slot()
        def menu(self) -> None:
            on, paused = bridge.connected, bridge.state == "paused"
            picked = winfx.menu(int(self.window.winId()), [
                ("talk", "Talk" if on else "Wake Jarvis up", True), ("type", "Type to Jarvis", on), ("stop", "Stop what it's doing", on), None,
                ("pause", "Start listening again" if paused else "Pause listening", on), ("words", "Show what Jarvis says", self._talks), ("open", "Open the app", True), None,
                ("bigger", "Bigger", self._size < BIGGEST), ("smaller", "Smaller", self._size > SMALLEST), ("hide", "Hide the pet", True)], checked={"words"} if self._talks else set(), greyed_out=("type", "stop", "pause", "bigger", "smaller"))
            do = {"talk": bridge.talk if on else bridge.wake, "type": self.typingWanted.emit, "stop": bridge.stop, "pause": lambda: bridge.pause(not paused), "words": self._toggle_words,
                  "open": self.openApp, "bigger": lambda: self.grow(30), "smaller": lambda: self.grow(-30), "hide": self.hide}.get(picked)
            if do:
                do()

        def _toggle_words(self) -> None:
            self._talks = not self._talks
            self.changed.emit()
            self._save()

    bridge = Bridge(demo=pretend, start_jarvis=False, name="jarvis-pet")
    engine = QQmlApplicationEngine()
    problems: list[str] = []

    def warned(warnings) -> None:
        for w in warnings:
            problems.append(w.toString())
            log.warning("QML: %s", w.toString())
    engine.warnings.connect(warned)
    pet = Pet(bridge)
    context = engine.rootContext()
    context.setContextProperty("bridge", bridge)
    context.setContextProperty("pet", pet)
    context.setContextProperty("previewMode", preview)
    engine.load(QUrl.fromLocalFile(str(QML / "Pet.qml")))
    if not engine.rootObjects():
        log.error("the pet could not be made: %s", problems)
        print("\n".join(problems), file=sys.stderr)
        return 1
    window = engine.rootObjects()[0]
    pet.appear(window)
    window.show()
    if server is not None:
        def knocked() -> None:
            while (socket := server.nextPendingConnection()) is not None:
                socket.disconnected.connect(socket.deleteLater)
                pet.reacted.emit("hello")
        server.newConnection.connect(knocked)

        def renew() -> None:
            from ui.launch import start_pet

            pet._save()
            server.close()   # or the new one would find this one, and leave
            start_pet()
            app.quit()
        bridge.renew.connect(renew, Qt.ConnectionType.SingleShotConnection)
    if pretend:
        from ui.app.demo import Demo

        Demo(bridge, asking=args.asking, asleep=args.asleep, state=args.state)
    if args.seconds:
        import psutil

        me, began = psutil.Process(), (time.perf_counter(), sum(psutil.Process().cpu_times()[:2]))

        def end() -> None:
            used = (sum(me.cpu_times()[:2]) - began[1]) / (time.perf_counter() - began[0])
            print(f"{args.state}: {used / psutil.cpu_count() * 100:.2f}% of the processor, {me.memory_info().rss / 1e6:.0f} MB ({me.memory_info().private / 1e6:.0f} MB its own)")
            app.quit()
        QTimer.singleShot(round(args.seconds * 1000), end)
    if preview:
        def grab() -> None:
            window.grabWindow().save(str(args.preview))
            bubble = window.findChild(QObject, "bubble")
            if bubble and bubble.isVisible():
                bubble.grabWindow().save(str(args.preview.with_name(args.preview.stem + "-bubble.png")))
            for p in problems:
                print("QML:", p, file=sys.stderr)
            app.quit()
        QTimer.singleShot(1500, grab)
    return app.exec()
