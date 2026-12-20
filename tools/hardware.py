"""The laptop itself: sound, screen, battery, network, media and power.

Thin wrappers around Windows, all in one place so the tests can swap them out.
"""
from __future__ import annotations

import ctypes
import logging
import shutil
import subprocess
from ctypes import wintypes as w
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("jarvis.hardware")


# --- sound and screen ---------------------------------------------------------------

def _speakers():
    from pycaw.pycaw import AudioUtilities

    return AudioUtilities.GetSpeakers().EndpointVolume   # whatever is the Windows default right now


def volume() -> tuple[int, bool]:
    """(0 to 100, muted?)"""
    s = _speakers()
    return round(s.GetMasterVolumeLevelScalar() * 100), bool(s.GetMute())


def set_volume(level: int) -> None:
    _speakers().SetMasterVolumeLevelScalar(level / 100, None)


def set_mute(on: bool) -> None:
    _speakers().SetMute(on, None)


def brightness() -> int | None:
    levels = _screen(lambda sbc, way: [level for level in sbc.get_brightness(method=way) if level is not None])
    return levels[0] if levels else None


def set_brightness(level: int) -> None:
    _screen(lambda sbc, way: sbc.set_brightness(level, method=way))


def _screen(work):
    """The laptop's own screen answers in a tenth of a second. Looking for other monitors can take
    several seconds, so that's only done if the laptop's own screen is off."""
    import screen_brightness_control as sbc

    for way in ("wmi", "vcp"):
        try:
            return work(sbc, way)
        except sbc.exceptions.ScreenBrightnessError as e:
            log.info("no screen through %s: %s", way, e)
    return None


# --- how it's doing ---------------------------------------------------------------------

@dataclass(frozen=True)
class Battery:
    percent: int
    plugged: bool
    minutes_left: int | None


def battery() -> Battery | None:
    import psutil

    b = psutil.sensors_battery()
    if b is None:
        return None
    known = not b.power_plugged and b.secsleft and 0 < b.secsleft < 86400 * 2
    return Battery(round(b.percent), bool(b.power_plugged), round(b.secsleft / 60) if known else None)


def load() -> dict[str, float]:
    """How busy the processor is (over half a second), and how full the memory and disk are. Sizes in GB."""
    import psutil

    memory, disk = psutil.virtual_memory(), shutil.disk_usage(Path.home().anchor)
    return {"cpu": psutil.cpu_percent(0.5), "ram_used": (memory.total - memory.available) / 2**30,
            "ram": memory.total / 2**30, "disk_free": disk.free / 1e9, "disk": disk.total / 1e9}


def networks() -> list[tuple[str, bool]]:
    """Connected networks as Windows names them (for Wi-Fi, usually its own name), and whether each has internet."""
    import comtypes.client

    manager = comtypes.client.CreateObject("{DCB00C01-570F-4A9B-8D69-199FDBA5723B}", dynamic=True)
    return [(str(n.GetName()), bool(n.IsConnectedToInternet)) for n in manager.GetNetworks(1)]


# --- radios and media (these use Windows' newer interface, which is asynchronous) ---------------

async def wifi() -> bool | None:
    """On, off, or None if there is no Wi-Fi adapter."""
    radio = await _wifi_radio()
    return None if radio is None else radio.state.name == "ON"


async def set_wifi(on: bool) -> bool:
    """Returns False if Windows doesn't allow it."""
    from winrt.windows.devices.radios import Radio, RadioAccessStatus, RadioState

    radio = await _wifi_radio()
    if radio is None or await Radio.request_access_async() != RadioAccessStatus.ALLOWED:
        return False
    return await radio.set_state_async(RadioState.ON if on else RadioState.OFF) == RadioAccessStatus.ALLOWED


async def _wifi_radio():
    from winrt.windows.devices.radios import Radio, RadioKind

    return next((r for r in await Radio.get_radios_async() if r.kind == RadioKind.WI_FI), None)


@dataclass(frozen=True)
class Playing:
    title: str
    artist: str
    playing: bool


async def _players():
    """The programs that are playing something, or could: (the main one, all of them)."""
    from winrt.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as Manager

    manager = await Manager.request_async()
    return manager.get_current_session(), list(manager.get_sessions())


def _is_playing(session) -> bool:
    info = session.get_playback_info()
    return bool(info) and info.playback_status.name == "PLAYING"


async def media(action: str) -> bool:
    """play, pause, next or previous. Returns False if there is nothing to control."""
    current, every = await _players()
    if current is None:
        return False
    if action == "pause":   # everything that makes a sound, not just the main one
        targets = [s for s in every if _is_playing(s)] or [current]
        return any([await s.try_pause_async() for s in targets])
    return bool(await {"play": current.try_play_async, "next": current.try_skip_next_async,
                       "previous": current.try_skip_previous_async}[action]())


async def is_playing() -> bool:
    """Is any program playing music or a video?"""
    return any(_is_playing(s) for s in (await _players())[1])


async def now_playing() -> Playing | None:
    current, every = await _players()
    session = next((s for s in every if _is_playing(s)), current)
    if session is None:
        return None
    about = await session.try_get_media_properties_async()
    return Playing(about.title or "", about.artist or "", _is_playing(session))


async def playing_in(program: str) -> Playing | None:
    """What this program is playing, or has paused."""
    session = next((s for s in (await _players())[1] if program in s.source_app_user_model_id.lower()), None)
    if session is None:
        return None
    about = await session.try_get_media_properties_async()
    return Playing(about.title or "", about.artist or "", _is_playing(session))


# --- screenshots -----------------------------------------------------------------------------

def screenshot(file: Path, area: tuple[int, int, int, int] | None = None) -> None:
    """Save the whole screen, or one area (left, top, right, bottom), as a PNG."""
    import mss
    import mss.tools

    with mss.MSS() as camera:
        where = camera.monitors[0] if area is None else \
            {"left": area[0], "top": area[1], "width": area[2] - area[0], "height": area[3] - area[1]}
        shot = camera.grab(where)
        file.parent.mkdir(parents=True, exist_ok=True)
        mss.tools.to_png(shot.rgb, shot.size, output=str(file))


# --- power --------------------------------------------------------------------------------------

def lock() -> None:
    ctypes.WinDLL("user32").LockWorkStation()


def _modern_standby() -> bool:
    """Newer laptops have no classic sleep: they sleep by turning the screen off (Modern Standby)."""
    capabilities = (ctypes.c_ubyte * 76)()
    failed = ctypes.WinDLL("powrprof").CallNtPowerInformation(4, None, 0, ctypes.byref(capabilities), ctypes.sizeof(capabilities))
    return not failed and bool(capabilities[20])   # the field AoAc: "always on, always connected"


def sleep() -> None:
    if _modern_standby():
        # SetSuspendState does nothing useful here. Ask one window only: if every window got this message, the
        # copies still waiting in their queues would keep switching the screen off after you wake the laptop.
        user32 = ctypes.WinDLL("user32")
        user32.GetShellWindow.restype = w.HWND
        user32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        user32.PostMessageW(user32.GetShellWindow(), 0x0112, 0xF170, 2)   # "turn the monitor off"
    else:
        ctypes.WinDLL("powrprof").SetSuspendState(False, False, False)


def shut_down(restart: bool = False) -> None:
    """Without /f and with no delay, so programs with unsaved work can still object."""
    subprocess.Popen(["shutdown.exe", "/r" if restart else "/s", "/t", "0"], creationflags=subprocess.CREATE_NO_WINDOW)
