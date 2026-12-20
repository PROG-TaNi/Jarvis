"""Draws Jarvis's pictures into ui/assets, from numbers only (no outside pictures):

  orb/   the gold holographic orb, in layers that the app turns at different speeds
  hud/   the cyan rings around it, and the window's backdrop
  jarvis.ico / jarvis.png and tray-*.ico   the purple logo on a transparent background: the app icon and the icons by the clock

    .venv\\Scripts\\python scripts\\make_art.py           # everything
    .venv\\Scripts\\python scripts\\make_art.py --logo    # only the logo
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "ui" / "assets"
TAU = 2 * math.pi


def _lut(stops) -> np.ndarray:
    xs = np.linspace(0, 1, 256)
    return np.stack([np.interp(xs, [s for s, _ in stops], [c[i] for _, c in stops]) for i in range(3)], 1).astype(np.float32)


GOLD = _lut([(0, (0, 0, 0)), (0.16, (120, 36, 0)), (0.4, (238, 122, 14)), (0.62, (255, 180, 50)), (0.84, (255, 226, 140)), (1, (255, 250, 230))])
CYAN = _lut([(0, (0, 0, 0)), (0.25, (0, 70, 120)), (0.55, (24, 168, 236)), (0.82, (120, 226, 255)), (1, (236, 252, 255))])
GREY = _lut([(0, (0, 0, 0)), (0.3, (60, 66, 82)), (0.7, (150, 158, 180)), (1, (230, 234, 242))])


def _colour(lum: np.ndarray, lut: np.ndarray, size: int | None = None, opacity: float = 1.0) -> Image.Image:
    """Brightness (float, 0..1 and above) -> RGBA whose alpha follows the brightness, so it glows over anything dark."""
    if size and size != lum.shape[0]:
        lum = np.asarray(Image.fromarray(lum.astype(np.float32), "F").resize((size, size), Image.LANCZOS))
    lum = np.clip(lum, 0, 1)
    rgb = lut[(lum * 255).astype(np.uint8)]
    alpha = np.clip(lum * 1.2, 0, 1) ** 0.85 * opacity
    return Image.fromarray(np.dstack([rgb, alpha * 255]).round().astype(np.uint8), "RGBA")


def _bloom(img: Image.Image, *blurs: tuple[float, float]) -> np.ndarray:
    lum = np.asarray(img, np.float32) / 255
    out = lum.copy()
    for radius, weight in blurs:
        out += weight * np.asarray(img.filter(ImageFilter.GaussianBlur(radius)), np.float32) / 255
    return out


def _turn(ax: float, ay: float, az: float) -> np.ndarray:
    cx, sx, cy, sy, cz, sz = math.cos(ax), math.sin(ax), math.cos(ay), math.sin(ay), math.cos(az), math.sin(az)
    rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    return rz @ ry @ rx


class Sphere:
    """Draws data fragments on a see-through sphere, seen from the front."""

    def __init__(self, draw: ImageDraw.ImageDraw, rng: np.random.Generator, centre: float, radius: float, tilt: np.ndarray):
        self.d, self.rng, self.c, self.r, self.tilt = draw, rng, centre, radius, tilt

    def _points(self, n: int):
        p = self.rng.normal(size=(n, 3))
        p /= np.linalg.norm(p, axis=1, keepdims=True)
        east = np.cross([0.0, 1.0, 0.0], p)
        east /= np.linalg.norm(east, axis=1, keepdims=True) + 1e-9
        return p, east, np.cross(p, east)

    def _xy(self, v) -> tuple[float, float]:
        return self.c + self.r * v[0], self.c - self.r * v[1]

    def _depth(self, p) -> np.ndarray:
        return 0.28 + 0.72 * ((p @ self.tilt.T)[:, 2] + 1) / 2   # the far side is dimmer

    def chips(self, n: int, bright: float, widths=(2, 3, 4, 6), along: float = 0.6, length=0.035) -> None:
        rng = self.rng
        p, east, north = self._points(n)
        d = np.where((rng.random(n) < along)[:, None], east, north)
        ln = np.clip(rng.lognormal(math.log(length), 0.55, n), 0.008, 0.11)
        a, b = (p - d * ln[:, None] / 2) @ self.tilt.T, (p + d * ln[:, None] / 2) @ self.tilt.T
        level = np.where(rng.random(n) < 0.05, 1.0, 0.18 + 0.82 * rng.beta(2.0, 2.4, n)) * self._depth(p) * bright
        width = rng.choice(widths, n, p=[0.42, 0.32, 0.18, 0.08][:len(widths)] / np.sum([0.42, 0.32, 0.18, 0.08][:len(widths)]))
        for i in np.argsort(level):
            self.d.line([self._xy(a[i]), self._xy(b[i])], fill=int(min(level[i], 1) * 255), width=int(width[i]))

    def bands(self, heights, per_band: int, bright: float) -> None:
        """Rings of fragments along a few latitudes, like the frame of a gyroscope."""
        rng = self.rng
        for h in heights:
            ring = math.sqrt(1 - h * h)
            for t in rng.uniform(0, TAU, per_band):
                span = rng.uniform(0.02, 0.09)
                pts = np.array([[ring * math.cos(t + s), h + rng.normal(0, 0.004), ring * math.sin(t + s)] for s in np.linspace(0, span, 6)])
                z = (pts @ self.tilt.T)[:, 2].mean()
                level = (0.3 + 0.7 * (z + 1) / 2) * bright * rng.uniform(0.5, 1)
                self.d.line([self._xy(v @ self.tilt.T) for v in pts], fill=int(min(level, 1) * 255), width=int(rng.choice([2, 3, 4])))

    def panels(self, n: int, bright: float, size=(0.012, 0.045), screens: bool = False) -> None:
        rng = self.rng
        p, east, north = self._points(n)
        sa = rng.uniform(*size, n)[:, None]
        sb = sa * rng.uniform(0.35, 1.0, n)[:, None]
        corners = [(p - east * sa - north * sb) @ self.tilt.T, (p + east * sa - north * sb) @ self.tilt.T,
                   (p + east * sa + north * sb) @ self.tilt.T, (p - east * sa + north * sb) @ self.tilt.T]
        level = (0.25 + 0.75 * rng.beta(2, 2, n)) * self._depth(p) * bright
        filled = rng.random(n) < (0.2 if screens else 0.5)
        for i in np.argsort(level):
            poly = [self._xy(c[i]) for c in corners]
            v = int(min(level[i], 1) * 255)
            if filled[i]:
                self.d.polygon(poly, fill=int(v * 0.5), outline=v)
            else:
                self.d.polygon(poly, outline=v, width=2)
            if screens:   # lines of "text" on a little screen
                c0, c1, c2, c3 = (np.array(xy) for xy in poly)
                lines = int(rng.integers(3, 7))
                for k in range(lines):
                    t = (k + 1) / (lines + 1)
                    left, right = c0 + (c3 - c0) * t, c1 + (c2 - c1) * t
                    right = left + (right - left) * rng.uniform(0.3, 0.95)
                    self.d.line([tuple(left + (right - left) * 0.08), tuple(right)], fill=int(v * 0.65), width=2)

    def circles(self, count: int, bright: float) -> None:
        """Dashed great circles at random angles."""
        rng = self.rng
        t = np.linspace(0, TAU, 1441)
        for _ in range(count):
            turn = _turn(*rng.uniform(0, TAU, 3))
            pts = np.stack([np.cos(t), np.sin(t), np.zeros_like(t)], 1) * rng.uniform(0.8, 1.0) @ turn.T
            i, on = 0, bool(rng.random() < 0.5)
            while i < len(t) - 1:
                j = min(i + int(rng.uniform(10, 140) if on else rng.uniform(4, 45)), len(t) - 1)
                if on:
                    seg = pts[i:j + 1]
                    level = (0.22 + 0.78 * (seg[:, 2].mean() + 1) / 2) * bright * rng.uniform(0.6, 1)
                    self.d.line([self._xy(v) for v in seg], fill=int(min(level, 1) * 255), width=int(rng.choice([2, 3, 4])))
                    if rng.random() < 0.25:   # a bead on the line
                        x, y = self._xy(seg[-1])
                        self.d.rectangle([x - 4, y - 4, x + 4, y + 4], fill=int(min(level * 1.2, 1) * 255))
                on, i = not on, j


def _rim(draw, rng, c: float, r: float, spikes: int, debris: int, arcs: int, scale: float = 1.0) -> None:
    """Streaks, specks and broken arcs around the edge: data flying off the sphere."""
    for _ in range(spikes):
        th = rng.uniform(0, TAU)
        r0 = r * rng.uniform(0.93, 1.03)
        ln = r * float(np.clip(rng.lognormal(math.log(0.06), 0.6), 0.015, 0.24))
        level = rng.uniform(0.35, 1.0)
        draw.line([(c + r0 * math.cos(th), c + r0 * math.sin(th)), (c + (r0 + ln) * math.cos(th), c + (r0 + ln) * math.sin(th))],
                  fill=int(level * 255), width=int(rng.choice([2, 3, 4]) * scale))
    for _ in range(debris):
        th = rng.uniform(0, TAU)
        out = min(rng.exponential(0.09), 0.38)
        rr = r * (1.0 + out)
        level = rng.uniform(0.25, 0.95) * max(0.0, 1 - out / 0.4)
        x, y, s = c + rr * math.cos(th), c + rr * math.sin(th), rng.uniform(1.5, 5) * scale
        draw.rectangle([x - s, y - s * rng.uniform(0.4, 1), x + s, y + s * rng.uniform(0.4, 1)], fill=int(level * 255))
    for _ in range(arcs):
        rr = r * rng.uniform(1.0, 1.1)
        start = rng.uniform(0, 360)
        draw.arc([c - rr, c - rr, c + rr, c + rr], start, start + rng.uniform(4, 38), fill=int(rng.uniform(0.4, 1) * 255),
                 width=int(rng.choice([3, 4, 6]) * scale))


def _swirl(draw, c: float, r: float, scale: float = 1.0) -> None:
    """The bright spiral and the small ring at the heart of the orb."""
    cx, cy = c - 0.03 * r, c + 0.02 * r
    start, span, steps = math.radians(205), math.radians(275), 320
    for k in range(steps):
        t0, t1 = k / steps, (k + 1) / steps
        pts = []
        for t in (t0, t1):
            a, rr = start + span * t, r * (0.47 - 0.07 * t)
            pts.append((cx + rr * math.cos(a), cy + rr * 0.92 * math.sin(a)))
        draw.line(pts, fill=int((0.52 - 0.26 * t0 ** 2) * 255), width=max(2, int((4 + 18 * (1 - t0) ** 1.3) * scale)))
    rr = 0.31 * r
    draw.arc([c - rr, c - rr * 0.95, c + rr, c + rr * 0.95], 15, 150, fill=120, width=int(5 * scale))
    for rr, w, v in ((0.088, 8, 190), (0.052, 3, 150)):
        draw.ellipse([c - rr * r, c - rr * r, c + rr * r, c + rr * r], outline=v, width=int(w * scale))
    rr = 0.018 * r
    draw.ellipse([c - rr, c - rr, c + rr, c + rr], fill=255)


def _soft(size: int, radius: float, power: float, peak: float) -> np.ndarray:
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    d = np.hypot(x - (size - 1) / 2, y - (size - 1) / 2) / (size / 2)
    return peak * np.exp(-((d / radius) ** power))


def orb_layers(seed: int = 11, size: int = 1536, out: int = 640) -> dict[str, Image.Image]:
    rng = np.random.default_rng(seed)
    c, r = size / 2, size * 0.33
    layers = {}

    shell = Image.new("L", (size, size))
    s = Sphere(ImageDraw.Draw(shell), rng, c, r, _turn(0.42, 0.3, 0.12))
    s.chips(3600, 1.0)
    s.panels(380, 0.95)
    s.bands((-0.55, -0.18, 0.28, 0.62), 70, 0.9)
    _rim(ImageDraw.Draw(shell), rng, c, r, spikes=190, debris=360, arcs=46)
    layers["shell"] = _colour(_bloom(shell, (5, 0.55), (22, 0.45)), GOLD, out)

    inner = Image.new("L", (size, size))
    s = Sphere(ImageDraw.Draw(inner), rng, c, r * 0.64, _turn(-0.3, 0.8, -0.2))
    s.chips(1500, 0.62, length=0.03)
    s.panels(34, 0.75, size=(0.05, 0.11), screens=True)
    s.panels(140, 0.55)
    layers["inner"] = _colour(_bloom(inner, (5, 0.5), (24, 0.4)), GOLD, out)

    arcs = Image.new("L", (size, size))
    Sphere(ImageDraw.Draw(arcs), rng, c, r * 0.97, np.eye(3)).circles(7, 0.85)
    layers["arcs"] = _colour(_bloom(arcs, (4, 0.5), (18, 0.4)), GOLD, out)

    swirl = Image.new("L", (size, size))
    _swirl(ImageDraw.Draw(swirl), c, r)
    layers["swirl"] = _colour(_bloom(swirl, (6, 0.7), (26, 0.5), (70, 0.25)), GOLD, out)

    layers["glow"] = _colour(_soft(256, 0.62, 2.0, 0.42), GOLD)
    layers["core"] = _colour(_soft(256, 0.2, 2.0, 1.0) + _soft(256, 0.42, 1.6, 0.3), GOLD)
    return layers


# --- the cyan rings around the orb ---------------------------------------------------------------------

def pet_body(size: int = 512) -> Image.Image:
    """What the desktop pet has behind the orb's lines: dark glass with an amber heart, and a glow that has faded out before the picture ends."""
    y, x = np.mgrid[0:size, 0:size]
    r = np.hypot(x - (size - 1) / 2, y - (size - 1) / 2) / (size / 2)
    edge = 0.66   # the orb ends here
    body = np.clip((edge - r) / 0.05, 0, 1) * (0.60 + 0.22 * np.clip(r / edge, 0, 1) ** 2)
    glow = np.where(r > edge - 0.05, 0.55 * np.clip(1 - (r - edge + 0.05) / (1.02 - edge), 0, 1) ** 2.4, 0) * (1 - body)
    alpha = np.clip(body + glow, 0, 1)
    share = (glow / np.maximum(alpha, 1e-6))[..., None]
    glass = np.array([24, 12, 4]) + np.array([185, 100, 26]) * np.clip(1 - r / (edge * 1.02), 0, 1)[..., None] ** 1.1
    colour = glass * (1 - share) + np.array([255, 150, 40]) * share
    return Image.fromarray(np.dstack([np.clip(colour, 0, 255), alpha * 255]).round().astype("uint8"), "RGBA")


