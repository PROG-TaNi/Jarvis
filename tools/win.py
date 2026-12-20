"""The small part of Windows that Jarvis's tools use: windows, programs, keyboard, mouse and folders.

Everything that touches another program, the keyboard or the mouse goes through this file. That
gives one place to stop it all (see `halt`), and lets the tests swap it out, so they never touch
the real computer.
"""
from __future__ import annotations

import ctypes
import logging
import os
import threading
import time
from ctypes import wintypes as w
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from uuid import UUID

log = logging.getLogger("jarvis.windows")

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_dwmapi = ctypes.WinDLL("dwmapi")
_shell32 = ctypes.WinDLL("shell32")
_ole32 = ctypes.WinDLL("ole32")
_wtsapi32 = ctypes.WinDLL("wtsapi32")

for _f, _args, _result in (
        (_user32.GetForegroundWindow, [], w.HWND), (_user32.SetForegroundWindow, [w.HWND], w.BOOL),
        (_user32.IsWindow, [w.HWND], w.BOOL), (_user32.IsIconic, [w.HWND], w.BOOL), (_user32.IsZoomed, [w.HWND], w.BOOL),
        (_user32.IsWindowVisible, [w.HWND], w.BOOL), (_user32.ShowWindow, [w.HWND, ctypes.c_int], w.BOOL),
        (_user32.GetWindowTextLengthW, [w.HWND], ctypes.c_int), (_user32.GetWindowTextW, [w.HWND, w.LPWSTR, ctypes.c_int], ctypes.c_int),
        (_user32.GetClassNameW, [w.HWND, w.LPWSTR, ctypes.c_int], ctypes.c_int),
        (_user32.GetWindowLongW, [w.HWND, ctypes.c_int], ctypes.c_long),
        (_user32.GetWindowThreadProcessId, [w.HWND, ctypes.POINTER(w.DWORD)], w.DWORD),
        (_user32.PostMessageW, [w.HWND, w.UINT, w.WPARAM, w.LPARAM], w.BOOL),
        (_user32.GetWindowRect, [w.HWND, ctypes.POINTER(w.RECT)], w.BOOL),
        (_user32.SetWindowPos, [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT], w.BOOL),
        (_user32.MonitorFromWindow, [w.HWND, w.DWORD], w.HANDLE), (_user32.GetAncestor, [w.HWND, w.UINT], w.HWND),
        (_kernel32.GetConsoleWindow, [], w.HWND), (_kernel32.GetApplicationUserModelId, [w.HANDLE, ctypes.POINTER(w.UINT), w.LPWSTR], w.LONG),
        (_dwmapi.DwmGetWindowAttribute, [w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD], ctypes.c_long),
        (_kernel32.OpenProcess, [w.DWORD, w.BOOL, w.DWORD], w.HANDLE), (_kernel32.CloseHandle, [w.HANDLE], w.BOOL),
        (_kernel32.QueryFullProcessImageNameW, [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)], w.BOOL),
        (_ole32.CoTaskMemFree, [ctypes.c_void_p], None), (_wtsapi32.WTSFreeMemory, [ctypes.c_void_p], None),
        (_wtsapi32.WTSQuerySessionInformationW, [w.HANDLE, w.DWORD, ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(w.DWORD)], w.BOOL)):
    _f.argtypes, _f.restype = _args, _result


# --- the emergency stop ---------------------------------------------------------

class Stopped(Exception):
    """The kill switch was pressed, or the mouse was pushed into a corner of the screen."""

    def __init__(self, why: str, words: tuple[str, str] = ("Stopped.", "रोक दिया।")):
        super().__init__(why)
        self.words = words


halt = threading.Event()         # set by the kill switch; everything in this file that changes something checks it first
this_thread = threading.local()  # .left_behind: an event that stops one stuck thread for good


def stopped() -> bool:
    return halt.is_set() or getattr(this_thread, "left_behind", halt).is_set()


def check_halt() -> None:
    if stopped():
        raise Stopped("the kill switch was pressed")


def check_stop() -> None:
    """For the keyboard and mouse: also stops if you push the mouse into a corner of the screen."""
    check_halt()
    if pointer_in_corner():
        raise Stopped("the mouse is in a corner of the screen",
                      ("I stopped, because the mouse is in a corner of the screen.", "माउस स्क्रीन के कोने में है, इसलिए रुक गया।"))


