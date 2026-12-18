"""Let Claude look at candidate clips and pick the one that really fits the sentence."""

from __future__ import annotations

import base64
import json

import anthropic
import requests

from .script import MODEL

USER_AGENT = "CarloreDailyBot/1.0 (https://github.com/carloredaily/carlore-bot)"

SYSTEM = """You pick footage for a short video about a classic car. You get the sentence \
the narrator says, the car the video is about, and numbered preview frames of candidate \
clips. Pick the clip that clearly shows what the sentence is about. Be strict. Reject a \
clip when:
- it shows an unrelated subject (sports fields, offices, people or places that have \
nothing to do with the sentence);
- it shows a recognisable modern car or a different, recognisable car model while the \
sentence is about this specific classic car;
- it suggests something untrue (a race the car never ran, a place it was never at);
- it only matches a word and not the meaning.
When the sentence is about the car itself, only accept a clip that shows that exact car.
If no clip fits well, answer -1. A missing clip is better than an irrelevant one."""

SCHEMA = {
    "type": "object",
    "properties": {"choice": {"type": "integer"}, "reason": {"type": "string"}},
    "required": ["choice", "reason"],
    "additionalProperties": False,
}


def _image_block(url: str) -> dict | None:
    try:
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
        r.raise_for_status()
    except requests.RequestException:
        return None
    media_type = r.headers.get("content-type", "image/jpeg").split(";")[0]
    if media_type not in ("image/jpeg", "image/png", "image/webp", "image/gif"):
        return None
    return {"type": "image", "source": {"type": "base64", "media_type": media_type,
                                         "data": base64.b64encode(r.content).decode()}}


def pick(sentence: str, car: str, candidates: list[dict], max_candidates: int = 6) -> dict | None:
    """candidates need a "thumb" URL. Returns the chosen candidate or None."""
    content: list[dict] = []
    shown: list[dict] = []
    for c in candidates:
        if len(shown) >= max_candidates:
            break
        if not c.get("thumb"):
            continue
        block = _image_block(c["thumb"])
        if block is None:
            continue
        content += [{"type": "text", "text": f"Clip {len(shown)}:"}, block]
        shown.append(c)
    if not shown:
        return None
    content.append({"type": "text", "text": f"Car: {car}\nSentence: {sentence}\n"
                                            f"Which clip (0 to {len(shown) - 1}) fits, or -1?"})
    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=MODEL,
        max_tokens=4000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=SYSTEM,
        messages=[{"role": "user", "content": content}],
    )
    if response.stop_reason in ("refusal", "max_tokens"):
        return None
    answer = json.loads("".join(b.text for b in response.content if b.type == "text"))
    print(f"  Footage check for '{sentence[:50]}...': {answer['choice']} ({answer['reason'][:120]})")
    i = answer["choice"]
    return shown[i] if 0 <= i < len(shown) else None