def _font(size: int):
    try:
        return ImageFont.truetype("C:/Windows/Fonts/bahnschrift.ttf", size)
    except OSError:
        return ImageFont.load_default()


def rings(size: int = 1024) -> dict[str, Image.Image]:
    c = h = size / 2
    out = {}

    def ring(img, rr, width, value, start=0, end=360):
        ImageDraw.Draw(img).arc([c - rr, c - rr, c + rr, c + rr], start, end, fill=value, width=width)

    def tick(draw, angle, r0, r1, width, value):
        a = math.radians(angle)
        draw.line([(c + r0 * math.cos(a), c + r0 * math.sin(a)), (c + r1 * math.cos(a), c + r1 * math.sin(a))], fill=value, width=width)

    ticks = Image.new("L", (size, size))
    d = ImageDraw.Draw(ticks)
    ring(ticks, 0.965 * h, 2, 120)
    for deg in range(0, 360, 2):
        big = deg % 10 == 0
        tick(d, deg, (0.885 if big else 0.905) * h, 0.94 * h, 3 if big else 2, 175 if big else 100)
    font = _font(int(size * 0.02))
    for deg in range(0, 360, 30):
        a = math.radians(deg - 90)
        d.text((c + 0.85 * h * math.cos(a), c + 0.85 * h * math.sin(a)), f"{deg:03d}", font=font, fill=150, anchor="mm")
    out["ticks"] = _colour(_bloom(ticks, (3, 0.3), (12, 0.25)), CYAN)

    segments = Image.new("L", (size, size))
    d = ImageDraw.Draw(segments)
    for start, end in ((-8, 62), (96, 121), (148, 226), (258, 271), (300, 338)):
        ring(segments, 0.79 * h, 7, 165, start, end)
    for start, end in ((20, 50), (160, 200), (305, 320)):
        ring(segments, 0.765 * h, 2, 125, start, end)
    for deg in (62, 96, 226, 258):
        a = math.radians(deg)
        x, y = c + 0.79 * h * math.cos(a), c + 0.79 * h * math.sin(a)
        d.rectangle([x - 5, y - 5, x + 5, y + 5], fill=200)
    out["segments"] = _colour(_bloom(segments, (3, 0.4), (14, 0.3)), CYAN)

    inner = Image.new("L", (size, size))
    d = ImageDraw.Draw(inner)
    for deg in range(0, 360, 6):
        ring(inner, 0.70 * h, 2, 100, deg, deg + 3)
    for deg in (0, 90, 180, 270):
        a = math.radians(deg)
        tip, base, half = 0.715 * h, 0.75 * h, math.radians(2.2)
        d.polygon([(c + tip * math.cos(a), c + tip * math.sin(a)), (c + base * math.cos(a - half), c + base * math.sin(a - half)),
                   (c + base * math.cos(a + half), c + base * math.sin(a + half))], fill=180)
        tick(d, deg, 0.975 * h, 0.998 * h, 4, 190)
    out["inner"] = _colour(_bloom(inner, (3, 0.3), (12, 0.25)), CYAN)
    return out


