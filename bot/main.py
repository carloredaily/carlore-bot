"""Entry point.

  python -m bot.main generate --out site      # make today's Reel into ./site
  python -m bot.main publish --site-url URL   # post the Reel that is live on the preview site
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
START = dt.date(2026, 12, 19)  # day 0 of the topic list


def todays_topic(day: dt.date) -> str:
    lines = (ROOT / "topics.txt").read_text(encoding="utf-8").splitlines()
    topics = [l.strip() for l in lines if l.strip() and not l.startswith("#")]
    override = os.environ.get("TOPIC_OVERRIDE", "").strip()
    if override:
        return override
    return topics[(day - START).days % len(topics)]


def build_caption(script: dict, credits: list[str]) -> str:
    tags = " ".join("#" + t.lstrip("#").replace(" ", "") for t in script["hashtags"])
    caption = f"{script['caption']}\n\nFollow @carlore.daily for a new classic car story every day.\n\n{tags}"
    unique = list(dict.fromkeys(c for c in credits if c))
    if unique:
        caption += "\n\nPhotos: " + "; ".join(unique)
    return caption[:2200]


def generate(out: Path) -> None:
    from .media import find_photos
    from .render import render
    from .script import write_script
    from .voice import synthesize

    day = dt.date.today()
    topic = todays_topic(day)
    print(f"Topic: {topic}")
    work = ROOT / "work"
    work.mkdir(exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)

    script = write_script(topic)
    print(json.dumps(script, indent=2))

    texts = [s["text"] for s in script["segments"]]
    wav = str(work / "voice.wav")
    segments = synthesize(texts, wav)

    car_name = topic.split(":")[0].strip()
    photos = find_photos([s["image_query"] for s in script["segments"]], car_name, work / "photos")

    video_name = f"reel-{day.isoformat()}.mp4"
    duration = render(segments, [p.path for p in photos], script["on_screen_title"], wav, str(out / video_name),
                      seed=day.toordinal())
    caption = build_caption(script, [p.credit for p in photos])

    meta = {"date": day.isoformat(), "topic": topic, "video": video_name, "duration": round(duration, 1),
            "caption": caption, "script": texts}
    (out / "latest.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    (out / "index.html").write_text(_preview_page(meta), encoding="utf-8")
    print(f"Done: {video_name} ({duration:.1f}s)")


def _preview_page(meta: dict) -> str:
    import html
    return f"""<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Carlore preview</title>
<style>body{{font-family:system-ui;background:#111;color:#eee;max-width:480px;margin:auto;padding:16px}}
video{{width:100%;border-radius:12px}}pre{{white-space:pre-wrap;background:#222;padding:12px;border-radius:8px}}</style>
</head><body><h2>{html.escape(meta['topic'])}</h2><p>{meta['date']} &middot; {meta['duration']}s</p>
<video src="{meta['video']}" controls playsinline></video>
<h3>Caption</h3><pre>{html.escape(meta['caption'])}</pre></body></html>"""


def publish(site_url: str) -> None:
    from .instagram import publish_reel, refresh_token

    token = os.environ["IG_ACCESS_TOKEN"]
    site_url = site_url.rstrip("/") + "/"
    meta = requests.get(site_url + "latest.json", timeout=30).json()
    print(f"Publishing {meta['video']}: {meta['topic']}")
    token = refresh_token(token)
    publish_reel(site_url + meta["video"], meta["caption"], token)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--out", default="site")
    p = sub.add_parser("publish")
    p.add_argument("--site-url", required=True)
    args = ap.parse_args()
    if args.cmd == "generate":
        generate(Path(args.out))
    else:
        publish(args.site_url)


if __name__ == "__main__":
    sys.exit(main())
