"""Make the Reel cover: the hook photo of the car with its name and the hook title.

Instagram shows covers in the profile grid cropped to 3:4 (the middle 1080x1440 of
the 1080x1920 image), so everything important stays between y=240 and y=1680.
"""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .media import Clip
from .render import FONT_BLACK, FONT_BOLD, H, W, WHITE, YELLOW, _background, _cover, _rounded_mask, _wrap

PHOTO_W, PHOTO_H = 1000, 750  # 4:3 window
PHOTO_Y = 300


def _frame_from_video(path: str) -> Image.Image:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "frame.jpg"
        for t in ("1.5", "0"):
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", t, "-i", path, "-frames:v", "1", str(out)],
                           check=False)
            if out.exists():
                return Image.open(out).convert("RGB")
    raise RuntimeError(f"Could not read a frame from {path}")


def _source_image(visuals: list[list[Clip]]) -> Image.Image:
    """First photo of the car, else a frame of the first car video, else anything."""
    clips = [c for clips in visuals for c in clips]
    for c in clips:
        if c.kind == "photo":
            return Image.open(c.path).convert("RGB")
    for c in clips:
        if c.kind == "video":
            return _frame_from_video(c.path)
    raise RuntimeError("No visuals for the cover")


def _fit_font(draw: ImageDraw.ImageDraw, text: str, path: str, start: int, max_w: int, max_lines: int,
              min_size: int = 40):
    size = start
    while size > min_size:
        font = ImageFont.truetype(path, size)
        lines = _wrap(draw, text, font, max_w)
        if len(lines) <= max_lines and all(draw.textlength(l, font=font) <= max_w for l in lines):
            return font, lines
        size -= 6
    font = ImageFont.truetype(path, size)
    return font, _wrap(draw, text, font, max_w)[:max_lines]


def make_cover(visuals: list[list[Clip]], car_name: str, title: str, out: str) -> str:
    src = _source_image(visuals)
    img = _background(src)
    photo = _cover(src, PHOTO_W, PHOTO_H)
    img.paste(photo, ((W - PHOTO_W) // 2, PHOTO_Y), _rounded_mask(PHOTO_W, PHOTO_H, 36))

    draw = ImageDraw.Draw(img)
    max_w = W - 120

    y = PHOTO_Y + PHOTO_H + 70

    # one line if it stays big enough, otherwise two
    name_font, name_lines = _fit_font(draw, car_name.upper(), FONT_BLACK, 120, max_w, 1, min_size=84)
    if " ".join(name_lines) != car_name.upper() or draw.textlength(name_lines[0], font=name_font) > max_w:
        name_font, name_lines = _fit_font(draw, car_name.upper(), FONT_BLACK, 120, max_w, 2)
    lh = name_font.size * 1.05
    for line in name_lines:
        y += lh / 2
        draw.text((W / 2, y), line, font=name_font, fill=WHITE, anchor="mm", stroke_width=4, stroke_fill=(0, 0, 0))
        y += lh / 2

    y += 24
    hook_font, hook_lines = _fit_font(draw, title, FONT_BOLD, 44, max_w, 2)
    lh = hook_font.size * 1.2
    for line in hook_lines:
        if y + lh > 1660:
            break
        y += lh / 2
        draw.text((W / 2, y), line, font=hook_font, fill=YELLOW, anchor="mm", stroke_width=3, stroke_fill=(0, 0, 0))
        y += lh / 2

    img.save(out, "JPEG", quality=92)
    return out
