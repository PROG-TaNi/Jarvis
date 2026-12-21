"""Draws Jarvis's pictures into ui/assets, from numbers only (no outside pictures):

  hud/   the cyan rings around Jarvis, and the window's backdrop
  jarvis.ico / jarvis.png and tray-*.ico   the purple logo on a transparent background: the app icon and the icons by the clock
  phone/web/*.png, phone/android/res/      the same logo for the phone apps (Home Screen, app icon, notifications)

Jarvis itself, the sphere, isn't a picture: ui/app/holo.py draws it live.

    .venv\\Scripts\\python scripts\\make_art.py           # everything
    .venv\\Scripts\\python scripts\\make_art.py --logo    # only the logo
    .venv\\Scripts\\python scripts\\make_art.py --phone   # only the phone icons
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


PHONE_BACK = (3, 11, 23)   # the phone app's dark blue


def _on_dark(logo: Image.Image, size: int, fill: float) -> Image.Image:
    """The logo in the middle of a dark square: phones fill see-through corners with black anyway."""
    back = Image.new("RGBA", (size, size), PHONE_BACK + (255,))
    s = round(size * fill)
    back.alpha_composite(logo.resize((s, s), Image.LANCZOS), ((size - s) // 2, (size - s) // 2))
    return back.convert("RGB")


def phone_icons() -> None:
    """The laptop's logo for the phones: the web app (iPhone Home Screen, Chrome) and the Android app."""
    web, res = ROOT / "phone" / "web", ROOT / "phone" / "android" / "res"
    logo = icon("ready", 1024)
    logo.resize((256, 256), Image.LANCZOS).save(web / "logo.png", optimize=True)            # inside the app
    for size in (192, 512):
        _on_dark(logo, size, 0.86).save(web / f"icon-{size}.png", optimize=True)            # "any": the logo large
    _on_dark(logo, 512, 0.72).save(web / "icon-maskable-512.png", optimize=True)            # "maskable": inside the safe circle
    _on_dark(logo, 180, 0.84).save(web / "apple-touch-icon.png", optimize=True)              # the iPhone Home Screen
    (res / "drawable-nodpi").mkdir(parents=True, exist_ok=True)
    front = Image.new("RGBA", (432, 432), (0, 0, 0, 0))                                      # Android's adaptive icon: 108 dp,
    front.alpha_composite(logo.resize((280, 280), Image.LANCZOS), (76, 76))                  # the logo within the 66 dp that always shows
    front.save(res / "drawable-nodpi" / "icon_front.png", optimize=True)
    alpha = logo.resize((96, 96), Image.LANCZOS).getchannel("A").point(lambda a: 255 if a > 140 else 0)
    Image.merge("RGBA", (Image.new("L", (96, 96), 255),) * 3 + (alpha,)).save(res / "drawable-nodpi" / "dot.png", optimize=True)   # notifications: white only
    (web / "hud").mkdir(exist_ok=True)
    for name, image in rings().items():                                                    # the same rings around the sphere as on the laptop
        image.resize((640, 640), Image.LANCZOS).save(web / "hud" / f"ring-{name}.png", optimize=True)


def main() -> int:
    if "--phone" in sys.argv[1:]:
        phone_icons()
        print("phone icons saved")
        return 0
    if "--logo" not in sys.argv[1:]:
        (ASSETS / "hud").mkdir(parents=True, exist_ok=True)
        for name, image in rings().items():
            image.save(ASSETS / "hud" / f"ring-{name}.png", optimize=True)
        backdrop().save(ASSETS / "hud" / "backdrop.png", optimize=True)
        grid_tile().save(ASSETS / "hud" / "grid.png")
    big = icon("ready")
    save_icon(big, ASSETS / "jarvis.ico", [16, 20, 24, 32, 40, 48, 64, 96, 128, 256])
    big.resize((256, 256), Image.LANCZOS).save(ASSETS / "jarvis.png")
    for state in ("ready", "busy", "paused"):
        save_icon(icon(state), ASSETS / f"tray-{state}.ico", [16, 20, 24, 32, 40, 48, 64])
    phone_icons()
    print("pictures saved in", ASSETS, "and phone/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
