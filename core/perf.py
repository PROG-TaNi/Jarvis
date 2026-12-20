"""Full CPU speed while answering, normal while idle.

Windows treats an app without a focused window as background work: it lowers its
clock speed and prefers the efficient cores, which made speech synthesis about
5x slower on this laptop. Both calls below are documented Windows settings that
affect only this process. Nothing here needs admin rights.
"""
from __future__ import annotations

import ctypes
import logging
import sys
import threading
from ctypes import wintypes

log = logging.getLogger("jarvis.perf")

_PROCESS_POWER_THROTTLING = 4
_EXECUTION_SPEED = 0x1


class _PowerThrottling(ctypes.Structure):
    _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]


class _CpuSet(ctypes.Structure):  # SYSTEM_CPU_SET_INFORMATION
    _fields_ = [
        ("Size", wintypes.DWORD), ("Type", ctypes.c_int),
        ("Id", wintypes.DWORD), ("Group", wintypes.WORD),
        ("LogicalProcessorIndex", ctypes.c_ubyte), ("CoreIndex", ctypes.c_ubyte),
        ("LastLevelCacheIndex", ctypes.c_ubyte), ("NumaNodeIndex", ctypes.c_ubyte),
        ("EfficiencyClass", ctypes.c_ubyte), ("AllFlags", ctypes.c_ubyte),
        ("Reserved", wintypes.DWORD), ("AllocationTag", ctypes.c_uint64),
    ]


def fast_cores() -> list[int]:
    """Logical CPUs of the performance cores, or [] if all cores are the same kind."""
    if sys.platform != "win32":
        return []
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    need = wintypes.ULONG(0)
    k.GetSystemCpuSetInformation(None, 0, ctypes.byref(need), None, 0)
    if not need.value:
        return []
    buf = (ctypes.c_ubyte * need.value)()
    if not k.GetSystemCpuSetInformation(buf, need, ctypes.byref(need), None, 0):
        return []
    sets, at = [], 0
    while at < need.value:
        info = _CpuSet.from_buffer_copy(buf, at)
        sets.append((info.EfficiencyClass, info.Group, info.LogicalProcessorIndex))
        at += info.Size
    best = max(s[0] for s in sets)
    if all(s[0] == best for s in sets) or any(s[1] for s in sets):
        return []
    return sorted(s[2] for s in sets if s[0] == best)


class Booster:
    """on() / off() are cheap and safe to call from any thread, any number of times.

    Each user has a name ("talk", "hands"). Full speed lasts until nobody needs it any more.
    """

    def __init__(self, enabled: bool = True):
        self._lock = threading.Lock()
        self._on = False
        self._users: set[str] = set()
        self._enabled = enabled and sys.platform == "win32"
        self._fast: list[int] = []
        self._all: list[int] = []
        if not self._enabled:
            return
        try:
            import psutil

            self._proc = psutil.Process()
            self._all = self._proc.cpu_affinity()
            self._fast = [c for c in fast_cores() if c in self._all]
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.GetCurrentProcess.restype = wintypes.HANDLE
            k.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
            self._k = k
        except Exception as e:  # noqa: BLE001  (an optimisation must never stop Jarvis from starting)
            log.info("CPU boost unavailable: %s", e)
            self._enabled = False

    def on(self, who: str = "talk") -> None:
        with self._lock:
            self._users.add(who)
        self._set(True)

    def off(self, who: str = "talk") -> None:
        with self._lock:
            self._users.discard(who)
            if self._users:
                return
        self._set(False)

    def _set(self, on: bool) -> None:
        if not self._enabled:
            return
        with self._lock:
            if on == self._on:
                return
            self._on = on
            try:
                # Controlled + not throttled = full speed; not controlled = let Windows decide.
                state = _PowerThrottling(1, _EXECUTION_SPEED if on else 0, 0)
                self._k.SetProcessInformation(self._k.GetCurrentProcess(), _PROCESS_POWER_THROTTLING,
                                              ctypes.byref(state), ctypes.sizeof(state))
                if self._fast:
                    self._proc.cpu_affinity(self._fast if on else self._all)
            except Exception as e:  # noqa: BLE001
                log.info("CPU boost failed, carrying on without it: %s", e)
                self._enabled = False
