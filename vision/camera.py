"""The webcam: opened when something needs it, closed as soon as nothing does.

Pictures exist in memory only. Nothing in this file writes one to disk or sends one anywhere.
All of it runs on one thread (see vision/eyes.py), because Windows wants a camera to be used by the thread that opened it.
"""
from __future__ import annotations

import logging
import os
import sys
import time
from typing import Callable

os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")   # with it, opening a camera can take 10 s or more

log = logging.getLogger("jarvis.camera")

Size = tuple[int, int]

# What is said when the camera can't help, in English and Hindi.
WHY = {
    "missing": ("I can't find a camera. On this laptop, the F10 key switches it on and off",
                "कैमरा नहीं मिला। इस लैपटॉप में F10 बटन से कैमरा चालू-बंद होता है"),
    "busy": ("another program is using the camera", "कोई और प्रोग्राम कैमरा इस्तेमाल कर रहा है"),
    "blocked": ("Windows doesn't let me use the camera. Have a look in Settings, Privacy and security, Camera",
                "विंडोज़ कैमरा इस्तेमाल नहीं करने दे रहा। सेटिंग्स में प्राइवेसी, कैमरा देख लो"),
    "black": ("the camera only shows black. Is its little cover closed?", "कैमरे में सब काला दिख रहा है। उसका ढक्कन बंद तो नहीं है?"),
    "dark": ("it's too dark for the camera", "कैमरे के लिए बहुत अँधेरा है"),
    "models": ("I'm missing some files for that. Run the model download again", "इसके लिए कुछ फ़ाइलें नहीं हैं। मॉडल डाउनलोड फिर से चला दो"),
    "stopped": ("I stopped looking", "देखना बंद कर दिया"),
}


class NoPicture(Exception):
    """There is no usable picture. `why` is one of the keys of WHY."""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why

    @property
    def words(self) -> tuple[str, str]:
        return WHY[self.why]


def cv():
    """OpenCV, loaded the first time it's needed. One thread is plenty for small pictures."""
    if "cv2" not in sys.modules:
        import cv2

        cv2.setNumThreads(1)
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
    return sys.modules["cv2"]


class Camera:
    def __init__(self, index: int = 0):
        self._index = index
        self._source = None
        self.size: Size | None = None

    @property
    def is_open(self) -> bool:
        return self._source is not None

    def open(self, size: Size) -> None:
        """Raises NoPicture. Opening it again in another size takes about half a second."""
        if self.is_open and self.size == size:
            return
        self.close()
        cv2, started = cv(), time.perf_counter()
        for way in (cv2.CAP_MSMF, cv2.CAP_DSHOW):   # the first one starts a second faster; the other is there in case it fails
            source = cv2.VideoCapture(self._index, way)
            if source.isOpened():
                source.set(cv2.CAP_PROP_FRAME_WIDTH, size[0])
                source.set(cv2.CAP_PROP_FRAME_HEIGHT, size[1])
                if source.read()[0]:
                    self._source, self.size = source, size
                    log.info("camera on (%dx%d, %.1f s)", *size, time.perf_counter() - started)
                    return
            source.release()
        raise NoPicture("busy" if used_by_others() else "blocked" if _not_allowed() else "missing")

    def read(self):
        """The newest picture: rows x columns x (blue, green, red)."""
        if not self.is_open:
            raise NoPicture("missing")
        ok, picture = self._source.read()
        if not ok or picture is None:
            self.close()
            raise NoPicture("busy" if used_by_others() else "missing")
        return picture

    def close(self) -> None:
        if self._source is not None:
            self._source.release()
            self._source, self.size = None, None
            log.info("camera off")

    def photo(self, size: Size, patience_s: float = 1.5, on_open: Callable[[], None] = lambda: None):
        """One good picture: waits until the camera has adjusted to the light, then picks the sharpest of a few."""
        cv2 = cv()
        self.open(size)
        on_open()
        started, last, steady = time.perf_counter(), None, 0
        while time.perf_counter() - started < patience_s and steady < 3:
            now = brightness(self.read())
            steady = steady + 1 if last is not None and abs(now - last) < 2.5 and now > 25 else 0
            last = now
        best, sharpest = None, -1.0
        for _ in range(4):
            picture = self.read()
            sharp = float(cv2.Laplacian(cv2.cvtColor(picture[::2, ::2], cv2.COLOR_BGR2GRAY), cv2.CV_32F).var())
            if sharp > sharpest:
                best, sharpest = picture, sharp
        if (why := too_dark(best)) == "black":
            raise NoPicture(why)
        return best


def brightness(picture) -> float:
    """0 (black) to 255 (white)."""
    return float(picture[::8, ::8].mean())


def too_dark(picture) -> str:
    """"black" if there is nothing at all to see (a closed cover), "dark" if a face could be missed, or ""."""
    level = brightness(picture)
    if level > 45:
        return ""
    cv2 = cv()
    areas = cv2.resize(picture, (8, 6), interpolation=cv2.INTER_AREA)
    return "black" if level < 34 and int(areas.max()) - int(areas.min()) < 12 else "dark"


# --- what Windows knows about the camera ------------------------------------------------------------------

_USES = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore"
_PERMISSIONS = rf"{_USES}\webcam"


def used_by_others(what: str = "webcam") -> bool:
    """Is another program, such as a video call, using a camera (or the "microphone") right now? Windows keeps a list."""
    import psutil

    own = psutil.Process().exe().replace("\\", "#").lower()
    try:
        return any(name.lower() != own and stopped == 0 for name, stopped in (_last_uses() if what == "webcam" else _last_uses(rf"{_USES}\{what}")))
    except OSError:
        return False


def _last_uses(permissions: str = _PERMISSIONS):
    import winreg

    for path in (permissions, rf"{permissions}\NonPackaged"):
        try:
            folder = winreg.OpenKey(winreg.HKEY_CURRENT_USER, path)
        except OSError:
            continue
        with folder:
            for i in range(winreg.QueryInfoKey(folder)[0]):
                name = winreg.EnumKey(folder, i)
                with winreg.OpenKey(folder, name) as program:
                    try:
                        started, stopped = (winreg.QueryValueEx(program, f"LastUsedTime{w}")[0] for w in ("Start", "Stop"))
                    except OSError:
                        continue
                    if started:
                        yield name, stopped


def _not_allowed() -> bool:
    import winreg

    for root, path in ((winreg.HKEY_LOCAL_MACHINE, _PERMISSIONS), (winreg.HKEY_CURRENT_USER, _PERMISSIONS),
                       (winreg.HKEY_CURRENT_USER, rf"{_PERMISSIONS}\NonPackaged")):
        try:
            with winreg.OpenKey(root, path) as key:
                if winreg.QueryValueEx(key, "Value")[0] == "Deny":
                    return True
        except OSError:
            continue
    return False
