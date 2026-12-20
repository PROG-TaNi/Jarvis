"""Jarvis's body: a holographic sphere in real 3D, with rings that revolve around it.

Everything is made of thousands of points on lines in space: a shell of glittering chips, a broken cage with rungs, an inner shell, ribbons
around a bright core, and three rings like a gyroscope's. For each picture every part is turned around its own axis, seen in perspective (what is
at the back is smaller and dimmer), added up into a picture of brightness, given a glow, and coloured. That takes a millisecond or two on one
processor core, so it needs no graphics chip, and any colour costs the same.

`Hologram` is plain numpy. `HoloSphere` is the same as a Qt Quick item, for the app and the desktop pet.
"""
from __future__ import annotations

import colorsys
from functools import lru_cache

import numpy as np

_F = np.float32
_DEPTH = 3.4          # how far away the eye is, in radii: smaller = more perspective
_STEPS = 1024         # brightness levels with a colour of their own
_CELLS = 72           # the glow is worked out on a grid of this size, because it's soft anyway

# part: (axis it turns around, degrees per second, where it starts)
_TURNS = {
    "shell": ((0.18, 1.0, 0.10), 16.0, 0.0),
    "cage": ((-0.42, 1.0, 0.25), -11.0, 40.0),
    "inner": ((0.9, 0.35, -0.2), 24.0, 10.0),
    "ribbon": ((0.25, -0.35, 1.0), 38.0, 0.0),
    "ring0": ((0.25, 1.0, 0.0), 34.0, 20.0),
    "ring1": ((1.0, 0.22, 0.15), 27.0, 75.0),
    "ring2": ((0.7, 0.75, 0.0), -22.0, 130.0),
}


def _unit(v) -> np.ndarray:
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def turn(axis, degrees: float) -> np.ndarray:
    """The matrix that turns space around an axis."""
    x, y, z = _unit(axis)
    a = np.radians(degrees)
    c, s, t = np.cos(a), np.sin(a), 1 - np.cos(a)
    return np.array([[t * x * x + c, t * x * y - s * z, t * x * z + s * y], [t * x * y + s * z, t * y * y + c, t * y * z - s * x], [t * x * z - s * y, t * y * z + s * x, t * z * z + c]], _F)


def _on_sphere(longitude, latitude, radius) -> np.ndarray:
    c = np.cos(latitude)
    return np.stack(np.broadcast_arrays(c * np.sin(longitude), np.sin(latitude), c * np.cos(longitude))) * radius


class _Lines:
    """Collects lines as points, close enough together to look unbroken at this size."""

    def __init__(self, pixels: float):
        self._pixels, self._p, self._i = pixels, [], []
        self._line = []   # which line each point belongs to

    def add(self, curve, length: float, bright: float, thick: float = 0.0, rng=None, fade: bool = True) -> None:
        """`curve` gives the places for values from 0 to 1. `thick` scatters the points a little around the line."""
        n = max(2, int(length * self._pixels * (1.1 + 60 * thick)))
        t = (np.arange(n) + 0.5) / n
        p = np.broadcast_to(curve(t), (3, n)).astype(_F)
        if thick:
            p = p + rng.normal(0, thick, (3, n)).astype(_F)
        self._p.append(p)
        self._line.append(np.full(n, len(self._line)))
        self._i.append(np.full(n, bright / (1 + 18 * thick), _F) * ((np.sin(np.pi * t) ** 0.5).astype(_F) if fade else 1))

    def done(self) -> tuple[np.ndarray, np.ndarray]:
        return np.concatenate(self._p, 1), np.concatenate(self._i), np.concatenate(self._line)