# --- the window's backdrop ---------------------------------------------------------------------------------

def backdrop(w: int = 960, h: int = 540) -> Image.Image:
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    u, v = x / w, y / h
    rgb = np.zeros((h, w, 3), np.float32)
    rgb += np.array([5, 11, 24]) * (1 - v[..., None]) + np.array([3, 7, 16]) * v[..., None]
    centre = np.exp(-(((u - 0.5) / 0.32) ** 2 + ((v - 0.44) / 0.42) ** 2))[..., None]
    rgb += np.array([10, 34, 62]) * centre
    rgb += np.array([18, 10, 44]) * np.exp(-(((u - 0.06) / 0.35) ** 2 + ((v - 0.95) / 0.4) ** 2))[..., None]   # a hint of violet
    rgb += np.array([28, 16, 4]) * np.exp(-(((u - 0.5) / 0.12) ** 2 + ((v - 0.42) / 0.2) ** 2))[..., None]     # warmth behind the orb
    edge = np.clip(np.hypot((u - 0.5) / 0.62, (v - 0.5) / 0.62), 0, 1) ** 2.2
    rgb *= (1 - 0.55 * edge)[..., None]
    alpha = 0.86 + 0.1 * edge
    rgb += np.random.default_rng(3).normal(0, 0.6, rgb.shape)   # a little grain, so the gradient doesn't band
    return Image.fromarray(np.dstack([np.clip(rgb, 0, 255), alpha * 255]).round().astype(np.uint8), "RGBA")