def pointer_in_corner() -> bool:
    """The same emergency stop as pyautogui's FAILSAFE: push the mouse into any corner."""
    p = w.POINT()
    if not _user32.GetCursorPos(ctypes.byref(p)):
        return False
    right, bottom = _user32.GetSystemMetrics(0) - 1, _user32.GetSystemMetrics(1) - 1
    return p.x in (0, right) and p.y in (0, bottom)


def idle_seconds() -> float:
    """How long nobody has touched the keyboard or mouse."""
    class Info(ctypes.Structure):
        _fields_ = [("size", w.UINT), ("time", w.DWORD)]
    info = Info(ctypes.sizeof(Info))
    _user32.GetLastInputInfo(ctypes.byref(info))
    return ((_kernel32.GetTickCount() - info.time) & 0xFFFFFFFF) / 1000


class _Session(ctypes.Structure):
    """The beginning of WTSINFOEXW."""
    _fields_ = [("level", w.DWORD), ("_gap", w.DWORD), ("id", w.ULONG), ("state", ctypes.c_int), ("flags", w.LONG)]


def locked() -> bool:
    """Is Windows showing its lock screen?"""
    session, size = ctypes.POINTER(_Session)(), w.DWORD()
    if not _wtsapi32.WTSQuerySessionInformationW(None, 0xFFFFFFFF, 25, ctypes.byref(session), ctypes.byref(size)):
        return False
    try:
        return session.contents.flags == 0   # 0 = locked, 1 = not locked
    finally:
        _wtsapi32.WTSFreeMemory(session)


def screen_is_taken() -> bool:
    """Is something filling the whole screen: a film, a game or a presentation? Windows itself goes by this before it shows a notification."""
    state = ctypes.c_int(0)
    return ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) == 0 and state.value in (2, 3, 4)


def use_real_pixels() -> None:
    """Without this, Windows reports scaled positions on high-resolution screens. Call once, at startup."""
    _user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))


# --- windows ---------------------------------------------------------------------

@dataclass(frozen=True)
class Window:
    hwnd: int
    title: str
    exe: str            # full path; "" if Windows won't say (a program running as administrator)
    minimised: bool = False

    @property
    def program(self) -> str:
        return Path(self.exe).stem.lower()


def _text(read, hwnd, size: int = 512) -> str:
    buf = ctypes.create_unicode_buffer(size)
    read(hwnd, buf, size)
    return buf.value


def _exe(hwnd) -> str:
    pid = w.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    process = _kernel32.OpenProcess(0x1000, False, pid.value)   # limited query rights
    if not process:
        return ""
    try:
        buf, size = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
        return buf.value if _kernel32.QueryFullProcessImageNameW(process, 0, buf, ctypes.byref(size)) else ""
    finally:
        _kernel32.CloseHandle(process)


def _describe(hwnd) -> Window:
    return Window(int(hwnd), _text(_user32.GetWindowTextW, hwnd), _exe(hwnd), bool(_user32.IsIconic(hwnd)))


def _on_screen(hwnd) -> bool:
    """Visible or minimised. Store apps keep their window after you close them, but Windows hides ("cloaks") it."""
    cloaked = w.DWORD()
    _dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
    return bool(_user32.IsWindowVisible(hwnd)) and not cloaked.value


_EnumProc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def windows() -> list[Window]:
    """The windows you'd see in Alt+Tab, most recently used first."""
    found: list[Window] = []

    @_EnumProc
    def each(hwnd, _):
        if _user32.GetWindowTextLengthW(hwnd) and _on_screen(hwnd):
            style = _user32.GetWindowLongW(hwnd, -20)
            tool_window = style & 0x80 and not style & 0x40000
            if not tool_window and _text(_user32.GetClassNameW, hwnd) != "Progman":
                found.append(_describe(hwnd))
        return True

    _user32.EnumWindows(each, 0)
    return found


def foreground() -> Window | None:
    hwnd = _user32.GetForegroundWindow()
    return _describe(hwnd) if hwnd else None


def own_window() -> int:
    """The window Jarvis itself runs in, or 0."""
    console = _kernel32.GetConsoleWindow()
    return int(_user32.GetAncestor(console, 3) or 0) if console else 0   # 3: the window that owns it


def window_class(window: Window) -> str:
    return _text(_user32.GetClassNameW, window.hwnd)


def is_open(window: Window) -> bool:
    return bool(_user32.IsWindow(window.hwnd)) and _on_screen(window.hwnd)


class _Focus(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("flags", w.DWORD), *((n, w.HWND) for n in ("active", "focus", "capture", "menu", "moving", "caret")), ("box", w.RECT)]