def _shell(pixels: float, rng) -> tuple:
    """Chips of light on a sphere, crowded along some circles of latitude, with a few screens and long thin lines among them."""
    to, heights = _Lines(pixels), np.array([-62, -44, -30, -15, -4, 9, 21, 37, 52, 68])
    for _ in range(620):
        lat = np.radians(rng.choice(heights) + rng.normal(0, 3.2)) if rng.random() < 0.72 else np.arcsin(rng.uniform(-0.97, 0.97))
        lon, r = rng.uniform(0, 2 * np.pi), 0.70 + rng.normal(0, 0.012)
        size, bright = rng.gamma(2.0, 0.026), rng.choice([0.5, 0.9, 1.6, 2.8], p=[0.4, 0.33, 0.2, 0.07])
        if rng.random() < 0.74:
            to.add(lambda t: _on_sphere(lon + t * size / max(0.2, np.cos(lat)), lat, r), size, bright, fade=False)
        else:
            to.add(lambda t: _on_sphere(lon, lat + t * size * 0.8, r), size * 0.8, bright, fade=False)
    for _ in range(26):   # long thin lines around it
        lat, lon, span = np.arcsin(rng.uniform(-0.93, 0.93)), rng.uniform(0, 2 * np.pi), rng.uniform(0.5, 2.4)
        to.add(lambda t: _on_sphere(lon + t * span, lat, 0.70), span * np.cos(lat) * 0.7, 0.34)
    for _ in range(12):
        lon, low, span = rng.uniform(0, 2 * np.pi), rng.uniform(-1.2, 0.1), rng.uniform(0.5, 1.5)
        to.add(lambda t: _on_sphere(lon, low + t * span, 0.70), span * 0.7, 0.3)
    for _ in range(9):    # little screens: a few parallel strokes
        lat, lon, wide = np.arcsin(rng.uniform(-0.8, 0.8)), rng.uniform(0, 2 * np.pi), rng.uniform(0.08, 0.2)
        for k in range(rng.integers(3, 7)):
            to.add(lambda t: _on_sphere(lon + t * wide, lat + k * 0.035, 0.715), wide * 0.7, 0.8, fade=False)
    return to.done()


def _cage(pixels: float, rng) -> tuple:
    """Broken arcs outside the shell, and rungs between them, like the half-finished outer ring in the film."""
    to = _Lines(pixels)
    for _ in range(15):
        tilt, start, span, r = turn(rng.normal(size=3), rng.uniform(0, 360)), rng.uniform(0, 2 * np.pi), rng.uniform(0.5, 2.0), rng.choice([0.79, 0.82, 0.86])
        to.add(lambda t: tilt @ _on_sphere(start + t * span, 0 * t, r), span * r, rng.uniform(0.5, 1.1), 0.0035, rng)
    for _ in range(7):    # patches of rungs, each along a piece of a circle
        tilt, start, gap = turn(rng.normal(size=3), rng.uniform(0, 360)), rng.uniform(0, 2 * np.pi), rng.uniform(0.05, 0.085)
        for k in range(rng.integers(6, 15)):
            a, r0, r1 = start + k * gap + rng.normal(0, 0.008), rng.uniform(0.70, 0.75), rng.uniform(0.80, 0.88)
            to.add(lambda t: tilt @ _on_sphere(a, 0 * t, r0 + (r1 - r0) * t), r1 - r0, rng.uniform(0.5, 1.5), fade=False)
            if rng.random() < 0.5:
                to.add(lambda t: tilt @ _on_sphere(a + (t - 0.5) * gap * 0.8, 0 * t, r1), gap * 0.8, 1.8, fade=False)
    for _ in range(150):  # sparks
        lon, lat, r, size = rng.uniform(0, 2 * np.pi), np.arcsin(rng.uniform(-1, 1)), rng.uniform(0.75, 0.90), rng.uniform(0.008, 0.035)
        to.add(lambda t: _on_sphere(lon + t * size, lat, r), size, rng.uniform(0.5, 2.0), fade=False)
    return to.done()


def _inner(pixels: float, rng) -> tuple:
    to = _Lines(pixels)
    for _ in range(170):
        lat, lon, size = np.arcsin(rng.uniform(-0.95, 0.95)), rng.uniform(0, 2 * np.pi), rng.gamma(2.0, 0.03)
        to.add(lambda t: _on_sphere(lon + t * size, lat, 0.47), size * 0.6, rng.choice([0.4, 0.8, 1.5]), fade=False)
    for _ in range(9):
        tilt, start, span = turn(rng.normal(size=3), rng.uniform(0, 360)), rng.uniform(0, 2 * np.pi), rng.uniform(0.9, 2.8)
        to.add(lambda t: tilt @ _on_sphere(start + t * span, 0 * t, 0.47), span * 0.47, 0.8, 0.004, rng)
    for _ in range(26):   # streaks from the core outwards
        way, r0, r1 = _unit(rng.normal(size=3)), rng.uniform(0.14, 0.25), rng.uniform(0.35, 0.66)
        to.add(lambda t: way[:, None] * (r0 + (r1 - r0) * t), r1 - r0, 0.3)
    return to.done()


