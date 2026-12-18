"""Write the Reel script with Claude."""

from __future__ import annotations

import json
import os

import anthropic

MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")

SYSTEM = """You write scripts for @carlore.daily, a faceless Instagram account that tells \
short stories about classic cars. The voice-over is read by a text-to-speech voice, so \
write plain spoken English: no emoji, no hashtags, no abbreviations a TTS voice would \
misread (write "miles per hour", not "mph"), and spell out numbers that are awkward to read.

Rules:
- Only use facts that are well documented. If you are not sure about a number or a date, \
leave it out. Never invent quotes.
- 70 to 90 words in total, so the video lasts 30 to 40 seconds. Count them.
- Segment 1 is the hook: one punchy sentence that makes people stop scrolling.
- Then 4 to 6 short segments with the story, each one or two sentences.
- The last segment asks the viewer a simple question to answer in the comments.
- For every segment give an image_query: a short Wikimedia Commons search for a photo \
that fits that moment, always naming the exact car (for example "Ferrari 250 GTO 1962" or \
"Ford GT40 Le Mans 1966"). Use different angles or contexts across segments.
- on_screen_title: 2 to 6 words shown on screen during the hook, in capitals is fine.
- caption: 1 to 3 short sentences for the Instagram caption, ending with a question.
- hashtags: 8 to 12 relevant hashtags without the # sign."""

SCHEMA = {
    "type": "object",
    "properties": {
        "on_screen_title": {"type": "string"},
        "segments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "image_query": {"type": "string"},
                },
                "required": ["text", "image_query"],
                "additionalProperties": False,
            },
        },
        "caption": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["on_screen_title", "segments", "caption", "hashtags"],
    "additionalProperties": False,
}


def write_script(topic: str) -> dict:
    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={
            "effort": "low",
            "format": {"type": "json_schema", "schema": SCHEMA},
        },
        system=SYSTEM,
        messages=[{"role": "user", "content": f"Topic for today's Reel: {topic}"}],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError(f"Claude declined the topic: {topic}")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("Script was cut off (max_tokens)")
    text = "".join(b.text for b in response.content if b.type == "text")
    script = json.loads(text)
    if not 3 <= len(script["segments"]) <= 9:
        raise RuntimeError(f"Unexpected number of segments: {len(script['segments'])}")
    return script