def takes_typing(window: Window) -> bool:
    """Is it in front, and has something in it got the keyboard? Just after opening or switching, that takes a moment."""
    info = _Focus(ctypes.sizeof(_Focus))
    thread = _user32.GetWindowThreadProcessId(window.hwnd, None)
    return _user32.GetForegroundWindow() == window.hwnd and bool(_user32.GetGUIThreadInfo(thread, ctypes.byref(info))) and bool(info.focus)


def focus(window: Window) -> bool:
    """Bring a window to the front, and wait until it's ready for typing."""
    if not _to_front(window):
        return False
    end = time.monotonic() + 0.5
    while not takes_typing(window) and time.monotonic() < end and not stopped():
        time.sleep(0.02)
    return True


def _to_front(window: Window) -> bool:
    check_halt()
    if _user32.IsIconic(window.hwnd):
        _user32.ShowWindow(window.hwnd, 9)   # restore
    for _ in range(4):
        _user32.SetForegroundWindow(window.hwnd)
        time.sleep(0.05)
        if _user32.GetForegroundWindow() == window.hwnd:
            return True
        # Windows only lets the program that produced the latest input change the front window,
        # so produce one: key code 0xE8 is not assigned to anything.
        _send([_key(0xE8), _key(0xE8, up=True)])
    return _user32.GetForegroundWindow() == window.hwnd


def show(window: Window, how: str) -> None:
    check_halt()
    _user32.ShowWindow(window.hwnd, {"minimise": 6, "maximise": 3, "restore": 9}[how])


def close(window: Window) -> None:
    """Ask the window to close, like clicking its X. The program can still ask about unsaved work."""
    check_halt()
    _user32.PostMessageW(window.hwnd, 0x0010, 0, 0)


