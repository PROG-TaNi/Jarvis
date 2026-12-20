"""Small Windows pieces: the kill-switch hotkey and the "only one Jarvis" check."""
from __future__ import annotations

import ctypes
import logging
import threading
from ctypes import wintypes
from typing import Callable

log = logging.getLogger("jarvis.windows")

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel32.CreateMutexW.restype = wintypes.HANDLE
_kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]

WM_HOTKEY, WM_QUIT = 0x0312, 0x0012
_MODIFIERS = {"alt": 0x1, "ctrl": 0x2, "control": 0x2, "shift": 0x4, "win": 0x8}
_NO_REPEAT = 0x4000
_ALREADY_EXISTS = 183


def parse_hotkey(text: str) -> tuple[int, int]:
    """"ctrl+alt+j" -> (modifier flags, key code)."""
    *modifiers, key = [p.strip().lower() for p in text.split("+")]
    if not modifiers or any(m not in _MODIFIERS for m in modifiers):
        raise ValueError(f"unsupported hotkey: {text!r}")
    if len(key) == 1 and key.isascii() and key.isalnum():
        code = ord(key.upper())
    elif key[:1] == "f" and key[1:].isdigit() and 1 <= int(key[1:]) <= 12:
        code = 0x6F + int(key[1:])
    else:
        raise ValueError(f"unsupported hotkey: {text!r}")
    flags = 0
    for m in modifiers:
        flags |= _MODIFIERS[m]
    return flags, code


class KillSwitch(threading.Thread):
    """Runs `on_press` the moment the hotkey is pressed, whichever window has focus.

    It is registered with Windows itself, so Jarvis doesn't watch your typing to notice it,
    and it has its own thread, so it works even if the rest of Jarvis is stuck.
    """

    def __init__(self, hotkey: str, on_press: Callable[[], None]):
        super().__init__(name="kill-switch", daemon=True)
        self.hotkey = hotkey
        self._keys = parse_hotkey(hotkey)
        self._on_press = on_press
        self._ready = threading.Event()
        self.active = False

    def begin(self) -> bool:
        """Start watching. Returns False if another program already owns the hotkey."""
        self.start()
        self._ready.wait(3)
        return self.active

    def run(self) -> None:
        self._thread_id = _kernel32.GetCurrentThreadId()
        flags, code = self._keys
        self.active = bool(_user32.RegisterHotKey(None, 1, flags | _NO_REPEAT, code))
        if not self.active:
            log.error("could not register the kill switch %s (Windows error %s)", self.hotkey, ctypes.get_last_error())
        self._ready.set()
        if not self.active:
            return
        msg = wintypes.MSG()
        while _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY:
                try:
                    self._on_press()
                except Exception:  # noqa: BLE001  (it must keep working next time)
                    log.exception("kill switch handler failed")
        _user32.UnregisterHotKey(None, 1)
        self.active = False

    def close(self) -> None:
        if self.is_alive():
            _user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self.join(1)


def only_instance(name: str = "JarvisAssistant"):
    """A handle to keep for as long as Jarvis runs, or None if it is already running."""
    ctypes.set_last_error(0)
    handle = _kernel32.CreateMutexW(None, False, f"Local\\{name}")
    if handle and ctypes.get_last_error() == _ALREADY_EXISTS:
        _kernel32.CloseHandle(wintypes.HANDLE(handle))
        return None
    return handle or True   # if Windows refuses to create it, don't block Jarvis over it
