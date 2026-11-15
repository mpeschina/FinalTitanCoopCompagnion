"""Builds the die face images served under /app/static/dice from the Achilles card.

The four colored faces are the Attack Chart icons, cut out of the full-size card scan so the die looks exactly like
the cards. The Charge face is drawn: a white comet on an orange disc, like the Charge token. (The round icon in the
card's Ultimate box is the Ultimate Form icon, not Charge.) The Miss face is plain black.

Run once when the card art changes:  python -m presentation.build_dice
"""
from __future__ import annotations

import math

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from finaltitan.catalog import ASSETS
from presentation.render import STATIC

SOURCE = ASSETS / "titans" / "achilles.jpg"
OUT = STATIC / "dice"
SIZE = 192
# Centers and outer radii in pixels of the 1287 px wide card scan.
CHART = {"blue": (795, 899), "green": (926, 899), "yellow": (1059, 899), "red": (1192, 899)}
CHART_RADIUS = 54
CHARGE_ORANGE = (240, 110, 30, 255)


def _disc(im: Image.Image, center: tuple[int, int], radius: int) -> Image.Image:
    cx, cy = center
    pad = radius + 2
    crop = im.crop((cx - pad, cy - pad, cx + pad, cy + pad)).resize((SIZE, SIZE), Image.LANCZOS).convert("RGBA")
    mask = Image.new("L", (SIZE * 4, SIZE * 4), 0)
    r = SIZE * 4 * radius / (2 * pad)
    ImageDraw.Draw(mask).ellipse((SIZE * 2 - r, SIZE * 2 - r, SIZE * 2 + r, SIZE * 2 + r), fill=255)
    mask = mask.resize((SIZE, SIZE), Image.LANCZOS)
    crop.putalpha(ImageChops.multiply(crop.getchannel("A"), mask))
    return crop


def _teardrop(draw: ImageDraw.ImageDraw, head: tuple[float, float], r: float, tip: tuple[float, float], fill) -> None:
    """A circle of radius r at head, drawn out to a point at tip (the comet's body or one of its flames)."""
    hx, hy = head
    dx, dy = tip[0] - hx, tip[1] - hy
    d = math.hypot(dx, dy)
    base, spread = math.atan2(dy, dx), math.acos(r / d)
    pts = [(hx + r * math.cos(a), hy + r * math.sin(a))
           for a in (base + spread + (2 * math.pi - 2 * spread) * i / 64 for i in range(65))]
    draw.polygon([tip, *pts], fill=fill)


def _charge() -> Image.Image:
    """The Charge symbol: a white comet flying to the upper right, with a swirl in its head, on an orange disc."""
    n = SIZE * 4
    im = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((8, 8, n - 8, n - 8), fill=CHARGE_ORANGE, outline=(0, 0, 0, 255), width=30)
    head, r = (n * 0.43, n * 0.57), n * 0.2
    flames = [(head, r, (n * 0.8, n * 0.2)),                                         # body
              ((n * 0.37, n * 0.46), r * 0.62, (n * 0.6, n * 0.17)),                 # upper flame
              ((n * 0.55, n * 0.62), r * 0.62, (n * 0.85, n * 0.4))]                 # lower flame
    shape = Image.new("L", (n, n), 0)
    sd = ImageDraw.Draw(shape)
    for h, hr, tip in flames:
        _teardrop(sd, h, hr, tip, 255)
    outline = shape.filter(ImageFilter.MaxFilter(25))
    im.paste((0, 0, 0, 255), (0, 0), outline)
    im.paste((255, 250, 240, 255), (0, 0), shape)
    # The swirl: an Archimedean spiral in the comet's head.
    cx, cy = head[0] - r * 0.08, head[1] + r * 0.08
    pts = [(cx + (r * 0.78 * t / 18) * math.cos(t), cy + (r * 0.78 * t / 18) * math.sin(t))
           for t in (i * 0.05 for i in range(1, 361))]
    d.line(pts, fill=(0, 0, 0, 255), width=20, joint="curve")
    return im.resize((SIZE, SIZE), Image.LANCZOS)


def _miss() -> Image.Image:
    im = Image.new("RGBA", (SIZE * 4, SIZE * 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((8, 8, SIZE * 4 - 8, SIZE * 4 - 8), fill=(10, 10, 14, 255), outline=(70, 70, 82, 255), width=28)
    return im.resize((SIZE, SIZE), Image.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with Image.open(SOURCE) as src:
        card = src.convert("RGB")
        faces = {name: _disc(card, c, CHART_RADIUS) for name, c in CHART.items()}
    faces["charge"] = _charge()
    faces["miss"] = _miss()
    for name, im in faces.items():
        im.save(OUT / f"{name}.webp", "WEBP", quality=92, method=6)
    print(f"{len(faces)} die faces in {OUT}")


if __name__ == "__main__":
    main()
