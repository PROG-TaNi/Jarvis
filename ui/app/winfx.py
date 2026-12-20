"""Windows touches for the app's window: its own taskbar icon, dark rounded corners, the blurred desktop behind it,
and coming to the front when asked."""
from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes
from pathlib import Path

log = logging.getLogger("jarvis.app")

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_dwm = ctypes.WinDLL("dwmapi")
_user32.IsIconic.argtypes = [wintypes.HWND]
_user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
_user32.SetForegroundWindow.argtypes = [wintypes.HWND]
_user32.BringWindowToTop.argtypes = [wintypes.HWND]
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
_user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
_dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
_dwm.DwmExtendFrameIntoClientArea.argtypes = [wintypes.HWND, ctypes.c_void_p]

_DARK, _CORNERS, _BACKDROP = 20, 33, 38       # DWMWA_USE_IMMERSIVE_DARK_MODE, _WINDOW_CORNER_PREFERENCE, _SYSTEMBACKDROP_TYPE
_ROUND, _ACRYLIC = 2, 3


class _Margins(ctypes.Structure):
    _fields_ = [("left", ctypes.c_int), ("right", ctypes.c_int), ("top", ctypes.c_int), ("bottom", ctypes.c_int)]


def app_id(name: str) -> None:
    """So the taskbar shows the app with its own icon, not Python's."""
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(name))
    except (OSError, AttributeError):
        pass


def taskbar_button(hwnd: int, name: str, title: str, icon: Path, command: str) -> None:
    """The window's button on the taskbar: its icon, and how to start it again when it's pinned there. Call it before the window is shown.

    Windows asks a new window for its icon at once. If that is still busy, it takes the one of the window's class, which is a blank window unless it's set here."""
    try:
        import win32api
        import win32con
        import win32gui
        from win32com.propsys import propsys, pscon

        for which, size in ((win32con.GCL_HICON, win32con.SM_CXICON), (win32con.GCL_HICONSM, win32con.SM_CXSMICON)):
            side = win32api.GetSystemMetrics(size)
            picture = win32gui.LoadImage(0, str(icon), win32con.IMAGE_ICON, side, side, win32con.LR_LOADFROMFILE)
            ctypes.windll.user32.SetClassLongPtrW(ctypes.c_void_p(hwnd), which, ctypes.c_void_p(int(picture)))
        store = propsys.SHGetPropertyStoreForWindow(hwnd, propsys.IID_IPropertyStore)
        for key, value in ((pscon.PKEY_AppUserModel_RelaunchCommand, command), (pscon.PKEY_AppUserModel_RelaunchDisplayNameResource, title),
                           (pscon.PKEY_AppUserModel_RelaunchIconResource, f"{icon},0"), (pscon.PKEY_AppUserModel_ID, name)):
            store.SetValue(key, propsys.PROPVARIANTType(value))
        store.Commit()
    except Exception as e:  # noqa: BLE001 - only the icon would be missing
        log.warning("could not set the taskbar button: %s", e)


def _set(hwnd: int, attribute: int, value: int) -> bool:
    v = ctypes.c_int(value)
    return _dwm.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(v), ctypes.sizeof(v)) == 0


def glass(hwnd: int) -> bool:
    """Dark mode, rounded corners, and the blurred desktop behind the see-through parts. True if Windows agreed."""
    try:
        _set(hwnd, _DARK, 1)
        _set(hwnd, _CORNERS, _ROUND)
        extended = _dwm.DwmExtendFrameIntoClientArea(hwnd, ctypes.byref(_Margins(-1, -1, -1, -1))) == 0
        return extended and _set(hwnd, _BACKDROP, _ACRYLIC)
    except OSError as e:
        log.info("no glass effect: %s", e)
        return False


def let_others_take_focus() -> None:
    """Called by a second copy of the app just before it asks the first one to come forward."""
    try:
        _user32.AllowSetForegroundWindow(0xFFFFFFFF)   # ASFW_ANY
    except OSError:
        pass


def to_front(hwnd: int) -> None:
    if _user32.IsIconic(hwnd):
        _user32.ShowWindow(hwnd, 9)   # SW_RESTORE
    if _user32.SetForegroundWindow(hwnd):
        return
    theirs = _user32.GetWindowThreadProcessId(_user32.GetForegroundWindow(), None)
    mine = ctypes.windll.kernel32.GetCurrentThreadId()
    if theirs and theirs != mine and _user32.AttachThreadInput(mine, theirs, True):
        try:
            _user32.BringWindowToTop(hwnd)
            _user32.SetForegroundWindow(hwnd)
        finally:
            _user32.AttachThreadInput(mine, theirs, False)


def keep_on_top(hwnd: int) -> None:
    """Above all other windows, without taking the keyboard: other programs that want to be on top push it down now and then."""
    _user32.SetWindowPos(wintypes.HWND(hwnd), wintypes.HWND(-1), 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)   # TOPMOST; NOSIZE, NOMOVE, NOACTIVATE


def menu(hwnd: int, items: list, checked: set = frozenset(), greyed_out: tuple = ()) -> str:
    """A normal Windows menu at the mouse pointer. Items are (key, text, possible), or None for a line. Returns the key that was picked, or ""."""
    import win32con
    import win32gui

    handle = win32gui.CreatePopupMenu()
    try:
        for n, item in enumerate(items, 1):
            if item is None:
                win32gui.AppendMenu(handle, win32con.MF_SEPARATOR, 0, "")
                continue
            key, text, possible = item
            look = (win32con.MF_CHECKED if key in checked else 0) | (win32con.MF_GRAYED if key in greyed_out and not possible else 0)
            win32gui.AppendMenu(handle, win32con.MF_STRING | look, n, text)
        x, y = win32gui.GetCursorPos()
        try:
            win32gui.SetForegroundWindow(hwnd)   # so the menu closes when you click elsewhere
        except win32gui.error:
            pass
        picked = win32gui.TrackPopupMenu(handle, win32con.TPM_LEFTALIGN | win32con.TPM_RIGHTBUTTON | win32con.TPM_RETURNCMD | win32con.TPM_NONOTIFY, x, y, 0, hwnd, None)
        win32gui.PostMessage(hwnd, win32con.WM_NULL, 0, 0)
        return items[picked - 1][0] if picked else ""
    finally:
        win32gui.DestroyMenu(handle)
