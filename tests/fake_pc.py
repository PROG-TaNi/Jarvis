"""A pretend laptop, so the tests can open, type, delete and shut down as much as they like."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from tools import guard, hardware, index, win
from tools.hardware import Battery, Playing
from tools.names import MAYBE, closeness
from tools.win import App, Element, Window

APPS = ("Notepad", "Google Chrome", "Comet", "Visual Studio Code", "Spotify", "File Explorer", "Settings", "Word", "Excel", "WhatsApp",
        "Calculator", "VLC media player", "VLC media player - reset preferences", "Uninstall Spotify", "Screenshots & Recordings", "Windows Terminal")
_EXE = {"Notepad": "notepad", "Google Chrome": "chrome", "Comet": "comet", "Visual Studio Code": "Code", "File Explorer": "explorer", "Word": "WINWORD",
        "Excel": "EXCEL", "Windows Terminal": "WindowsTerminal"}


class FakePC:
    """`did` lists what was done to it, such as "press ctrl+s" or "open https://...". """

    def __init__(self, home: Path):
        self.home, self.did = home, []
        self.open: list[Window] = []       # most recently used first
        self.element: Element | None = Element("Text editor", 50030, height=600)
        self.under_pointer: Element | None = Element("Photo", 50006)
        self.clipboard, self.clipboard_is_private, self.in_corner, self.refuses_focus = "", False, False, False
        self.sound, self.muted, self.light, self.wifi_on, self.song = 40, False, 60, True, Playing("Kesariya", "Arijit Singh", True)
        self.power, self._next = Battery(57, False, 130), 100
        self.locked, self.idle, self.pointer = False, 0.0, (500, 400)   # behind its lock screen? Seconds without a key or mouse
        self.accounts, self.has_comet, self.gmail_sends = ["me@gmail.com"], True, True   # signed in to Gmail in Comet
        self.classes: dict[int, str] = {}
        self.stays_open: set[int] = set()
        self.never_opens: set[str] = set()
        for name in ("Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music", "Pictures/Screenshots", "AppData/Local", "AppData/Roaming"):
            (home / name).mkdir(parents=True, exist_ok=True)

    @property
    def typed(self) -> str:
        """Everything that was typed, with Enter as a line break."""
        return "".join(d[5:] if d.startswith("type ") else "\n" if d in ("press enter", "press shift+enter") else "" for d in self.did)

    def window(self, app: str, title: str = "", hwnd: int | None = None, cls: str = "") -> Window:
        """Open a window and put it in front."""
        self._next += 1
        w = Window(hwnd or self._next, title or app, f"C:\\Program Files\\{_EXE.get(app, app)}.exe" if app else "")
        self.open.insert(0, w)
        self.classes[w.hwnd] = cls
        return w

    def file(self, name: str, text: str | bytes = "") -> Path:
        path = self.home / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        return path

    def install(self, monkeypatch) -> None:
        folders = {"home": self.home, "windows": Path("C:/Windows"), "program files": Path("C:/Program Files"), "program files (x86)": Path("C:/Program Files (x86)"),
                   "program data": Path("C:/ProgramData"), "app data": self.home / "AppData/Roaming", "local app data": self.home / "AppData/Local",
                   "screenshots": self.home / "Pictures/Screenshots",
                   **{n: self.home / n.title() for n in ("desktop", "documents", "downloads", "pictures", "videos", "music")}}

        def act(what: str, keyboard: bool = False) -> None:
            win.check_stop() if keyboard else win.check_halt()
            self.did.append(what)

        def focus(w: Window) -> bool:
            win.check_halt()
            if self.refuses_focus or w not in self.open:
                return False
            self.open.remove(w), self.open.insert(0, w)
            self.did.append(f"focus {w.title}")
            return True

        def close(w: Window) -> None:
            act(f"close {w.title}")
            if w.hwnd not in self.stays_open:
                self.open.remove(w)

        def type_characters(text: str, pace_s: float = 0) -> int:
            act(f"type {text}", True)
            return len(text)

        def run_app(app: App) -> None:
            act(f"run {app.name}")
            if app.name not in self.never_opens:
                self.window(app.name)

        def open_with(exe: str, address: str = "", flags: tuple = ()) -> None:
            """Gmail's new mail: the title says which account it's in."""
            program = Path(exe).stem
            act(" ".join(filter(None, ["open", program if program != "comet" else "", *flags, address])))
            if flags or "mail.google" not in address:
                self.window({"chrome": "Google Chrome", "comet": "Comet"}.get(program, program), f"{address or 'New Tab'} - {program}")
                return
            asked = parse_qs(urlsplit(address).query)
            account = next((a for a in self.accounts if a == asked.get("authuser", [self.accounts[0]])[0]), None)
            self.window("Comet", f"Compose Mail - {account} - Gmail - Comet" if account else "Sign in - Google Accounts - Comet")

        def press(keys: list[str]) -> None:
            act(f"press {'+'.join(keys)}", True)
            if keys == ["ctrl", "w"] and self.open and self.open[0].title.startswith("Compose"):
                self.open.pop(0)
            if keys == ["ctrl", "enter"] and self.open and self.open[0].title.startswith("Compose") and self.gmail_sends:
                self.open[0] = replace(self.open[0], title="Gmail - Comet")

        def shell_open(target: str) -> None:
            act(f"open {target}")
            self.window("Comet" if "://" in target else "File Explorer", target)

        def set_clipboard(text: str) -> None:
            act("set clipboard")
            self.clipboard = text

        def point_at(x: int, y: int) -> None:
            win.check_stop()
            self.pointer = x, y

        fakes = dict(
            windows=lambda: list(self.open), foreground=lambda: self.open[0] if self.open else None, own_window=lambda: 1,
            window_class=lambda w: self.classes.get(w.hwnd, ""), takes_typing=lambda w: True, is_open=lambda w: w in self.open, focus=focus, close=close,
            show=lambda w, how: act(f"{how} {w.title}"), snap=lambda w, side: act(f"snap {side} {w.title}"), visible_area=lambda w: (0, 0, 800, 600),
            press=press, browser_exe=lambda name: {"Comet": "C:\\comet.exe", "comet": "C:\\comet.exe" if self.has_comet else "", "Google Chrome": "C:\\chrome.exe", "Brave": "C:\\brave.exe", "Microsoft Edge": "C:\\msedge.exe"}.get(name, ""), open_with=open_with, type_characters=type_characters, click=lambda button="left", times=1: act(f"click {button} {times}", True),
            scroll=lambda n: act(f"scroll {n}", True), move_pointer=lambda dx, dy: act(f"move {dx} {dy}", True), pointer_in_corner=lambda: self.in_corner,
            get_clipboard=lambda: ("", True) if self.clipboard_is_private else (self.clipboard, False), set_clipboard=set_clipboard,
            focused_element=lambda: self.element, element_under_pointer=lambda: self.under_pointer, installed_apps=lambda: [App(n, n) for n in APPS], run_app=run_app,
            shell_open=shell_open, default_browser=lambda: "Comet", program_description=lambda exe: "",
            locked=lambda: self.locked, idle_seconds=lambda: self.idle, screen_size=lambda: (1920, 1080), pointer_at=lambda: self.pointer, point_at=point_at,
            window_app_id=lambda w: next((n for n in APPS if Path(w.exe).stem == _EXE.get(n, n)), ""), folder=lambda name: folders[name])
        for name, fake in fakes.items():
            monkeypatch.setattr(win, name, fake)

        async def wifi():
            return self.wifi_on

        async def set_wifi(on):
            act(f"wifi {on}")
            self.wifi_on = on
            return True

        async def media(action):
            act(f"media {action}")
            return self.song is not None

        async def now_playing():
            return self.song

        async def is_playing():
            return bool(self.song and self.song.playing)

        async def playing_in(program):
            return None

        self.page, self.tabs = ("", []), {}   # what the browser shows; the tabs of each window
        monkeypatch.setattr(win, "web_page", lambda w, longest=0: self.page)
        monkeypatch.setattr(win, "tabs", lambda w: [win.Piece("tab", t) for t in self.tabs.get(w.hwnd, [])])
        monkeypatch.setattr(win, "pick", lambda tab: act(f"pick {tab.name}"))
        monkeypatch.setattr(win, "into", lambda w, box: focus(w) and not act(f"into {box.name}"))
        self.in_mail, self.arriving, self.gmail_takes = {}, [], True   # the files in each new mail

        def read_page(w):
            if not w.title.startswith("Compose"):
                return "", []
            there = self.in_mail.get(w.hwnd, [])
            return w.title, [win.Piece("button", "Attach files"), *(win.Piece("group", f"Attachment: {n}. Press enter to view the attachment and delete to remove it") for n in there),
                             *(win.Piece("group", f"Uploading attachment: {n}. Press delete to cancel") for n in self.arriving)]

        def choose_files(w, files, wait_s=0):
            act(f"choose {', '.join(f.name for f in files)}")
            if self.gmail_takes:
                self.in_mail.setdefault(w.hwnd, []).extend(f.name for f in files)
            return True

        monkeypatch.setattr(win, "read_page", read_page)
        monkeypatch.setattr(win, "choose_files", choose_files)
        monkeypatch.setattr(win, "press_on", lambda w, piece: focus(w) and not act(f"press on {piece.name}", True))
        monkeypatch.setattr(win, "push", lambda piece: act(f"push {piece.name}"))
        hardware_fakes = dict(
            playing_in=playing_in,
            volume=lambda: (self.sound, self.muted), set_volume=lambda n: (act(f"volume {n}"), setattr(self, "sound", n)), set_mute=lambda on: (act(f"mute {on}"), setattr(self, "muted", on)),
            brightness=lambda: self.light, set_brightness=lambda n: (act(f"brightness {n}"), setattr(self, "light", n)), battery=lambda: self.power,
            load=lambda: {"cpu": 12.0, "ram_used": 9.4, "ram": 15.6, "disk_free": 210.0, "disk": 500.0}, networks=lambda: [("VirtualBox", False), ("Home", True)],
            wifi=wifi, set_wifi=set_wifi, media=media, now_playing=now_playing, is_playing=is_playing, screenshot=lambda file, area=None: (act(f"screenshot {area}"), file.write_bytes(b"png")),
            lock=lambda: (act("lock"), setattr(self, "locked", True)), sleep=lambda: self.did.append("sleep"), shut_down=lambda restart=False: self.did.append("restart" if restart else "shut down"))
        for name, fake in hardware_fakes.items():
            monkeypatch.setattr(hardware, name, fake)
        monkeypatch.setattr(index, "search", self._search)
        guard._protected_folders.cache_clear()

    def _search(self, name="", kind="", days=None, folder=None, limit=10):
        found = []
        for p in (folder or self.home).rglob("*"):
            if "AppData" in p.relative_to(self.home).parts or kind == "folder" and not p.is_dir() or kind == "file" and p.is_dir() or kind in index.KINDS and p.suffix not in index.KINDS[kind]:
                continue
            words = name.lower().split()
            if closeness(name, p.stem) >= MAYBE or not name or words and all(w in p.name.lower() for w in words):
                found.append(index.Found(p, datetime.fromtimestamp(p.stat().st_mtime), p.stat().st_size, p.is_dir()))
        return sorted(found, key=lambda f: closeness(name, f.path.stem), reverse=True)[:limit]
