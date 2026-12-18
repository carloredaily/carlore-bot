"""Render the vertical Reel: photos with a slow zoom, a hook title and word-by-word captions."""

from __future__ import annotations

import random
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .media import Clip
from .voice import Segment, Word

W, H, FPS = 1080, 1920, 30
ROOT = Path(__file__).resolve().parent.parent
FONT_BLACK = str(ROOT / "assets/fonts/InterDisplay-Black.otf")
FONT_BOLD = str(ROOT / "assets/fonts/InterDisplay-Bold.otf")
MUSIC_DIR = ROOT / "assets/music"

YELLOW = (255, 212, 0)
WHITE = (255, 255, 255)
FG_W, FG_H = 1020, 680  # photo window, 3:2
FG_Y = 520  # top of the photo window
CAPTION_Y = 1330  # centre of the caption line
TITLE_Y = 330  # centre of the hook title
HANDLE = "@carlore.daily"
TAIL = 0.6  # seconds after the last word


def _cover(img: Image.Image, w: int, h: int) -> Image.Image:
    scale = max(w / img.width, h / img.height)
    img = img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)
    left, top = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((left, top, left + w, top + h))


def _background(img: Image.Image) -> Image.Image:
    bg = _cover(img, W // 4, H // 4).filter(ImageFilter.GaussianBlur(10)).resize((W, H), Image.BILINEAR)
    return Image.blend(bg, Image.new("RGB", (W, H), (0, 0, 0)), 0.55)


def _rounded_mask(w: int, h: int, r: int) -> Image.Image:
    m = Image.new("L", (w, h), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255)
    return m


class PhotoShot:
    """One photo with a Ken Burns move (zoom in or out, pan)."""

    def __init__(self, path: str, rng: random.Random, duration: float, mask: Image.Image):
        src = Image.open(path).convert("RGB")
        # largest 3:2 window inside the photo
        if src.width / src.height > FG_W / FG_H:
            bw, bh = src.height * FG_W / FG_H, src.height
        else:
            bw, bh = src.width, src.width * FG_H / FG_W
        self.src, self.bw, self.bh = src, bw, bh
        self.zoom_in = rng.random() < 0.6
        self.pan = rng.choice([-1, 1]) * rng.uniform(0.5, 1.0)
        self.bg = _background(src)
        self.duration, self.mask = duration, mask

    def frame(self, t: float) -> Image.Image:
        p = min(max(t / self.duration, 0), 1)
        z = 1 + 0.2 * (p if self.zoom_in else 1 - p)
        cw, ch = self.bw / z, self.bh / z
        cx = self.src.width / 2 + self.pan * (self.bw - cw) / 2 * (2 * p - 1)
        cy = self.src.height / 2
        box = (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)
        out = self.bg.copy()
        out.paste(self.src.resize((FG_W, FG_H), Image.BILINEAR, box=box), ((W - FG_W) // 2, FG_Y), self.mask)
        return out

    def close(self) -> None:
        pass


class VideoShot:
    """A video clip, read frame by frame through ffmpeg. Fullscreen fills 1080x1920,
    otherwise it plays in the same window as the photos over a blurred background."""

    def __init__(self, path: str, fullscreen: bool, duration: float, mask: Image.Image):
        self.fullscreen, self.mask = fullscreen, mask
        self.size = (W, H) if fullscreen else (FG_W, FG_H)
        w, h = self.size
        length = _probe_seconds(path)
        offset = max(0.0, min(1.0, length - duration - 0.1)) if length > duration else 0.0
        vf = f"fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
        if fullscreen:
            vf += ",eq=brightness=-0.06"  # keeps the white captions readable
        cmd = ["ffmpeg", "-loglevel", "error", "-stream_loop", "-1", "-ss", f"{offset:.2f}", "-i", path,
               "-t", f"{duration + 0.5:.2f}", "-an", "-vf", vf, "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
        self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.nbytes = w * h * 3
        self.last: Image.Image | None = None
        self.bg: Image.Image | None = None

    def frame(self, t: float) -> Image.Image:
        data = self.proc.stdout.read(self.nbytes)
        if len(data) == self.nbytes:
            self.last = Image.frombytes("RGB", self.size, data)
        if self.last is None:
            self.last = Image.new("RGB", self.size, (0, 0, 0))
        if self.fullscreen:
            return self.last.copy()
        if self.bg is None:
            self.bg = _background(self.last)
        out = self.bg.copy()
        out.paste(self.last, ((W - FG_W) // 2, FG_Y), self.mask)
        return out

    def close(self) -> None:
        self.proc.stdout.close()
        self.proc.kill()
        self.proc.wait()


def _probe_seconds(path: str) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                          "default=nw=1:nk=1", path], capture_output=True, text=True).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


def _word_groups(words: list[Word], max_words: int = 3, max_chars: int = 16) -> list[list[Word]]:
    groups, cur = [], []
    for w in words:
        if cur and (len(cur) >= max_words or len(" ".join(x.text for x in cur + [w])) > max_chars):
            groups.append(cur)
            cur = []
        cur.append(w)
        if w.text[-1:] in ".,!?;:":
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    return groups


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=font) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def render(
    segments: list[Segment],
    visuals: list[list[Clip]],
    title: str,
    wav_path: str,
    out_path: str,
    seed: int = 0,
) -> float:
    rng = random.Random(seed)
    duration = segments[-1].end + TAIL
    n_frames = int(duration * FPS)

    # timeline: (start, end, clip); long photo segments get two photos for more movement
    timeline: list[tuple[float, float, Clip]] = []
    for i, seg in enumerate(segments):
        start = 0.0 if i == 0 else seg.start
        end = segments[i + 1].start if i + 1 < len(segments) else duration
        clips = visuals[min(i, len(visuals) - 1)]
        if clips[0].kind == "photo" and len(clips) > 1 and end - start > 3.5:
            mid = (start + end) / 2
            timeline += [(start, mid, clips[0]), (mid, end, clips[1])]
        else:
            timeline.append((start, end, clips[0]))

    caption_font = ImageFont.truetype(FONT_BLACK, 84)
    title_font = ImageFont.truetype(FONT_BLACK, 76)
    handle_font = ImageFont.truetype(FONT_BOLD, 38)
    mask = _rounded_mask(FG_W, FG_H, 28)

    # caption groups with their on-screen time span
    groups: list[tuple[float, float, list[Word]]] = []
    for seg in segments:
        gs = _word_groups(seg.words)
        for i, g in enumerate(gs):
            end = gs[i + 1][0].start if i + 1 < len(gs) else g[-1].end + 0.15
            groups.append((g[0].start, end, g))

    # hook title layout (shown during the first segment)
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    title_lines = _wrap(probe, title.upper(), title_font, W - 160)[:3]

    music = sorted(MUSIC_DIR.glob("*.mp3")) if MUSIC_DIR.exists() else []
    cmd = [
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-i", wav_path,
    ]
    if music:
        track = music[seed % len(music)]
        cmd += ["-stream_loop", "-1", "-i", str(track),
                "-filter_complex", "[2:a]volume=0.12[m];[1:a][m]amix=inputs=2:duration=first:normalize=0[a]",
                "-map", "0:v", "-map", "[a]"]
    else:
        cmd += ["-map", "0:v", "-map", "1:a"]
    cmd += [
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-t", f"{duration:.2f}", "-movflags", "+faststart", out_path,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)

    current, shot = -1, None
    for f in range(n_frames):
        t = f / FPS
        idx = max(i for i, s in enumerate(segments) if s.start <= t or i == 0)
        k = max(j for j, e in enumerate(timeline) if e[0] <= t or j == 0)
        if k != current:
            if shot:
                shot.close()
            start, end, clip = timeline[k]
            if clip.kind == "video":
                shot = VideoShot(clip.path, clip.fullscreen, end - start, mask)
            else:
                shot = PhotoShot(clip.path, rng, end - start, mask)
            current = k

        frame = shot.frame(t - timeline[k][0])
        draw = ImageDraw.Draw(frame)

        # handle at the top
        draw.text((W / 2, 200), HANDLE, font=handle_font, fill=(255, 255, 255), anchor="mm")

        # hook title during the first segment
        if idx == 0:
            lh = 92
            y0 = TITLE_Y - lh * (len(title_lines) - 1) / 2
            for i, line in enumerate(title_lines):
                draw.text((W / 2, y0 + i * lh), line, font=title_font, fill=YELLOW,
                          stroke_width=6, stroke_fill=(0, 0, 0), anchor="mm")

        # captions, current word in yellow
        for g_start, g_end, g in groups:
            if g_start <= t < g_end:
                texts = [w.text.upper() for w in g]
                full = " ".join(texts)
                x = W / 2 - draw.textlength(full, font=caption_font) / 2
                for w, txt in zip(g, texts):
                    color = YELLOW if w.start <= t < w.end + 0.05 else WHITE
                    draw.text((x, CAPTION_Y), txt, font=caption_font, fill=color,
                              stroke_width=7, stroke_fill=(0, 0, 0), anchor="lm")
                    x += draw.textlength(txt + " ", font=caption_font)
                break

        proc.stdin.write(frame.tobytes())

    if shot:
        shot.close()
    proc.stdin.close()
    if proc.wait() != 0:
        raise RuntimeError("ffmpeg failed")
    return duration
