"""A hand for the tests, with the proportions of a real one: the 21 points MediaPipe measured on a waving hand in a public
NASA photo, in millimetres. Its fingers bend like real ones, and it can be looked at from any side."""
import itertools
from functools import lru_cache

import numpy as np

_REAL = np.array([[9, 108, -31], [33, 77, -23], [49, 46, -20], [55, 11, -11], [57, -17, -3], [23, -2, 5], [18, -28, -2], [19, -50, -8], [16, -68, -31],
                  [0, 0, 0], [-3, -36, -13], [-3, -56, -29], [1, -77, -44], [-16, 7, -18], [-16, -22, -30], [-15, -41, -41], [-12, -61, -55],
                  [-26, 25, -34], [-30, 4, -40], [-28, -18, -48], [-29, -37, -56]], float) / 1000
_BENT, _STRAIGHT = (75, 95, 45), (5, 5, 3)   # degrees at the knuckle, the middle joint and the last one
# How far each finger is bent, and where the tip of the thumb goes: to the tip of the index finger, onto a bent finger, or nowhere
POSES = {
    "point": ((_STRAIGHT, _BENT, _BENT, _BENT), 11), "point, thumb out": ((_STRAIGHT, _BENT, _BENT, _BENT), None),
    "point, relaxed": (((15, 15, 8), (60, 80, 35), (65, 85, 35), (60, 80, 35)), 11),
    "pinch": (((45, 50, 25), (55, 70, 30), (65, 80, 35), (65, 80, 35)), 8), "pinch, OK sign": (((50, 55, 25), (20, 15, 8), (12, 10, 5), (8, 8, 5)), 8),
    "palm": (None, None), "palm, fingers together": (((0, 2, 2),) * 4, None), "fist": ((_BENT,) * 4, 11),
    "relaxed": (((30, 35, 15), (35, 40, 20), (40, 45, 20), (40, 45, 20)), None),
}
VIEWS = list(itertools.product((-35, -15, 0, 15, 35), (-35, -15, 0, 15, 35), (-30, 0, 25), (0.4, 0.65)))   # roll, yaw, pitch, metres away


def _unit(v):
    return v / np.linalg.norm(v)


def _turn(axis, degrees) -> np.ndarray:
    """A rotation, as a matrix."""
    a, (x, y, z) = np.radians(degrees), _unit(np.asarray(axis, float))
    k = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
    return np.eye(3) + np.sin(a) * k + (1 - np.cos(a)) * k @ k


@lru_cache(None)
def _view(roll, yaw, pitch) -> np.ndarray:
    return _turn((0, 0, 1), roll) @ _turn((1, 0, 0), pitch) @ _turn((0, 1, 0), yaw)


@lru_cache(None)
def _bent(pose: str) -> np.ndarray:
    (bends, thumb), h = POSES[pose], _REAL.copy()
    across = h[5] - h[17]
    for f, angles in enumerate(bends or ()):
        base = 5 + 4 * f
        straight, total = _unit(_REAL[base + 3] - _REAL[base]), 0
        for i, angle in enumerate(angles):
            total += angle
            h[base + i + 1] = h[base + i] + _turn(across, total) @ straight * np.linalg.norm(_REAL[base + i + 1] - _REAL[base + i])
    if thumb:
        pad = _unit(np.cross(h[8] - h[5], across)) * 0.009 if thumb == 8 else 0   # two fingertips touch; they don't merge
        reach = h[thumb] + pad - h[1]
        for i, part in ((2, .40), (3, .74), (4, 1.0)):
            h[i] = h[1] + reach * part
    return h


def hand(pose="point", x=0.5, y=0.4, roll=0, yaw=0, pitch=0, away=0.5, *, back=False, towards="", part=0.0, anchor=None, rng=None, noise=0.0025) -> np.ndarray:
    """What MediaPipe would report: 21 points in a 4:3 picture from a webcam with a 60 degree view. The palm faces the camera, or the `back`
    of the (other) hand. The tip of the index finger is at (x, y), unless `anchor` says where the knuckle of the middle finger is. `towards`
    and `part`: on the way to another pose."""
    h = _bent(pose)
    if towards:
        h = h * (1 - part) + _bent(towards) * part
    up = _unit(h[9] - h[0])
    side = _unit((h[5] - h[17]) - ((h[5] - h[17]) @ up) * up)
    q = (h - h[9]) @ np.stack([side, -up, np.cross(side, up) if back else np.cross(up, side)]).T @ _view(roll, yaw, pitch).T
    z, focal = away + q[:, 2], 0.87
    p = np.stack([focal * q[:, 0] / z, focal * q[:, 1] / z * 4 / 3, focal * (q[:, 2] - q[0, 2]) / away], 1)
    p[:, :2] += np.array(anchor if anchor else (x, y)) - p[9 if anchor else 8, :2]
    if rng is not None:
        p += rng.normal(0, noise, p.shape) * [1, 4 / 3, 2]
    return p.astype(np.float32)


def movement(rng, start: str, end: str, fps: float = 15, depth_error: float = 0.06):
    """Half a second in one pose, then into another and back, seen from a random side: (time, points) for every picture.
    Trackers judge the distance to the camera badly, and it stays wrong in the same way for a while."""
    view = {"roll": rng.uniform(-30, 30), "yaw": rng.uniform(-35, 35), "pitch": rng.uniform(-25, 20), "away": rng.uniform(0.35, 0.7),
            "back": rng.random() < 0.3}
    there, stay, where = rng.uniform(0.12, 0.45), rng.uniform(0.15, 0.45), (rng.uniform(0.4, 0.6), rng.uniform(0.4, 0.55))
    size = 0.083 / view["away"]   # of the hand, in the picture
    wrong = rng.normal(0, 1, (21, 3)) * size * [0.03, 0.04, depth_error]
    at, back = rng.uniform(0, 1 / fps), 0.6 + there + stay
    while at < back + there + 0.3:
        part = min(max((at - 0.6) / there, 0), 1) if at < back else max(1 - (at - back) / there, 0)
        yield at, (hand(start, anchor=where, towards=end, part=part, noise=0, **view) + wrong + rng.normal(0, 1, (21, 3)) * [0.0025, 0.0033, 0.03 * size]).astype(np.float32)
        at += 1 / fps
