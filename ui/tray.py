"""Jarvis's icon next to the clock. Click it to open the app; right-click it for the menu.

It runs on its own thread with a plain Windows message loop, so it costs next to nothing.
"""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Callable

log = logging.getLogger("jarvis.tray")

_ICON_MESSAGE = 0x0400 + 20   # WM_USER + 20: something happened to the icon
_UPDATE = 0x0400 + 21         # WM_USER + 21: show the latest state
_OPEN, _PAUSE, _STOP, _QUIT, _PET = 1001, 1002, 1003, 1004, 1005
_CAMERA = {1010: ("hands", "Hand control"), 1011: ("lock", "Lock when I leave"), 1012: ("pause", "Pause when I look away"), 1013: ("greet", "Greet me when I sit down")}
_CAMERA_OFF = 1019


class Tray(threading.Thread):
    def __init__(self, icons: dict[str, Path], *, on_open: Callable[[], None], on_pause: Callable[[bool], None],
                 on_stop: Callable[[], None], on_quit: Callable[[], None], hotkey: str = "",
                 on_camera: Callable[[str, bool], None] | None = None, camera_on: Callable[[str], bool] = lambda feature: False,
                 on_pet: Callable[[bool], None] | None = None, pet_on: Callable[[], bool] = lambda: False):
        super().__init__(name="tray", daemon=True)
        self._files = icons            # "ready", "busy", "paused"
        self._on = {"open": on_open, "pause": on_pause, "stop": on_stop, "quit": on_quit, "camera": on_camera, "pet": on_pet}
        self._camera_on, self._pet_on = camera_on, pet_on
        self._hotkey = hotkey
        self._state, self._tip, self.paused = "ready", "Jarvis", False
        self._ready = threading.Event()
        self.hwnd = None
        self._icons: dict = {}

    def begin(self) -> bool:
        self.start()
        return self._ready.wait(5) and self.hwnd is not None

    def show(self, state: str, tip: str) -> None:
        """state: "ready", "busy" or "paused". Safe from any thread."""
        if (state, tip) != (self._state, self._tip):
            self._state, self._tip = state, tip
            self._post(_UPDATE)

    def close(self) -> None:
        import win32con

        self._post(win32con.WM_CLOSE)
        self.join(2)

    def _post(self, message: int) -> None:
        import win32gui

        if self.hwnd:
            try:
                win32gui.PostMessage(self.hwnd, message, 0, 0)
            except Exception:  # noqa: BLE001  (the window is already gone)
                pass

    # --- the tray thread ---------------------------------------------------------------------

    def run(self) -> None:
        import win32api
        import win32con
        import win32gui

        try:
            instance = win32api.GetModuleHandle(None)
            self._restarted = win32gui.RegisterWindowMessage("TaskbarCreated")
            wc = win32gui.WNDCLASS()
            wc.hInstance, wc.lpszClassName = instance, "JarvisTray"
            wc.lpfnWndProc = {_ICON_MESSAGE: self._clicked, win32con.WM_COMMAND: self._command, _UPDATE: self._update,
                              self._restarted: lambda *a: self._add(), win32con.WM_DESTROY: self._destroyed}
            try:
                win32gui.RegisterClass(wc)
            except win32gui.error:
                pass   # registered by an earlier tray in this process
            self.hwnd = win32gui.CreateWindow("JarvisTray", "Jarvis", win32con.WS_OVERLAPPED, 0, 0, 0, 0, 0, 0, instance, None)
            for name, file in self._files.items():
                self._icons[name] = win32gui.LoadImage(0, str(file), win32con.IMAGE_ICON, 0, 0,
                                                       win32con.LR_LOADFROMFILE | win32con.LR_DEFAULTSIZE)
            self._add()
        except Exception:  # noqa: BLE001  (Jarvis works without its icon)
            log.exception("could not add the tray icon")
            self.hwnd = None
            self._ready.set()
            return
        self._ready.set()
        win32gui.PumpMessages()

    def _data(self, flags: int):
        import win32gui

        icon = self._icons.get(self._state) or next(iter(self._icons.values()))
        return self.hwnd, 0, flags, _ICON_MESSAGE, icon, self._tip[:120]

    def _add(self) -> None:
        import win32gui

        win32gui.Shell_NotifyIcon(win32gui.NIM_ADD, self._data(win32gui.NIF_ICON | win32gui.NIF_MESSAGE | win32gui.NIF_TIP))

    def _update(self, *args) -> int:
        import win32gui

        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_MODIFY, self._data(win32gui.NIF_ICON | win32gui.NIF_TIP))
        except win32gui.error:
            pass
        return 0

    def _clicked(self, hwnd, message, wparam, lparam) -> int:
        import win32con

        if lparam == win32con.WM_LBUTTONUP:
            self._run("open")
        elif lparam == win32con.WM_RBUTTONUP:
            self._menu()
        return 0

    def _menu(self) -> None:
        import win32con
        import win32gui

        menu = win32gui.CreatePopupMenu()
        win32gui.AppendMenu(menu, win32con.MF_STRING, _OPEN, "Open Jarvis")
        win32gui.AppendMenu(menu, win32con.MF_STRING, _PAUSE, "Start listening again" if self.paused else "Pause listening")
        win32gui.AppendMenu(menu, win32con.MF_STRING, _STOP, f"Stop what it's doing\t{self._hotkey.title()}" if self._hotkey else "Stop what it's doing")
        if self._on["camera"]:   # Windows throws this one away together with the menu it's in
            win32gui.AppendMenu(menu, win32con.MF_POPUP, self._camera_menu(), "Camera")
        if self._on["pet"]:
            win32gui.AppendMenu(menu, win32con.MF_STRING | (win32con.MF_CHECKED if self._pet_on() else 0), _PET, "Desktop pet")
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        win32gui.AppendMenu(menu, win32con.MF_STRING, _QUIT, "Quit Jarvis")
        win32gui.SetMenuDefaultItem(menu, _OPEN, False)
        x, y = win32gui.GetCursorPos()
        try:
            win32gui.SetForegroundWindow(self.hwnd)   # so the menu closes when you click elsewhere
        except win32gui.error:
            pass
        win32gui.TrackPopupMenu(menu, win32con.TPM_LEFTALIGN | win32con.TPM_BOTTOMALIGN | win32con.TPM_RIGHTBUTTON,
                                x, y, 0, self.hwnd, None)
        win32gui.PostMessage(self.hwnd, win32con.WM_NULL, 0, 0)
        win32gui.DestroyMenu(menu)

    def _camera_menu(self):
        import win32con
        import win32gui

        menu, on = win32gui.CreatePopupMenu(), {feature for feature, _ in _CAMERA.values() if self._camera_on(feature)}
        for number, (feature, text) in _CAMERA.items():
            win32gui.AppendMenu(menu, win32con.MF_STRING | (win32con.MF_CHECKED if feature in on else 0), number, text)
        win32gui.AppendMenu(menu, win32con.MF_SEPARATOR, 0, "")
        win32gui.AppendMenu(menu, win32con.MF_STRING | (0 if on else win32con.MF_GRAYED), _CAMERA_OFF, "Everything off")
        return menu

    def _command(self, hwnd, message, wparam, lparam) -> int:
        which = wparam & 0xFFFF
        if which in _CAMERA:
            feature = _CAMERA[which][0]
            self._run("camera", feature, not self._camera_on(feature))
        elif which == _CAMERA_OFF:
            self._run("camera", "all", False)
        if which == _OPEN:
            self._run("open")
        elif which == _PET:
            self._run("pet", not self._pet_on())
        elif which == _PAUSE:
            self._run("pause", not self.paused)
        elif which == _STOP:
            self._run("stop")
        elif which == _QUIT:
            self._run("quit")
        return 0

    def _run(self, what: str, *args) -> None:
        try:
            self._on[what](*args)
        except Exception:  # noqa: BLE001
            log.exception("tray: %s failed", what)

    def _destroyed(self, *args) -> int:
        import win32gui

        try:
            win32gui.Shell_NotifyIcon(win32gui.NIM_DELETE, (self.hwnd, 0))
        except win32gui.error:
            pass
        win32gui.PostQuitMessage(0)
        return 0