def grid_tile(size: int = 48) -> Image.Image:
    tile = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(tile)
    d.line([(0, 0), (size - 1, 0)], fill=(60, 160, 220, 12))
    d.line([(0, 0), (0, size - 1)], fill=(60, 160, 220, 12))
    d.rectangle([0, 0, 1, 1], fill=(90, 200, 255, 38))
    return tile


# --- icons ---------------------------------------------------------------------------------------------------

_LOGO = {"ready": ((104, 58, 255), (208, 88, 255)), "busy": ((104, 58, 255), (208, 88, 255)), "paused": ((112, 108, 134), (168, 164, 190))}


def icon(state: str, size: int = 1024) -> Image.Image:
    """The logo: Jarvis's orb as purple rings of light around a bright core, on nothing at all.

    The purple is strong enough for light and dark taskbars, and the shapes are bold enough for 16 pixels.
    """
    n, c = size * 2, size   # drawn at twice the size, so the edges come out smooth
    glass, rings, core = (Image.new("L", (n, n)) for _ in range(3))
    g, d, k = ImageDraw.Draw(glass), ImageDraw.Draw(rings), ImageDraw.Draw(core)

    def ring(r: float, width: float, parts: list[tuple[float, float]], bright: int = 255) -> None:
        box = [c - r * n, c - r * n, c + r * n, c + r * n]
        for start, end in parts:
            d.arc(box, start, end, fill=bright, width=round(width * n))

    g.ellipse([c - 0.4 * n, c - 0.4 * n, c + 0.4 * n, c + 0.4 * n], fill=64)   # a breath of purple glass inside
    # three long arcs; while Jarvis isn't listening, one of them is missing
    ring(0.455, 0.072, [(s, s + 98) for s in ((-80, 160) if state == "paused" else (-80, 40, 160))])
    ring(0.345, 0.022, [(s, s + 9) for s in range(0, 360, 15)], 200)
    ring(0.285, 0.05, [(0, 360)] if state == "busy" else [(-35, 125), (145, 305)])
    k.ellipse([c - 0.135 * n, c - 0.135 * n, c + 0.135 * n, c + 0.135 * n], fill=255)

    def small(image: Image.Image) -> np.ndarray:
        return np.asarray(image.resize((size, size), Image.LANCZOS), np.float32) / 255
    glass, rings, core = small(glass), small(rings), small(core)
    shape = np.maximum(rings, core)
    glow = np.asarray(Image.fromarray((np.clip(shape, 0, 1) * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(size * 0.022)), np.float32) / 255
    alpha = np.clip(np.maximum.reduce([shape, glass, glow * 0.55]), 0, 1)
    v, u = np.mgrid[0:size, 0:size].astype(np.float32) / size
    way = np.clip((u + v) / 2, 0, 1)[..., None]   # from blue-violet at the top left to pink-violet at the bottom right
    first, last = (np.array(colour, np.float32) for colour in _LOGO[state])
    rgb = first * (1 - way) + last * way
    heart = np.clip(1 - np.hypot(u - 0.5, v - 0.5) / 0.135, 0, 1)[..., None] ** 0.8
    rgb = rgb + (255 - rgb) * heart * 0.85 * core[..., None]
    if state == "busy":   # thinking: the inner ring lights up
        inner = (np.abs(np.hypot(u - 0.5, v - 0.5) - 0.26) < 0.04)[..., None] * rings[..., None]
        rgb = rgb + (np.array((120, 232, 255), np.float32) - rgb) * inner * 0.9
    return Image.fromarray(np.dstack([np.clip(rgb, 0, 255), alpha * 255]).round().astype(np.uint8), "RGBA")


def save_icon(image: Image.Image, path: Path, sizes: list[int]) -> None:
    frames = [image.resize((s, s), Image.LANCZOS) for s in sizes]
    frames[-1].save(path, format="ICO", sizes=[(s, s) for s in sizes], append_images=frames[:-1])


def main() -> int:
    if "--logo" not in sys.argv[1:]:
        for folder in (ASSETS / "orb", ASSETS / "hud"):
            folder.mkdir(parents=True, exist_ok=True)
        for name, image in orb_layers().items():
            image.save(ASSETS / "orb" / f"{name}.png", optimize=True)
        pet_body().save(ASSETS / "orb" / "body.png", optimize=True)
        for name, image in rings().items():
            image.save(ASSETS / "hud" / f"ring-{name}.png", optimize=True)
        backdrop().save(ASSETS / "hud" / "backdrop.png", optimize=True)
        grid_tile().save(ASSETS / "hud" / "grid.png")
    big = icon("ready")
    save_icon(big, ASSETS / "jarvis.ico", [16, 20, 24, 32, 40, 48, 64, 96, 128, 256])
    big.resize((256, 256), Image.LANCZOS).save(ASSETS / "jarvis.png")
    for state in ("ready", "busy", "paused"):
        save_icon(icon(state), ASSETS / f"tray-{state}.ico", [16, 20, 24, 32, 40, 48, 64])
    print("pictures saved in", ASSETS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