def _ribbon(pixels: float, rng) -> tuple:
    """Broad strokes of light that wind around the core."""
    to = _Lines(pixels)
    for start, r0, r1, span, lift, bright in ((0.0, 0.12, 0.40, 4.4, 0.10, 1.0), (2.3, 0.16, 0.33, 3.4, -0.12, 0.85), (4.1, 0.10, 0.23, 4.9, 0.05, 1.15)):
        for k in range(4):
            off = k * 0.011
            to.add(lambda t: np.stack([(r0 + off + (r1 - r0) * t) * np.cos(start + span * t), (r0 + off + (r1 - r0) * t) * np.sin(start + span * t), lift * np.sin(3 * t + k * 0.08)]),
                   span * (r0 + r1) / 2, bright * (0.55 if k in (0, 3) else 0.9), 0.0025, rng)
    to.add(lambda t: np.stack([0.095 * np.cos(2 * np.pi * t), 0.095 * np.sin(2 * np.pi * t), 0 * t]), 0.6, 1.1, 0.003, rng, fade=False)
    return to.done()


def _ring(pixels: float, rng, radius: float, kind: int) -> tuple:
    """One ring that revolves around the sphere. Its points keep their angle, for the light that runs along it."""
    to = _Lines(pixels)
    flat = lambda a, r: np.stack([r * np.cos(a), r * np.sin(a), 0 * a])   # noqa: E731
    to.add(lambda t: flat(2 * np.pi * t, radius), 2 * np.pi * radius, 0.62, 0.0015, rng, fade=False)
    if kind == 0:         # a second line and short ticks between the two
        to.add(lambda t: flat(2 * np.pi * t, radius - 0.035), 2 * np.pi * radius, 0.3, fade=False)
        for k in range(60):
            if k % 10 < 7:
                to.add(lambda t: flat(2 * np.pi * k / 60 + 0 * t, radius - 0.032 * t), 0.032, 0.7, fade=False)
    elif kind == 1:       # bold pieces
        for k in range(5):
            to.add(lambda t: flat(2 * np.pi * (k / 5 + 0.1 * t), radius + 0.012), 0.6 * radius, 1.0, 0.003, rng)
    else:                 # beads
        for k in range(16):
            to.add(lambda t: flat(2 * np.pi * k / 16 + 0.03 * t, radius), 0.03, 2.4, 0.004, rng, fade=False)
    return to.done()


@lru_cache(maxsize=4)
def _geometry(pixels: int, seed: int) -> dict[str, tuple]:
    """All lines as points, for lines of this density. It takes a moment, so it's kept."""
    rng = np.random.default_rng(seed)
    return {"shell": _shell(pixels, rng), "cage": _cage(pixels, rng), "inner": _inner(pixels, rng), "ribbon": _ribbon(pixels, rng),
            "ring0": _ring(pixels, rng, 0.945, 0), "ring1": _ring(pixels, rng, 0.905, 1), "ring2": _ring(pixels, rng, 0.965, 2)}


class _Canvas:
    """Adds up points of light. All its memory is taken once: asking Windows for a new megabyte in every picture costs more than the drawing."""

    def __init__(self, side: int, points: int):
        self.side, self.sharp, self.soft = side, np.zeros(side * side, _F), np.zeros(_CELLS * _CELLS, _F)
        self.sum, self._wide = np.empty((side, side), _F), np.empty((side, _CELLS), _F)
        self.levels, self.pixels = np.empty((side, side), np.intp), np.empty((side, side), np.uint32)
        self._at, self._n = np.empty(points, np.intp), np.empty((2, points), np.int32)
        self._w = np.empty((6, points), _F)
        cells = (np.arange(_CELLS) + 0.5) / _CELLS

        def near(a: np.ndarray, sigma: float) -> np.ndarray:
            k = np.exp(-0.5 * ((a[:, None] - cells[None]) / sigma) ** 2)
            k[k < 1e-4] = 0   # processors are ten times slower with numbers like 1e-40
            return (k / k.sum(1, keepdims=True)).astype(_F)

        self._narrow, self._broad = near(cells, 0.011), near(cells, 0.048)
        at = (np.arange(side) + 0.5) / side
        self._up = near(at, 0.72 / _CELLS) * np.clip(np.minimum(at, 1 - at) / 0.045, 0, 1).astype(_F)[:, None]   # the glow fades out before the picture ends

    def light(self, x: np.ndarray, y: np.ndarray, bright: np.ndarray) -> None:
        """Points at x and y, from 0 to 1 across the picture."""
        self._add(x, y, bright, self.sharp, self.side)
        self._add(x, y, bright, self.soft, _CELLS)

    def _add(self, x, y, bright, out, side: int) -> None:
        """Each point is shared between the four pixels around it, so it glides instead of jumping."""
        n = x.size
        fx, fy, low, high, w, _ = (row[:n] for row in self._w)
        (ix, iy), at = self._n[:, :n], self._at[:n]
        for a, f, i in ((x, fx, ix), (y, fy, iy)):
            np.multiply(a, side, out=f)
            f -= 0.5
            np.clip(f, 0, side - 2.01, out=f)
            i[:] = f
            f -= i
        np.multiply(iy, side, out=at, casting="unsafe")
        at += ix
        out[:] = 0
        np.multiply(bright, fy, out=high), np.subtract(bright, high, out=low)
        for part, down in ((low, 0), (high, side)):
            at += down
            np.multiply(part, fx, out=w), np.subtract(part, w, out=part)
            np.add.at(out, at, part)
            at += 1
            np.add.at(out, at, w)
            at -= 1

    def finish(self) -> np.ndarray:
        """The sharp lines plus their glow, near and far."""
        soft, small = self.soft.reshape(_CELLS, _CELLS), (self.side / _CELLS) ** 2
        glow = (self._narrow @ soft @ self._narrow.T) * (1.15 / small) + (self._broad @ soft @ self._broad.T) * (1.1 / small)
        np.matmul(np.matmul(self._up, glow, out=self._wide), self._up.T, out=self.sum)
        sharp = self.sharp.reshape(self.side, self.side)
        sharp *= 0.62
        self.sum += sharp
        return self.sum

    def coloured(self, palette: np.ndarray) -> np.ndarray:
        self.sum *= _STEPS / 4
        np.minimum(self.sum, _STEPS - 1, out=self.sum)
        self.levels[...] = self.sum
        return palette.take(self.levels, out=self.pixels, mode="clip")


