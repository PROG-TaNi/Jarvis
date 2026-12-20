"""Jarvis's window. Opening or closing it never stops Jarvis: it only shows what Jarvis is doing, and lets you
type, answer its questions, and change settings.

    .venv\\Scripts\\pythonw app.pyw                 the app (it starts Jarvis too, if Jarvis isn't running)
    .venv\\Scripts\\python app.pyw --demo           made-up data, without Jarvis
    .venv\\Scripts\\python app.pyw --preview F.png  draw the window off-screen into a picture, and quit
"""
from __future__ import annotations

import argparse
import getpass
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from core.paths import LOGS, ROOT

QML = Path(__file__).resolve().parent / "qml"
ICON = ROOT / "ui" / "assets" / "jarvis.ico"
PAGES = ["home", "tasks", "documents", "activity", "camera", "settings", "guide", "notebook"]
log = logging.getLogger("jarvis.app")


def _log_to_file() -> None:
    LOGS.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(LOGS / "app.log", maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="app.pyw", description="Jarvis's window")
    ap.add_argument("--demo", action="store_true", help="show made-up data, without Jarvis")
    ap.add_argument("--preview", type=Path, metavar="PNG", help="draw the window into this picture and quit")
    ap.add_argument("--page", choices=PAGES, default="home")
    ap.add_argument("--section", default="", help="which part of the guide to show")
    ap.add_argument("--size", default="1280x780", help="width x height, e.g. 1280x780")
    ap.add_argument("--state", default="speaking", help="demo: what Jarvis is doing")
    ap.add_argument("--asking", action="store_true", help="demo: Jarvis is asking a question")
    ap.add_argument("--outdated", action="store_true", help="demo: Jarvis has changed since it was started")
    ap.add_argument("--asleep", action="store_true", help="demo: Jarvis isn't running")
    ap.add_argument("--look", default="one", choices=["one", "mood", "day"], help="demo: what Jarvis's colour follows")
    ap.add_argument("--no-glass", action="store_true", help="no blurred desktop behind the window")
    args = ap.parse_args(argv)
    if sys.stdout is None or sys.stderr is None:   # started without a console (pythonw)
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    if args.preview is None:   # a preview is a check, not something to keep a record of
        _log_to_file()
    os.environ["QT_QUICK_CONTROLS_STYLE"] = "Basic"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"   # for the sphere: more threads would only keep more of the processor awake

    from PySide6.QtCore import Qt, QTimer, QUrl
    from PySide6.QtGui import QFont, QGuiApplication, QIcon
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow

    from ui.app import winfx
    from ui.app.bridge import Bridge
    from ui.app.frames import CameraPictures
    from ui.app.sphere import register
    from ui.launch import APP_ID, pythonw

    register()
    preview = args.preview is not None
    winfx.app_id(APP_ID)
    QQuickWindow.setDefaultAlphaBuffer(True)
    app = QGuiApplication([sys.argv[0]])
    app.setApplicationName("Jarvis")
    app.setApplicationDisplayName("Jarvis")
    app.setWindowIcon(QIcon(str(ICON)))
    app.setFont(QFont("Segoe UI Variable Text", 10))

    server = None
    if not (preview or args.demo):
        name = f"jarvis-app-{getpass.getuser()}"
        other = QLocalSocket()
        other.connectToServer(name)
        if other.waitForConnected(400):   # the app is open already: bring that one forward instead
            winfx.let_others_take_focus()
            other.write(b"show\n")
            other.flush()
            other.waitForBytesWritten(400)
            return 0
        QLocalServer.removeServer(name)
        server = QLocalServer()
        server.listen(name)

    bridge = Bridge(demo=args.demo or preview)
    engine = QQmlApplicationEngine()
    problems: list[str] = []

    def warned(warnings) -> None:
        for w in warnings:
            problems.append(w.toString())
            log.warning("QML: %s", w.toString())
    engine.warnings.connect(warned)
    engine.addImageProvider("camera", CameraPictures(bridge))
    width, height = (int(n) for n in args.size.lower().split("x"))
    context = engine.rootContext()
    context.setContextProperty("bridge", bridge)
    context.setContextProperty("previewMode", preview)
    context.setContextProperty("startPage", PAGES.index(args.page))
    context.setContextProperty("startSection", args.section)
    context.setContextProperty("startWidth", width)
    context.setContextProperty("startHeight", height)
    engine.setInitialProperties({"visible": False})   # first its icon, then the window
    engine.load(QUrl.fromLocalFile(str(QML / "Main.qml")))
    if not engine.rootObjects():
        log.error("the window could not be made: %s", problems)
        print("\n".join(problems), file=sys.stderr)
        return 1
    window = engine.rootObjects()[0]
    if not preview:
        winfx.taskbar_button(int(window.winId()), APP_ID, "Jarvis", ICON, f'"{pythonw()}" "{ROOT / "app.pyw"}"')
    window.show()

    def bring_forward() -> None:
        window.showNormal() if window.visibility() == window.Visibility.Minimized else window.show()
        window.raise_()
        window.requestActivate()
        winfx.to_front(int(window.winId()))
    bridge.showRequested.connect(bring_forward)
    bridge.hideRequested.connect(app.quit)
    if server is not None:
        def knocked() -> None:
            while (socket := server.nextPendingConnection()) is not None:
                socket.readyRead.connect(bring_forward)
                socket.disconnected.connect(socket.deleteLater)
        server.newConnection.connect(knocked)

        def renew() -> None:
            from ui.launch import start_app

            server.close()   # or the new one would find this one, and leave
            start_app()
            app.quit()
        bridge.renew.connect(renew, Qt.ConnectionType.SingleShotConnection)

    if args.demo or preview:
        from ui.app.demo import Demo

        window.setProperty("demo", Demo(bridge, asking=args.asking, asleep=args.asleep, state=args.state))
        bridge._outdated = args.outdated
        bridge.setSetting("look.follow", args.look)
        bridge.changed.emit()
    if not (preview or args.no_glass):
        window.setProperty("glass", winfx.glass(int(window.winId())))
    if preview:
        def grab() -> None:
            window.grabWindow().save(str(args.preview))
            for p in problems:
                print("QML:", p, file=sys.stderr)
            app.quit()
        QTimer.singleShot(2200, grab)
    return app.exec()
