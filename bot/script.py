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
- The picture must show what the voice says at that moment. For every segment choose:
  - visual "car": show the exact car (its looks, a detail, the car itself). Give \
image_query, a short Wikimedia Commons search that names the exact car, for example \
"Ferrari 250 GTO 1962" or "Ford GT40 Le Mans 1966". Use different angles across segments.
  - visual "scene": the sentence is about something around the car (racing, a rally \
stage, a factory, a designer at work, a crowd, a highway at night, money). Give \
scene_query, a 2 to 5 word stock video search with no brand or model names, for example \
"vintage rally car gravel", "vintage race cars track", "car factory assembly line". \
Add "vintage" or "classic" when the era matters. Only choose "scene" when stock footage can \
honestly show it.
  Always fill both image_query and scene_query (the other one is a fallback). The hook \
is always "car". Use "scene" for 2 or 3 of the other segments: every segment about an \
event, a place or an action (winning races or rallies, a factory, speed, a designer, \
money, a film) should be a "scene", so the video has moving footage that matches what \
is said. Never pick a scene that suggests something untrue (for example a race the car \
never ran); for a car that never raced, use scenes like "sports car mountain road".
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
                    "visual": {"type": "string", "enum": ["car", "scene"]},
                    "image_query": {"type": "string"},
                    "scene_query": {"type": "string"},
                },
                "required": ["text", "visual", "image_query", "scene_query"],
                "additionalProperties": False,
            },
        },
        "caption": {"type": "string"},
        "hashtags": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["on_screen_title", "segments", "caption", "hashtags"],
    "additionalProperties": False,
}


FACT_CHECK = """You are a meticulous automotive historian checking a script before it is \
published. Check every claim: names, years, numbers, records, who did what. Fix anything \
that is wrong. If a claim is doubtful or disputed, remove it or rephrase it so it is \
certainly true (for example "around" or "one of the"). Keep the style, structure, word \
count, visuals and queries, but change a visual or query if it would show \
something untrue. Return the full corrected script in the same JSON format."""


def _ask(system: str, user: str, effort: str) -> dict:
    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={
            "effort": effort,
            "format": {"type": "json_schema", "schema": SCHEMA},
        },
        system=system,
        messages=[{"role": "user", "content": user}],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError(f"Claude declined the request: {user[:80]}")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("Script was cut off (max_tokens)")
    text = "".join(b.text for b in response.content if b.type == "text")
    script = json.loads(text)
    if not 3 <= len(script["segments"]) <= 9:
        raise RuntimeError(f"Unexpected number of segments: {len(script['segments'])}")
    return script


def write_script(topic: str) -> dict:
    draft = _ask(SYSTEM, f"Topic for today's Reel: {topic}", effort="low")
    checked = _ask(
        FACT_CHECK,
        f"Topic: {topic}\n\nScript to check:\n{json.dumps(draft, indent=2)}",
        effort="high",
    )
    print("Draft before fact check:\n" + "\n".join(s["text"] for s in draft["segments"]))
    return checked
