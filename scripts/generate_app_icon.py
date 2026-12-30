"""Generate the CHRONOS app icon (PNG + multi-size Windows ICO) with Pillow."""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
ICONS = ROOT / "assets" / "icons"
SIZE = 1024


def lerp(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def gradient(size: int, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGB", (1, size))
    for y in range(size):
        img.putpixel((0, y), lerp(top, bottom, y / max(1, size - 1)))
    return img.resize((size, size))


def main() -> None:
    icons_dir = ICONS
    icons_dir.mkdir(parents=True, exist_ok=True)
    mask = Image.new("L", (4 * SIZE, 4 * SIZE), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 4 * SIZE - 1, 4 * SIZE - 1), radius=920, fill=255)
    mask = mask.resize((SIZE, SIZE), Image.Resampling.LANCZOS)

    # Deep-space rounded tile with a subtle aurora wash.
    tile = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    base = gradient(SIZE, (9, 21, 46), (4, 7, 20)).convert("RGBA")
    tile.paste(base, (0, 0), mask)

    glow = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(glow)
    d.ellipse((120, 110, 900, 890), fill=(57, 150, 255, 130))
    d.ellipse((290, 250, 780, 760), fill=(139, 124, 255, 150))
    d.ellipse((400, 420, 640, 690), fill=(57, 232, 255, 180))
    glow = glow.filter(ImageFilter.GaussianBlur(100))
    tile = Image.alpha_composite(tile, Image.composite(glow, Image.new("RGBA", tile.size), mask))

    layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    cx = cy = SIZE // 2
    # Outer rings (holographic gyroscope)
    d.ellipse((cx - 190, cy - 190, cx + 190, cy + 190), fill=(30, 86, 160, 150), outline=(123, 240, 255, 255), width=10)
    inner = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    di = ImageDraw.Draw(inner)
    di.ellipse((cx - 118, cy - 132, cx + 118, cy + 132), fill=(76, 240, 255, 180))
    di.ellipse((cx - 70, cy - 95, cx + 130, cy + 90), fill=(25, 55, 178, 220))
    inner = inner.filter(ImageFilter.GaussianBlur(14))
    layer = Image.alpha_composite(layer, inner)
    d = ImageDraw.Draw(layer)
    # Orbital ellipses
    for angle, col, width in ((28, (57, 232, 255, 240), 15), (-42, (139, 140, 255, 235), 12), (78, (255, 122, 217, 200), 7)):
        ring = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        dr = ImageDraw.Draw(ring)
        dr.ellipse((cx - 400, cy - 142, cx + 400, cy + 142), outline=col, width=width)
        ring = ring.rotate(angle, resample=Image.Resampling.BICUBIC, center=(cx, cy))
        layer = Image.alpha_composite(layer, ring)
    d = ImageDraw.Draw(layer)
    # Orbit markers
    for ang, rad, col, r in ((28, 366, (255, 255, 255, 255), 20), (-118, 352, (57, 232, 255, 255), 15), (155, 310, (255, 122, 217, 245), 13)):
        x = cx + math.cos(math.radians(ang)) * rad
        y = cy + math.sin(math.radians(ang)) * rad
        d.ellipse((x - r, y - r, x + r, y + r), fill=col)
    d.ellipse((cx - 64, cy - 64, cx + 64, cy + 64), fill=(245, 252, 255, 255))
    halo = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    ImageDraw.Draw(halo).ellipse((cx - 110, cy - 110, cx + 110, cy + 110), fill=(57, 232, 255, 110))
    halo = halo.filter(ImageFilter.GaussianBlur(34))
    layer = Image.alpha_composite(layer, halo)
    d = ImageDraw.Draw(layer)
    d.ellipse((cx - 48, cy - 48, cx + 48, cy + 48), fill=(240, 253, 255, 255))
    tile = Image.alpha_composite(tile, Image.composite(layer, Image.new("RGBA", tile.size), mask))

    small = tile.resize((256, 256), Image.Resampling.LANCZOS)
    small.save(icons_dir / "app_chronos.png")
    tile.resize((512, 512), Image.Resampling.LANCZOS).save(icons_dir / "chronos_logo.png")
    tile.save(icons_dir / "chronos.ico", format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)])
    print("Icon written:", icons_dir / "chronos.ico")


if __name__ == "__main__":
    main()