class Hologram:
    """The sphere at one size. `step` moves it on, `picture` draws it."""

    def __init__(self, side: int, seed: int = 11):
        self.side, self._half = side, 0.468           # the radius, in parts of the picture
        rng = np.random.default_rng(seed)
        radius = side * self._half
        dense = next((d for d in (64, 96, 130, 165) if radius <= d), 200)   # points for one radius of line. In steps, so a slightly bigger one needs no new points
        parts = _geometry(round(dense * 0.72), seed)
        self._parts, at = [], 0
        for name, (p, _, _) in parts.items():
            self._parts.append((name, slice(at, at + p.shape[1]), p))
            at += p.shape[1]
        self._bright = np.concatenate([i for _, i, _ in parts.values()]) * (0.82 / 0.72 * min(radius, 200) / dense * (radius / 105) ** (0.95 if radius < 105 else -0.35) * max(1.0, radius / 200) ** 1.2)   # as bright at every size
        self._p, self._b = np.empty((3, at), _F), np.empty(at, _F)
        self._angle = {name: start for name, (_, _, start) in _TURNS.items()}
        self._edge = next(s.start for name, s, _ in self._parts if name == "ring0")   # from here on: the rings
        self._along = {name: (np.arctan2(p[1], p[0]) / (2 * np.pi) % 1).astype(_F) for name, _, p in self._parts if name.startswith("ring")}
        lines = parts["cage"][2]
        self._wild = (rng.random(lines[-1] + 1)[lines] ** 2 * 0.9 + rng.random(lines.size) * 0.1).astype(_F)
        self._body, self._rings = _Canvas(side, at), None
        n = int(side * 0.31)                          # the core: a hot point in a wide glow that ends before this square does
        y, x = np.mgrid[-n:n + 1, -n:n + 1] / radius
        d = x * x + y * y
        self._core = ((1.9 / (1 + d * 420) ** 1.5 + 0.40 * np.exp(-d * 34)) * np.clip(1.6 - np.sqrt(d) * 2.55, 0, 1)).astype(_F)
        self.run = self.clock = 0.0                   # the light that runs along the rings; the time

    def take_pose(self, other: Hologram) -> None:
        self._angle, self.run, self.clock = dict(other._angle), other.run, other.clock

    def step(self, seconds: float) -> None:
        self.clock += seconds
        self.run = (self.run + seconds * 0.16) % 1
        for name, (_, speed, _) in _TURNS.items():
            self._angle[name] = (self._angle[name] + speed * seconds) % 360

    def picture(self, palette: np.ndarray, rings: np.ndarray | None = None, level: float = 0.0, gaze: tuple[float, float] = (0.0, 0.0), core: float = 1.0, blink: float = 1.0):
        """The pixels of the body, and of the rings if they have colours of their own. They are overwritten by the next picture.

        `level`: the voice, 0 to 1. `gaze`: where the core looks, -1 to 1."""
        look = turn((0, 1, 0), gaze[0] * 16) @ turn((1, 0, 0), -gaze[1] * 14)   # the whole body turns a little towards what it looks at
        bright = self._b
        bright[:] = self._bright
        for name, where, p in self._parts:
            if name == "cage" and level > 0.01:       # the voice pushes the outer parts away, each by its own measure
                p = p * (1 + level * 0.15 * self._wild)
            np.matmul(look @ turn(_TURNS[name][0], self._angle[name]), p, out=self._p[:, where])
            if name.startswith("ring"):
                behind = (self.run * (1 + int(name[-1]) % 2) - self._along[name]) % 1
                bright[where] *= 0.75 + 2.6 * np.exp(-behind * 9)
        x, y, z = self._p
        bright *= np.clip(0.62 + 0.62 * z, 0.14, 1.5)
        bright *= 1 + level * 0.8
        near = self._half * _DEPTH / (_DEPTH - z)
        x *= near
        y *= -near
        x += 0.5
        y += 0.5
        e = None if rings is None else self._edge
        self._body.light(x[:e], y[:e], bright[:e])
        total = self._body.finish()
        self._put_core(total, gaze, core * (1 + level * 0.9 + 0.08 * np.sin(self.clock * 2.1)), blink)
        body = self._body.coloured(palette)
        if rings is None:
            return body, None
        if self._rings is None:
            self._rings = _Canvas(self.side, x.size - self._edge)
        self._rings.light(x[e:], y[e:], bright[e:])
        self._rings.finish()
        return body, self._rings.coloured(rings)

    def _put_core(self, total: np.ndarray, gaze, strength: float, blink: float) -> None:
        stamp, n = self._core, self._core.shape[0] // 2
        if blink < 0.98:                              # its eyelid: fewer of the rows
            rows = int(n * max(0.08, blink))
            stamp = stamp[np.linspace(0, 2 * n, 2 * rows + 1).astype(int)]
        high = stamp.shape[0] // 2
        cx, cy = (round(self.side * (0.5 + g * 0.063)) for g in gaze)
        total[cy - high:cy + high + 1, cx - n:cx + n + 1] += stamp * strength


