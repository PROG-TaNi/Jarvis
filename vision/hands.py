"""Hand control: your index finger moves the mouse pointer, a pinch clicks, and an open palm ends it.

MediaPipe finds 21 points on a hand. Turning those into pointer movements and clicks is plain arithmetic, below.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tools import win
from vision.camera import NoPicture, cv

log = logging.getLogger("jarvis.hands")

# Which of the 21 points is what. Lines between them, for drawing a hand in the app.
_WRIST, _THUMB, _INDEX = 0, 4, 8
_FINGERS = ((6, 8), (10, 12), (14, 16), (18, 20))   # middle joint and tip
BONES = ((0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14), (14, 15),
         (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17))


class HandTracker:
    """Loading it takes 1 to 3 seconds and 90 MB of memory, so it only exists while hand control is on."""

    def __init__(self, model: Path):
        if not model.exists():
            raise NoPicture("models")
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.vision import HandLandmarker, HandLandmarkerOptions, RunningMode

        self._mp = mp
        self._net = HandLandmarker.create_from_options(HandLandmarkerOptions(
            base_options=BaseOptions(model_asset_buffer=model.read_bytes()), running_mode=RunningMode.VIDEO, num_hands=1,
            min_hand_detection_confidence=0.6, min_hand_presence_confidence=0.6, min_tracking_confidence=0.5))
        self._last_ms = 0

    def find(self, picture, at: float) -> np.ndarray | None:
        """The 21 points of a hand as x, y, depth (0 to 1 = the width and height of the picture), or None."""
        cv2 = cv()
        self._last_ms = max(self._last_ms + 1, int(at * 1000))   # it insists that time goes forward
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=cv2.cvtColor(picture, cv2.COLOR_BGR2RGB))
        hands = self._net.detect_for_video(image, self._last_ms).hand_landmarks
        return np.array([(p.x, p.y, p.z) for p in hands[0]], np.float32) if hands else None

    def close(self) -> None:
        self._net.close()


class Steady:
    """The "One Euro" filter: calm when the finger is still, quick when it moves."""

    def __init__(self, calm: float = 1.1, quick: float = 5.0):
        self._calm, self._quick = calm, quick
        self._at: float | None = None
        self._value = self._speed = np.zeros(2)

    def feed(self, value: np.ndarray, at: float) -> np.ndarray:
        if self._at is None or at - self._at > 0.5:   # the hand has just (re)appeared
            self._at, self._value, self._speed = at, value, np.zeros_like(value)
            return value
        dt = max(at - self._at, 1e-3)
        self._speed = self._speed + _weight(1.0, dt) * ((value - self._value) / dt - self._speed)
        cutoff = self._calm + self._quick * float(np.hypot(*self._speed))
        self._at, self._value = at, self._value + _weight(cutoff, dt) * (value - self._value)
        return self._value


def _weight(cutoff: float, dt: float) -> float:
    return 1 / (1 + 1 / (2 * math.pi * cutoff * dt))


@dataclass
class Gesture:
    """What the hand is doing in one picture."""
    point: tuple[float, float] | None = None   # where on the screen it points (0 to 1), or None to leave the pointer alone
    click: bool = False                        # click there
    stop: bool = False
    sign: str = ""                             # "point", "pinch" or "palm", for the app


class Gestures:
    """The limits come from a real hand's proportions (tests/fake_hand.py): its fingers bent into each gesture, seen from all
    sides, with the kind of errors the tracker makes. A finger's stretch is how far its tip is from the wrist, compared with
    its middle joint."""
    # The part of the picture that covers the whole screen. Smaller than the picture, so the hand stays in view.
    LEFT, RIGHT, TOP, BOTTOM = 0.20, 0.80, 0.12, 0.60
    DEPTH = 0.8                     # distances to the camera count for less, because the tracker is worse at those
    CLOSED, CLOSING = 0.30, 0.5     # a pinch: the tips of thumb and index finger are this close, as a part of the hand's size, and
    OPENED = 1.45                   # ... have at least halved their distance. It ends when they're this much further apart again
    FROM_KNUCKLE = 0.42             # ... and both are this far from the index finger's knuckle. In a fist, they end up next to it
    STILL, BEFORE = 0.95, 2         # the click goes to where you pointed this many pictures before the fingers were last this open
    OPEN = 0.36                     # further apart than this while pointing
    STRETCHED = 1.06                # in an open palm, every finger is at least this stretched
    POINTS, MORE = 1.0, 0.25        # the index finger points if it's this stretched, and this much more than the last two
    PALM_S = 0.7                    # how long an open palm has to be shown
    PINCH_S = 0.6                   # a pinch takes at most this long to close

    def __init__(self):
        self._steady = Steady()
        self._pinched = 0.0            # during a pinch: how close the fingers had to come for it
        self._closed = 0               # in how many pictures in a row it looked like one. The tracker stumbles now and then
        self._palm_since: float | None = None
        self._had_other_pose = False   # raising your hand to begin shows a palm too; that mustn't end it at once
        self._trail: deque[tuple[float, float, tuple[float, float]]] = deque(maxlen=20)   # when, how open, pointing where

    def feed(self, points: np.ndarray | None, at: float, aspect: float = 4 / 3) -> Gesture:
        if points is None:
            self._palm_since, self._pinched, self._closed = None, 0.0, 0
            return Gesture()
        p = points * np.array([aspect, 1, aspect], np.float32)
        size = _apart(p, _WRIST, 9) or 1e-6
        gap = _apart(p * np.array([1, 1, self.DEPTH], np.float32), _THUMB, _INDEX) / size
        stretch = [_apart(p, _WRIST, tip) / (_apart(p, _WRIST, joint) or 1e-6) for joint, tip in _FINGERS]
        if min(stretch) > self.STRETCHED and gap > self.CLOSED:   # an open palm
            self._palm_since = self._palm_since if self._palm_since is not None else at
            self._pinched, self._closed = 0.0, 0
            return Gesture(stop=at - self._palm_since >= (self.PALM_S if self._had_other_pose else 3 * self.PALM_S), sign="palm")
        self._palm_since, self._had_other_pose = None, True
        if self._pinched and gap < self._pinched * self.OPENED:
            return Gesture(sign="pinch")
        self._pinched = 0.0
        lately = [t for t in self._trail if at - t[0] <= self.PINCH_S]
        widest = max((g for _, g, _ in lately), default=0.0)
        limit = min(self.CLOSED, self.CLOSING * widest) if lately else self.CLOSED
        if gap < limit and min(_apart(p, _THUMB, 5), _apart(p, _INDEX, 5)) > self.FROM_KNUCKLE * size:
            self._closed += 1
            if self._closed < 2:
                return Gesture()
            self._pinched = limit
            self._trail.clear()
            # Closing the fingers pulls the fingertip along, so the click goes to where you pointed just before that. If you
            # weren't pointing at anything, as when a closed hand comes into view, there is nothing to click.
            last = next((n for n in reversed(range(len(lately))) if lately[n][1] >= self.STILL * widest), None)
            spot = None if last is None else lately[max(last - self.BEFORE, 0)][2]
            return Gesture(spot, click=spot is not None, sign="pinch")
        self._closed = 0
        if gap > self.OPEN and stretch[0] > self.POINTS and stretch[0] - (stretch[2] + stretch[3]) / 2 > self.MORE:
            x = (self.RIGHT - points[_INDEX][0]) / (self.RIGHT - self.LEFT)   # mirrored: your right is the screen's right
            y = (points[_INDEX][1] - self.TOP) / (self.BOTTOM - self.TOP)
            x, y = self._steady.feed(np.clip(np.array([x, y], np.float64), 0, 1), at)
            self._trail.append((at, gap, (float(x), float(y))))
            return Gesture((float(x), float(y)), sign="point")
        return Gesture()


def _apart(p: np.ndarray, a: int, b: int) -> float:
    return float(np.linalg.norm(p[a] - p[b]))


class Pointer(threading.Thread):
    """Glides the mouse pointer to where the finger points. The camera gives about 15 positions a second; this
    fills in the steps between them. It lets go at once when you use the real mouse, and stops for the kill switch."""

    STEP_S = 0.012
    DOUBLE_S, DOUBLE_PX = 0.6, 40   # a second click this soon and this near is meant for the same spot

    def __init__(self):
        super().__init__(name="pointer", daemon=True)
        self._target: tuple[float, float] | None = None
        self._click: tuple[float, float] | None = None
        self._clicked: tuple[float, tuple[int, int]] = (float("-inf"), (0, 0))
        self._set: tuple[int, int] | None = None   # where we put it last
        self._yield_until = 0.0
        self._news = threading.Event()
        self._over = False
        self.stopped_by: win.Stopped | None = None

    def to(self, x: float, y: float) -> None:
        """Glide there. 0 to 1 across the main screen."""
        self._target = self._on_screen(x, y)
        self._news.set()

    def click(self, x: float, y: float) -> None:
        """Click there."""
        self._click = self._on_screen(x, y)
        self._news.set()

    @staticmethod
    def _on_screen(x: float, y: float) -> tuple[float, float]:
        """Not the outermost pixels: a corner is the emergency stop, and that is for your real mouse."""
        width, height = win.screen_size()
        return 3 + x * (width - 7), 3 + y * (height - 7)

    def close(self) -> None:
        self._over = True
        self._news.set()

    def run(self) -> None:
        at: np.ndarray | None = None
        while not self._over:
            self._news.wait()
            self._news.clear()
            while not self._over and (self._target is not None or self._click is not None):
                here = win.pointer_at()
                if self._set is None or max(abs(here[0] - self._set[0]), abs(here[1] - self._set[1])) > 4:
                    if self._set is not None:   # you moved the real mouse: it wins for a moment
                        self._yield_until = time.monotonic() + 1.0
                    at, self._set = np.array(here, float), here
                if time.monotonic() < self._yield_until:
                    self._target = self._click = None
                    break
                if (click := self._click) is not None:
                    self._target = self._click = None
                    if not self._guarded(lambda: self._press(click)):
                        return
                    at = np.array(self._set, float)
                    continue
                target = np.array(self._target)
                at = at + (target - at) * 0.3 if np.hypot(*(target - at)) > 1 else target
                spot = round(float(at[0])), round(float(at[1]))
                if spot != self._set and not self._guarded(lambda: win.point_at(*spot)):
                    return
                self._set = spot
                if at is target:
                    self._target = None if self._target == tuple(target) else self._target
                    break
                time.sleep(self.STEP_S)

    def _press(self, where: tuple[float, float]) -> None:
        now, (before, spot) = time.monotonic(), self._clicked
        if now - before > self.DOUBLE_S or math.dist(where, spot) > self.DOUBLE_PX:
            spot = round(where[0]), round(where[1])
        self._set, self._clicked = spot, (now, spot)
        win.point_at(*spot)
        win.click()

    def _guarded(self, work) -> bool:
        try:
            work()
            return True
        except win.Stopped as e:   # the kill switch, or the real mouse was pushed into a corner
            self.stopped_by, self._over = e, True
            return False
