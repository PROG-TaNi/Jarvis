"""Starting Jarvis and its app as programs of their own, without a console window, and the shortcuts for them.

Jarvis itself (main.py --background) listens for "Hey Jarvis" and sits by the clock. The app (app.pyw) is
only the window: it can be opened and closed at any time without stopping Jarvis.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from core.paths import ROOT

_QUIET = 0x00000008 | 0x00000200   # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP: no console, not tied to this one
ICON = ROOT / "ui" / "assets" / "jarvis.ico"
APP_ID = "Jarvis.Assistant"        # what Windows knows the app by: its window and its Start-menu entry belong together


def pythonw() -> Path:
    """The Python of this project that runs without a console window."""
    exe = Path(sys.executable)
    quiet = exe.with_name("pythonw.exe")
    return quiet if quiet.exists() else exe


def start_jarvis() -> subprocess.Popen:
    return subprocess.Popen([str(pythonw()), str(ROOT / "main.py"), "--background"], cwd=ROOT, creationflags=_QUIET, close_fds=True)


def start_app() -> subprocess.Popen:
    return subprocess.Popen([str(pythonw()), str(ROOT / "app.pyw")], cwd=ROOT, creationflags=_QUIET, close_fds=True)


def start_pet() -> subprocess.Popen:
    """The desktop pet. If there is one already, that one says hello."""
    return subprocess.Popen([str(pythonw()), str(ROOT / "pet.pyw")], cwd=ROOT, creationflags=_QUIET, close_fds=True)


# --- shortcuts ----------------------------------------------------------------------------------------

def _start_menu() -> Path:
    return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def startup_shortcut() -> Path:
    """Windows starts everything in this folder when you sign in."""
    return _start_menu() / "Startup" / "Jarvis.lnk"


def menu_shortcut() -> Path:
    return _start_menu() / "Jarvis.lnk"


def _make(link: Path, script: str, *args: str, about: str, app_id: str = "") -> Path:
    import win32com.client

    link.parent.mkdir(parents=True, exist_ok=True)
    shortcut = win32com.client.Dispatch("WScript.Shell").CreateShortcut(str(link))
    shortcut.TargetPath = str(pythonw())
    shortcut.Arguments = " ".join(f'"{a}"' if " " in a else a for a in (str(ROOT / script), *args))
    shortcut.WorkingDirectory = str(ROOT)
    shortcut.IconLocation = f"{ICON},0"
    shortcut.Description = about
    shortcut.Save()
    if app_id:
        from win32com.propsys import propsys, pscon

        store = propsys.SHGetPropertyStoreFromParsingName(str(link), None, 2, propsys.IID_IPropertyStore)   # 2: to write
        store.SetValue(pscon.PKEY_AppUserModel_ID, propsys.PROPVARIANTType(app_id))
        store.Commit()
    return link


def starts_with_windows() -> bool:
    return startup_shortcut().exists()


def start_with_windows(on: bool) -> bool:
    """Start Jarvis (only Jarvis, not the app) whenever you sign in to Windows. Returns the new state."""
    link = startup_shortcut()
    if on:
        _make(link, "main.py", "--background", about="Jarvis listens for \"Hey Jarvis\" in the background")
    else:
        link.unlink(missing_ok=True)
    return starts_with_windows()


def add_to_start_menu() -> Path:
    return _make(menu_shortcut(), "app.pyw", about="Jarvis: your assistant's window", app_id=APP_ID)
