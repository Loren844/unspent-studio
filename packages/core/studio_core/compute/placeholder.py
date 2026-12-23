"""Placeholder pictures for simulated renders: layered hills at a time of day picked by the seed."""

import math
import random
import textwrap

from PIL import Image, ImageDraw, ImageFilter, ImageFont

type Rgb = tuple[int, int, int]

_PALETTES: tuple[tuple[Rgb, Rgb, Rgb], ...] = (
    ((22, 26, 58), (236, 112, 99), (255, 214, 140)),
    ((8, 20, 34), (28, 92, 110), (190, 232, 214)),
    ((44, 18, 60), (176, 66, 126), (255, 186, 160)),
    ((16, 32, 28), (74, 124, 89), (240, 226, 160)),
    ((18, 24, 48), (72, 98, 168), (222, 232, 250)),
)
_RIDGES = 6


def draw_placeholder(width: int, height: int, seed: int, prompt: str) -> Image.Image:
    # Draws the picture only; nothing here needs to be unpredictable.
    rng = random.Random(seed)  # noqa: S311
    dark, middle, light = rng.choice(_PALETTES)
    image = _sky(width, height, middle, light)
    draw = ImageDraw.Draw(image)

    radius = width * rng.uniform(0.09, 0.16)
    center = (width * rng.uniform(0.25, 0.75), height * rng.uniform(0.22, 0.4))
    _add_glow(image, center, radius, light)
    draw.circle(center, radius, fill=_mix(light, (255, 255, 255), 0.5))

    for ridge in range(_RIDGES):
        depth = (ridge + 1) / _RIDGES
        base = height * (0.42 + 0.48 * depth)
        waves = [
            (rng.uniform(0.6, 2.4) * (2 + ridge), rng.uniform(0, math.tau), rng.uniform(0.3, 1))
            for _ in range(3)
        ]
        swing = height * 0.035 * (1.4 - depth * 0.5)
        points = [
            (x, base - swing * sum(a * math.sin(x / width * f + p) for f, p, a in waves))
            for x in range(0, width + 8, 8)
        ]
        color = _mix(middle, dark, depth)
        draw.polygon([(0, height), *points, (width, height)], fill=color)

    _label(draw, width, height, prompt)
    return image


def _sky(width: int, height: int, top: Rgb, bottom: Rgb) -> Image.Image:
    column = Image.new("RGB", (1, height))
    for y in range(height):
        column.putpixel((0, y), _mix(top, bottom, min(1.0, y / (height * 0.6))))
    return column.resize((width, height))


def _label(draw: ImageDraw.ImageDraw, width: int, height: int, prompt: str) -> None:
    title = ImageFont.load_default(width / 34)
    body = ImageFont.load_default(width / 28)
    left, top = width * 0.07, height * 0.06
    draw.text((left, top), "SIMULATED RENDER", font=title, fill=(255, 255, 255))
    text = "\n".join(textwrap.wrap(prompt, 44, max_lines=3, placeholder="..."))
    draw.multiline_text(
        (left, top + width / 20), text, font=body, fill=(255, 255, 255), spacing=width / 90
    )


def _mix(first: Rgb, second: Rgb, amount: float) -> Rgb:
    red, green, blue = (round(a + (b - a) * amount) for a, b in zip(first, second, strict=True))
    return red, green, blue


def _add_glow(image: Image.Image, center: tuple[float, float], radius: float, color: Rgb) -> None:
    # A blur has no fine detail, so it is computed on a small mask.
    scale = 8
    mask = Image.new("L", (image.width // scale, image.height // scale))
    small_center = (center[0] / scale, center[1] / scale)
    ImageDraw.Draw(mask).circle(small_center, radius * 2 / scale, fill=130)
    mask = mask.filter(ImageFilter.GaussianBlur(radius / scale)).resize(image.size)
    image.paste(color, mask=mask)