@lru_cache(maxsize=64)
def colours(rgb: tuple[int, int, int], power: float = 1.0) -> np.ndarray:
    """The colour for each brightness level, as 32-bit pixels with the transparency multiplied in: from a deep shade, through the colour itself, to nearly white."""
    h, s, v = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))
    warm = np.cos(2 * np.pi * (h - 1 / 12))                     # 1 for orange, -1 for blue
    deep = colorsys.hsv_to_rgb((h - 0.035 * max(0, warm) + 0.02 * max(0, -warm)) % 1, min(1, s * 1.08), v * 0.72)
    light = colorsys.hsv_to_rgb((h + 0.03 * max(0, warm) - 0.05 * max(0, -warm)) % 1, s * 0.42, 1)
    white = colorsys.hsv_to_rgb((h + 0.04 * max(0, warm) - 0.06 * max(0, -warm)) % 1, s * 0.12, 1)
    x = np.linspace(0, 4, _STEPS) * power
    shade = np.stack([np.interp(x, (0, 0.35, 1.1, 2.6), [c[k] for c in (deep, (np.array(rgb) / 255), light, white)]) for k in range(3)], 1)
    alpha = np.clip(1 - np.exp(-2.3 * x), 0, 1)
    full = np.concatenate([shade * alpha[:, None], alpha[:, None]], 1)
    r, g, b, a = (np.clip(full, 0, 1) * 255).round().astype(np.uint32).T
    return (a << 24 | r << 16 | g << 8 | b).astype(np.uint32)


def glass(side: int, rgb: tuple[int, int, int]) -> np.ndarray:
    """What is behind the lights: dark glass with a glow in the middle and a halo, so the hologram can be seen on a white page too."""
    y, x = np.mgrid[0:side, 0:side]
    r = np.hypot(x - (side - 1) / 2, y - (side - 1) / 2) / (side * 0.468)
    edge = 0.735
    body = np.clip((edge - r) / 0.07, 0, 1) * (0.66 + 0.16 * np.clip(r / edge, 0, 1) ** 2)
    halo = np.where(r > edge - 0.07, 0.34 * np.clip(1 - (r - edge + 0.07) / (1.02 - edge), 0, 1) ** 2.2, 0) * (1 - body)
    colour = np.array(rgb, float)
    inside = colour * 0.07 + np.array([2, 3, 6]) + colour * 0.5 * np.clip(1 - r / edge, 0, 1)[..., None] ** 1.5
    out = np.concatenate([np.clip(inside * body[..., None] + colour * halo[..., None], 0, 255), np.clip(body + halo, 0, 1)[..., None] * 255], 2).round().astype(np.uint32)
    return (out[..., 3] << 24 | out[..., 0] << 16 | out[..., 1] << 8 | out[..., 2]).astype(np.uint32)