class _MonitorInfo(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("monitor", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


def snap(window: Window, side: str) -> None:
    """Fill the left or right half of the screen."""
    check_halt()
    _user32.ShowWindow(window.hwnd, 9)
    info = _MonitorInfo(ctypes.sizeof(_MonitorInfo))
    _user32.GetMonitorInfoW(w.HANDLE(_user32.MonitorFromWindow(window.hwnd, 2)), ctypes.byref(info))
    area = info.work
    middle = (area.left + area.right) // 2
    left, right = (area.left, middle) if side == "left" else (middle, area.right)
    # Windows adds invisible edges around most windows; without correcting for them there'd be a gap.
    outer, seen = w.RECT(), w.RECT()
    _user32.GetWindowRect(window.hwnd, ctypes.byref(outer))
    if _dwmapi.DwmGetWindowAttribute(window.hwnd, 9, ctypes.byref(seen), ctypes.sizeof(seen)):
        seen = outer
    x, y = left - (seen.left - outer.left), area.top - (seen.top - outer.top)
    width = right - left + (seen.left - outer.left) + (outer.right - seen.right)
    height = area.bottom - area.top + (seen.top - outer.top) + (outer.bottom - seen.bottom)
    _user32.SetWindowPos(window.hwnd, None, x, y, width, height, 0x0014)   # keep its place in front or behind


def visible_area(window: Window) -> tuple[int, int, int, int]:
    """Where a window is on the screen (left, top, right, bottom), without its invisible edges."""
    r = w.RECT()
    if _dwmapi.DwmGetWindowAttribute(window.hwnd, 9, ctypes.byref(r), ctypes.sizeof(r)):
        _user32.GetWindowRect(window.hwnd, ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


# --- keyboard and mouse --------------------------------------------------------------

class _KeyInput(ctypes.Structure):
    _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", ctypes.c_size_t)]


class _MouseInput(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD),
                ("extra", ctypes.c_size_t)]


class _Input(ctypes.Structure):
    class _Either(ctypes.Union):
        _fields_ = [("key", _KeyInput), ("mouse", _MouseInput)]
    _anonymous_ = ("either",)
    _fields_ = [("type", w.DWORD), ("either", _Either)]


KEYS = {"enter": 0x0D, "tab": 0x09, "esc": 0x1B, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "insert": 0x2D,
        "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27,
        "down": 0x28, "printscreen": 0x2C, "menu": 0x5D, "plus": 0xBB, "minus": 0xBD, "comma": 0xBC, "period": 0xBE,
        "slash": 0xBF, "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B,
        "play_pause": 0xB3, "next_track": 0xB0, "previous_track": 0xB1,
        **{f"f{n}": 0x6F + n for n in range(1, 13)}, **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}
_EXTENDED = {0x2E, 0x2D, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x5D, 0x5B, 0xB3, 0xB0, 0xB1}


def _key(code: int = 0, scan: int = 0, up: bool = False) -> _Input:
    flags = (2 if up else 0) | (1 if code in _EXTENDED else 0) | (4 if scan else 0)   # 4: scan is a character
    item = _Input(type=1)
    item.key = _KeyInput(code, scan, flags, 0, 0)
    return item


def _send(items: list[_Input]) -> None:
    block = (_Input * len(items))(*items)
    _user32.SendInput(len(items), block, ctypes.sizeof(_Input))


def press(keys: list[str]) -> None:
    """Press a combination, e.g. ["ctrl", "s"]."""
    check_stop()
    codes = [KEYS[k] for k in keys]
    _send([_key(c) for c in codes] + [_key(c, up=True) for c in reversed(codes)])


_AT_ONCE = 3   # characters between two looks at the stop switch


def type_characters(text: str, pace_s: float = 0.004) -> int:
    """Type into the window in front, in any language. Stops if that window changes. Returns how much was typed."""
    target = _user32.GetForegroundWindow()
    for n in range(0, len(text), _AT_ONCE):
        check_stop()
        if _user32.GetForegroundWindow() != target:
            raise Stopped(f"another window came to the front after {n} characters")
        units = text[n:n + _AT_ONCE].encode("utf-16-le")
        codes = [int.from_bytes(units[i:i + 2], "little") for i in range(0, len(units), 2)]
        _send([_key(scan=c, up=up) for c in codes for up in (False, True)])
        time.sleep(pace_s)
    return len(text)


def _mouse(flags: int, data: int = 0, dx: int = 0, dy: int = 0) -> _Input:
    item = _Input(type=0)
    item.mouse = _MouseInput(dx, dy, data & 0xFFFFFFFF, flags, 0, 0)
    return item


def click(button: str = "left", times: int = 1) -> None:
    """Click where the mouse pointer is now."""
    check_stop()
    down, up = {"left": (0x2, 0x4), "right": (0x8, 0x10), "middle": (0x20, 0x40)}[button]
    _send([_mouse(f) for _ in range(times) for f in (down, up)])


def scroll(notches: int) -> None:
    """Positive = up."""
    for _ in range(abs(notches)):
        check_stop()
        _send([_mouse(0x800, 120 if notches > 0 else -120)])
        time.sleep(0.015)


def move_pointer(dx: int, dy: int) -> None:
    """Glide the pointer by this many pixels."""
    start = w.POINT()
    _user32.GetCursorPos(ctypes.byref(start))
    steps = max(1, int(max(abs(dx), abs(dy)) / 25))
    for i in range(1, steps + 1):
        check_stop()
        _user32.SetCursorPos(start.x + dx * i // steps, start.y + dy * i // steps)
        time.sleep(0.008)


def screen_size() -> tuple[int, int]:
    """The main screen, in pixels."""
    return _user32.GetSystemMetrics(0), _user32.GetSystemMetrics(1)


def pointer_at() -> tuple[int, int]:
    p = w.POINT()
    _user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def point_at(x: int, y: int) -> None:
    """Put the pointer exactly here."""
    check_stop()
    _user32.SetCursorPos(x, y)


# --- clipboard ------------------------------------------------------------------------------------

def _open_clipboard():
    """Another program may be using it for a moment, so try a few times."""
    import win32clipboard

    for attempt in range(10):
        try:
            win32clipboard.OpenClipboard()
            return win32clipboard
        except Exception:  # noqa: BLE001  (pywintypes.error)
            if attempt == 9:
                raise
            time.sleep(0.03)


def get_clipboard() -> tuple[str, bool]:
    """(the copied text, is it private?). Password managers mark what they copy as private."""
    cb = _open_clipboard()
    try:
        if any(cb.IsClipboardFormatAvailable(cb.RegisterClipboardFormat(name)) for name in
               ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore")):
            return "", True
        return (cb.GetClipboardData(13), False) if cb.IsClipboardFormatAvailable(13) else ("", False)   # 13: text
    finally:
        cb.CloseClipboard()


def set_clipboard(text: str) -> None:
    check_halt()
    cb = _open_clipboard()
    try:
        cb.EmptyClipboard()
        cb.SetClipboardData(13, text)
    finally:
        cb.CloseClipboard()


# --- what is on the screen right now (Windows' accessibility service) ------------------------

@dataclass(frozen=True)
class Element:
    name: str = ""
    kind: int = 0
    class_name: str = ""
    password: bool = False
    height: int = 0


_automation = threading.local()


def _uia():
    if not hasattr(_automation, "client"):
        import comtypes.client

        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient

        _automation.client = comtypes.client.CreateObject(
            "{ff48dba4-60ef-4201-aa87-54103eef594e}", interface=UIAutomationClient.IUIAutomation)
    return _automation.client


def _element(find) -> Element | None:
    try:
        e = find(_uia())
        box = e.CurrentBoundingRectangle
        return Element(e.CurrentName or "", e.CurrentControlType, e.CurrentClassName or "", bool(e.CurrentIsPassword), box.bottom - box.top)
    except Exception as e:  # noqa: BLE001  (some programs don't answer)
        log.debug("could not read the element: %s", e)
        return None


def focused_element() -> Element | None:
    """The box or button that has the keyboard focus."""
    return _element(lambda ui: ui.GetFocusedElement())


def element_under_pointer() -> Element | None:
    def find(ui):
        from comtypes.gen.UIAutomationClient import tagPOINT

        p = w.POINT()
        _user32.GetCursorPos(ctypes.byref(p))
        return ui.ElementFromPoint(tagPOINT(p.x, p.y))
    return _element(find)


@dataclass(frozen=True)
class Piece:
    """One thing on a page: a button, a link, a line of a list."""
    role: str
    name: str
    element: object = None
    password: bool = False


def read_page(window: Window) -> tuple[str, list[Piece]]:
    """(title, everything in it, from top to bottom) of the main part of a program that is made like a website, such as Spotify."""
    name, kind, role, invoke = 30005, 30003, 30101, 10000   # Windows' numbers for these properties and for "can be pressed"
    try:
        ui = _uia()
        main = ui.ElementFromHandle(window.hwnd).FindFirst(4, ui.CreatePropertyCondition(role, "main"))   # 4: anywhere inside
        if not main:
            return "", []
        wanted = ui.CreateCacheRequest()   # everything in one go: asking for each piece on its own takes seconds
        for p in (name, kind, role):
            wanted.AddProperty(p)
        wanted.AddPattern(invoke)
        found = main.FindAllBuildCache(4, ui.CreateTrueCondition(), wanted)
        pieces = [found.GetElement(i) for i in range(found.Length)]
        return main.CurrentName or "", [Piece(e.GetCachedPropertyValue(role) or "", e.CachedName or "", e) for e in pieces]
    except Exception as e:  # noqa: BLE001  (the page is being rebuilt: look again in a moment)
        log.debug("could not read the page: %s", e)
        return "", []


_PAGE_PARTS = {50005: "link", 50000: "button", 50031: "button", 50011: "button", 50019: "button", 50002: "button", 50013: "button", 50004: "box", 50003: "box"}


def web_page(window: Window, longest: int = 20_000) -> tuple[str, list[Piece]]:
    """(its text, its links, buttons and boxes) of the page that a browser shows."""
    from comtypes.gen.UIAutomationClient import IUIAutomationTextPattern

    try:
        ui = _uia()
        root, pages = ui.ElementFromHandle(window.hwnd), []
        for _ in range(8):   # the browser only gets this ready once somebody asks
            found = root.FindAll(4, ui.CreatePropertyCondition(30003, 50030))   # 50030: a document
            pages = [found.GetElement(i) for i in range(found.Length)]
            if pages:
                break
            time.sleep(0.25)
        if not pages:
            return "", []

        def size(e) -> int:
            box = e.CurrentBoundingRectangle
            return max(0, box.right - box.left) * max(0, box.bottom - box.top)
        page = max(pages, key=size)   # not the small one at the side, such as an assistant or the developer tools
        way = page.GetCurrentPattern(10014)
        text = way.QueryInterface(IUIAutomationTextPattern).DocumentRange.GetText(longest) if way else ""
        wanted = ui.CreateCacheRequest()
        for p in (30005, 30003, 30019):   # name, kind, "is it for a password?"
            wanted.AddProperty(p)
        wanted.AddPattern(10000)
        either = ui.CreatePropertyCondition(30003, 50005)
        for kind in list(_PAGE_PARTS)[1:]:
            either = ui.CreateOrCondition(either, ui.CreatePropertyCondition(30003, kind))
        found = page.FindAllBuildCache(4, either, wanted)
        parts = [found.GetElement(i) for i in range(min(found.Length, 1500))]
        return text or page.CurrentName or "", [Piece(_PAGE_PARTS[e.CachedControlType], e.CachedName or "", e, bool(e.CachedIsPassword)) for e in parts]
    except Exception as e:  # noqa: BLE001
        log.debug("could not read the web page: %s", e)
        return "", []


def tabs(window: Window) -> list[Piece]:
    """The tabs of a browser window."""
    try:
        ui = _uia()
        strip = ui.ElementFromHandle(window.hwnd).FindFirst(4, ui.CreatePropertyCondition(30003, 50018))   # the first one: its own, not one on the page
        found = strip.FindAll(4, ui.CreatePropertyCondition(30003, 50019)) if strip else None
        return [Piece("tab", found.GetElement(i).CurrentName or "", found.GetElement(i)) for i in range(found.Length)] if found else []
    except Exception as e:  # noqa: BLE001
        log.debug("could not read the tabs: %s", e)
        return []


def pick(tab: Piece) -> None:
    """Go to a tab that tabs() found."""
    from comtypes.gen.UIAutomationClient import IUIAutomationSelectionItemPattern

    check_halt()
    tab.element.GetCurrentPattern(10010).QueryInterface(IUIAutomationSelectionItemPattern).Select()


def into(window: Window, box: Piece) -> bool:
    """Put the cursor into a box of a page. Returns whether it's there, so nothing is typed into another one."""
    if not focus(window):
        return False
    box.element.SetFocus()
    end = time.monotonic() + 1.5
    while time.monotonic() < end:
        if (e := focused_element()) and e.name == box.name and not e.password and _user32.GetForegroundWindow() == window.hwnd:
            return True
        time.sleep(0.05)
    return False


def push(piece: Piece) -> None:
    """Press a button that read_page found, without moving the mouse."""
    from comtypes.gen.UIAutomationClient import IUIAutomationInvokePattern, IUIAutomationLegacyIAccessiblePattern

    check_halt()
    if way := piece.element.GetCachedPattern(10000):
        way.QueryInterface(IUIAutomationInvokePattern).Invoke()
    else:   # a button that opens something, such as Gmail's "Attach files", can only be pressed the older way
        piece.element.GetCurrentPattern(10018).QueryInterface(IUIAutomationLegacyIAccessiblePattern).DoDefaultAction()


def press_on(window: Window, piece: Piece) -> bool:
    """Press a button with the Enter key. Browsers open a file window only for a real key or click, so `push` isn't enough there."""
    if not focus(window):
        return False
    piece.element.SetFocus()
    end = time.monotonic() + 1
    while time.monotonic() < end:
        if (e := focused_element()) and e.name == piece.name and _user32.GetForegroundWindow() == window.hwnd:
            press(["enter"])
            return True
        time.sleep(0.05)
    return False


def choose_files(window: Window, files: list[Path], wait_s: float = 6) -> bool:
    """Fill in the window for choosing files that this window has just opened, and press Open. Returns whether it was accepted."""
    import win32gui

    def asking() -> int:
        found: list[int] = []

        def each(hwnd, _):
            if win32gui.IsWindowVisible(hwnd) and win32gui.GetClassName(hwnd) == "#32770" and win32gui.GetWindow(hwnd, 4) == window.hwnd:   # 4: whose it is
                try:
                    found.append(win32gui.GetDlgItem(hwnd, 0x47C) and hwnd)   # it has a box for the name
                except win32gui.error:
                    pass
        win32gui.EnumWindows(each, None)
        return next(filter(None, found), 0)

    end, dialog = time.monotonic() + wait_s, 0
    while not (dialog := asking()):
        check_halt()
        if time.monotonic() > end:
            return False
        time.sleep(0.05)
    time.sleep(0.3)   # it fills its box itself once, right after it opens
    check_halt()
    win32gui.SendMessage(win32gui.GetDlgItem(dialog, 0x47C), 0x000C, 0, " ".join(f'"{f}"' for f in files))   # WM_SETTEXT
    win32gui.PostMessage(dialog, 0x0111, 1, 0)   # its Open button
    end = time.monotonic() + wait_s
    while win32gui.IsWindow(dialog) and win32gui.IsWindowVisible(dialog):
        if time.monotonic() > end:
            win32gui.PostMessage(dialog, 0x0111, 2, 0)   # Cancel
            return False
        time.sleep(0.05)
    return True


# --- programs ----------------------------------------------------------------------------

@dataclass(frozen=True)
class App:
    name: str
    id: str   # Windows' own id for it, e.g. "Microsoft.WindowsNotepad_8wekyb3d8bbwe!App"


def installed_apps() -> list[App]:
    """Everything in the Start menu's app list, including Store apps."""
    from comtypes import COMMETHOD, GUID, IUnknown
    from ctypes import POINTER, c_void_p, c_wchar_p

    class ShellItem(IUnknown):
        _iid_ = GUID("{43826d1e-e718-42ee-bc55-a1e261c37bfe}")
        _methods_ = [COMMETHOD([], ctypes.HRESULT, "BindToHandler", (["in"], c_void_p), (["in"], POINTER(GUID)),
                               (["in"], POINTER(GUID)), (["out"], POINTER(c_void_p))),
                     COMMETHOD([], ctypes.HRESULT, "GetParent", (["out"], POINTER(c_void_p))),
                     COMMETHOD([], ctypes.HRESULT, "GetDisplayName", (["in"], w.DWORD), (["out"], POINTER(c_void_p)))]

    class EnumShellItems(IUnknown):
        _iid_ = GUID("{70629033-e363-4a28-a567-0db78006e6d7}")
        _methods_ = [COMMETHOD([], ctypes.HRESULT, "Next", (["in"], w.ULONG), (["out"], POINTER(POINTER(ShellItem))),
                               (["out"], POINTER(w.ULONG)))]

    def name(item, kind: int) -> str:
        p = item.GetDisplayName(kind)
        try:
            return ctypes.cast(p, c_wchar_p).value or ""
        finally:
            _ole32.CoTaskMemFree(p)

    folder = POINTER(ShellItem)()
    apps_folder = GUID("{1e87508d-89c2-42f0-8a7e-645a0f50ca58}")
    _shell32.SHGetKnownFolderItem.restype = ctypes.HRESULT
    _shell32.SHGetKnownFolderItem(ctypes.byref(apps_folder), 0, None, ctypes.byref(ShellItem._iid_), ctypes.byref(folder))
    enum_items = GUID("{94f60519-2850-4924-aa5a-d15e84868039}")
    listing = ctypes.cast(folder.BindToHandler(None, enum_items, EnumShellItems._iid_), POINTER(EnumShellItems))
    found = []
    while True:
        item, count = listing.Next(1)
        if not count:
            return found
        found.append(App(name(item, 0), name(item, ctypes.c_int(0x80018001).value & 0xFFFFFFFF)))


def run_app(app: App) -> None:
    shell_open(f"shell:AppsFolder\\{app.id}")


def shell_open(target: str) -> None:
    """Open a file, folder or web address with whatever Windows uses for it."""
    check_halt()
    # Windows only lets the program with the latest input put a window in front. So make some (key 0xE8 does
    # nothing), then pass that right on to whatever opens.
    _send([_key(0xE8), _key(0xE8, up=True)])
    _user32.AllowSetForegroundWindow(w.DWORD(-1))
    os.startfile(target)


def browser_exe(name: str) -> str:
    """The program file of an installed browser, by its name: "comet". "" if it isn't there."""
    import winreg

    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, r"Software\Clients\StartMenuInternet") as browsers:
                for n in range(winreg.QueryInfoKey(browsers)[0]):
                    key = winreg.EnumKey(browsers, n)
                    if key.lower().startswith(name.lower()):
                        exe = winreg.QueryValue(browsers, rf"{key}\shell\open\command").strip('" ')
                        if os.path.isfile(exe):
                            return exe
        except OSError:
            continue
    return ""


def open_with(exe: str, address: str = "", flags: tuple[str, ...] = ()) -> None:
    """Open a web page in one particular browser. Unlike shell_open, this also takes very long links. `flags`: such as "--incognito"."""
    import subprocess

    if not address.startswith(("https://", "http://")) and (address or not flags):
        raise ValueError("only web links")
    check_halt()
    _send([_key(0xE8), _key(0xE8, up=True)])   # as in shell_open
    _user32.AllowSetForegroundWindow(w.DWORD(-1))
    chromium = os.path.basename(exe).lower() != "firefox.exe"
    link = [*(["--single-argument"] if chromium else []), address] if address else []
    subprocess.Popen([exe, *flags, *link], close_fds=True)   # no shell: the link stays one argument


def default_browser() -> str:
    """The app id of the browser that opens links, or ""."""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice") as key:
            program = winreg.QueryValueEx(key, "ProgId")[0]
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{program}\Application") as key:
            return winreg.QueryValueEx(key, "AppUserModelId")[0]
    except OSError:
        return ""


@lru_cache(maxsize=256)
def program_description(exe: str) -> str:
    """The name a program gives itself: "Google Chrome" for chrome.exe."""
    try:
        import win32api

        language, codepage = win32api.GetFileVersionInfo(exe, "\\VarFileInfo\\Translation")[0]
        return win32api.GetFileVersionInfo(exe, f"\\StringFileInfo\\{language:04x}{codepage:04x}\\FileDescription") or ""
    except Exception:  # noqa: BLE001  (many programs have no description)
        return ""


def window_app_id(window: Window) -> str:
    """The app id of a window, or "" if it has none of its own. Store apps all share one .exe, so they need this."""
    from comtypes import COMMETHOD, GUID, IUnknown
    from ctypes import POINTER

    class Key(ctypes.Structure):
        _fields_ = [("format", GUID), ("id", w.DWORD)]

    class Value(ctypes.Structure):
        _fields_ = [("type", w.WORD), ("a", w.WORD), ("b", w.WORD), ("c", w.WORD), ("text", w.LPWSTR), ("more", ctypes.c_void_p)]

    class PropertyStore(IUnknown):
        _iid_ = GUID("{886d8eeb-8cf2-4446-8d02-cdba1dbdcf99}")
        _methods_ = [COMMETHOD([], ctypes.HRESULT, "GetCount", (["out"], POINTER(w.DWORD))),
                     COMMETHOD([], ctypes.HRESULT, "GetAt", (["in"], w.DWORD), (["out"], POINTER(Key))),
                     COMMETHOD([], ctypes.HRESULT, "GetValue", (["in"], POINTER(Key)), (["out"], POINTER(Value)))]

    try:
        store = POINTER(PropertyStore)()
        _shell32.SHGetPropertyStoreForWindow.restype = ctypes.HRESULT
        _shell32.SHGetPropertyStoreForWindow(w.HWND(window.hwnd), ctypes.byref(PropertyStore._iid_), ctypes.byref(store))
        value = store.GetValue(Key(GUID("{9f4c2855-9f79-4b39-a8d0-e1d42de1d5f3}"), 5))
        text = value.text if value.type == 31 else ""
        _ole32.PropVariantClear(ctypes.byref(value))
        return text or _packaged_app_id(window.hwnd)
    except Exception as e:  # noqa: BLE001
        log.debug("no app id for a window: %s", e)
        return ""


def _packaged_app_id(hwnd: int) -> str:
    """Store apps that have their own .exe, such as Notepad."""
    pid = w.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    process = _kernel32.OpenProcess(0x1000, False, pid.value)
    if not process:
        return ""
    try:
        size, buf = w.UINT(256), ctypes.create_unicode_buffer(256)
        return "" if _kernel32.GetApplicationUserModelId(process, ctypes.byref(size), buf) else buf.value
    finally:
        _kernel32.CloseHandle(process)


# --- folders ---------------------------------------------------------------------------------

_FOLDERS = {"desktop": "b4bfcc3a-db2c-424c-b029-7fe99a87c641", "documents": "fdd39ad0-238f-46af-adb4-6c85480369c7",
            "downloads": "374de290-123f-4565-9164-39c4925e467b", "pictures": "33e28130-4e1e-4676-835a-98395c3bc3bb",
            "music": "4bd8d571-6d19-48d3-be97-422220080e43", "videos": "18989b1d-99b5-455b-841c-ab7c74e4ddfc",
            "screenshots": "b7bede81-df94-4682-a7d8-57a52620b86f", "home": "5e6c858f-0e22-4760-9afe-ea3317b67173",
            "windows": "f38bf404-1d43-42f2-9305-67de0b28fc23", "program files": "905e63b6-c1bf-494e-b29c-65b732d3d21a",
            "program files (x86)": "7c5a40ef-a0fb-4bfc-874a-c0f2e0b9fa8e", "program data": "62ab5d82-fdc1-4dc3-a9dd-070d1d495d97",
            "app data": "3eb685db-65f9-4cf6-a03a-e3ef65729f3d", "local app data": "f1b32785-6fba-4fcf-9d55-7b8e7f157091",
            "start menu": "625b53c3-ab48-4ec1-ba1f-a1ef4146fc19"}


@lru_cache(maxsize=None)
def folder(name: str) -> Path | None:
    """Where a standard folder really is. OneDrive often moves Desktop and Documents."""
    path = ctypes.c_wchar_p()
    guid = (ctypes.c_ubyte * 16).from_buffer_copy(UUID(_FOLDERS[name]).bytes_le)
    if _shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(path)):
        return None
    try:
        return Path(path.value)
    finally:
        _ole32.CoTaskMemFree(path)
