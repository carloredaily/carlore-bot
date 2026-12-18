"""Turn the script into speech with Kokoro (free, open-source, runs on the GitHub runner)."""

from __future__ import annotations

import os
import wave
from dataclasses import dataclass

import numpy as np

SAMPLE_RATE = 24000
VOICE = os.environ.get("TTS_VOICE", "am_michael")
SPEED = float(os.environ.get("TTS_SPEED", "1.05"))
PAUSE_BETWEEN_SEGMENTS = 0.25  # seconds of silence between segments


@dataclass
class Word:
    text: str
    start: float
    end: float


@dataclass
class Segment:
    text: str
    start: float
    end: float
    words: list[Word]


def _even_words(text: str, start: float, end: float) -> list[Word]:
    """Fallback timing: spread the words over the segment by their length."""
    parts = text.split()
    total = sum(len(p) + 1 for p in parts) or 1
    words, t = [], start
    for p in parts:
        d = (end - start) * (len(p) + 1) / total
        words.append(Word(p, t, t + d))
        t += d
    return words


def synthesize(segment_texts: list[str], wav_path: str) -> list[Segment]:
    from kokoro import KPipeline  # heavy import, only when needed

    pipeline = KPipeline(lang_code=VOICE[0])
    pieces: list[np.ndarray] = []
    segments: list[Segment] = []
    t = 0.0
    for text in segment_texts:
        seg_start = t
        words: list[Word] = []
        for result in pipeline(text, voice=VOICE, speed=SPEED, split_pattern=None):
            if result.audio is None:
                continue
            audio = result.audio.cpu().numpy().astype(np.float32)
            for tok in result.tokens or []:
                if not any(c.isalnum() for c in tok.text):
                    if words:  # glue punctuation to the previous word
                        words[-1].text += tok.text
                    continue
                if tok.start_ts is None or tok.end_ts is None:
                    continue
                words.append(Word(tok.text, t + tok.start_ts, t + tok.end_ts))
            pieces.append(audio)
            t += len(audio) / SAMPLE_RATE
        if not words:
            words = _even_words(text, seg_start, t)
        segments.append(Segment(text, seg_start, t, words))
        pause = np.zeros(int(PAUSE_BETWEEN_SEGMENTS * SAMPLE_RATE), dtype=np.float32)
        pieces.append(pause)
        t += PAUSE_BETWEEN_SEGMENTS

    audio = np.concatenate(pieces)
    peak = float(np.max(np.abs(audio))) or 1.0
    pcm = (audio / peak * 0.9 * 32767).astype(np.int16)
    with wave.open(wav_path, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SAMPLE_RATE)
        f.writeframes(pcm.tobytes())
    return segments
