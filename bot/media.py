"""Find free-to-use footage: Wikimedia Commons for the exact car, Pexels for scenes."""

from __future__ import annotations

import html
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

import requests

from .vision import pick

USER_AGENT = "CarloreDailyBot/1.0 (https://github.com/carloredaily/carlore-bot)"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
PEXELS_API = "https://api.pexels.com/v1/search"
PEXELS_VIDEO_API = "https://api.pexels.com/videos/search"
PIXABAY_API = "https://pixabay.com/api/"
PIXABAY_VIDEO_API = "https://pixabay.com/api/videos/"
MAX_VIDEO_BYTES = 120_000_000

# Licenses that allow commercial reuse (credit is given in the caption).
ALLOWED_LICENSES = re.compile(r"^(cc0|public domain|pd|cc by(-sa)? [0-9.]+)", re.I)
BAD_WORDS = re.compile(r"logo|badge|emblem|interior|engine bay|diagram|map|drawing|toy|model kit|lego", re.I)


@dataclass
class Clip:
    path: str
    kind: str  # "photo" or "video"
    fullscreen: bool  # True for vertical stock video that fills the screen
    credit: str  # empty when no credit is required


def _strip_html(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def _commons_candidates(query: str, kind: str = "photo") -> list[dict]:
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrsearch": f"{query} filetype:{'bitmap' if kind == 'photo' else 'video'}",
        "gsrnamespace": 6,
        "gsrlimit": 20,
        "prop": "imageinfo",
        "iiprop": "url|size|extmetadata|mime",
        "iiurlwidth": 1600,
    }
    for attempt in range(4):  # Commons search is sometimes "too busy"; wait and retry
        r = requests.get(COMMONS_API, params=params, headers={"User-Agent": USER_AGENT}, timeout=30)
        r.raise_for_status()
        data = r.json()
        if data.get("error", {}).get("code") != "cirrussearch-too-busy-error":
            break
        time.sleep(10 * (attempt + 1))
    if "error" in data or "warnings" in data:
        print(f"Commons API said: {data.get('error') or data.get('warnings')}")
    pages = sorted(data.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
    out = []
    reasons: dict[str, int] = {}
    for p in pages:
        info = (p.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata", {})
        license_name = _strip_html(meta.get("LicenseShortName", {}).get("value", ""))
        reason = None
        mime = info.get("mime", "")
        if kind == "photo" and mime not in ("image/jpeg", "image/png"):
            reason = f"type {mime}"
        elif kind == "video" and (not mime.startswith("video/") or info.get("size", 0) > MAX_VIDEO_BYTES):
            reason = f"type {mime} or too big"
        elif not ALLOWED_LICENSES.match(license_name):
            reason = f"license {license_name!r}"
        elif info.get("width", 0) < (900 if kind == "photo" else 640) or info.get("width", 0) < info.get("height", 1):
            reason = "small or portrait"  # want large landscape photos
        elif BAD_WORDS.search(p.get("title", "")):
            reason = "unwanted subject"
        if reason:
            reasons[reason] = reasons.get(reason, 0) + 1
            continue
        artist = _strip_html(meta.get("Artist", {}).get("value", "")) or "unknown"
        needs_credit = not re.match(r"^(cc0|public domain|pd)", license_name, re.I)
        out.append(
            {
                "url": (info.get("thumburl") or info["url"]) if kind == "photo" else info["url"],
                "credit": f"{artist[:60]} ({license_name}, Wikimedia Commons)" if needs_credit else "",
                "thumb": info.get("thumburl"),
            }
        )
    print(f"Commons {kind} '{query}': {len(pages)} results, {len(out)} usable, skipped {reasons}")
    return out


def _pexels_candidates(query: str) -> list[dict]:
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return []
    r = requests.get(
        PEXELS_API,
        params={"query": query, "orientation": "landscape", "per_page": 10},
        headers={"Authorization": key},
        timeout=30,
    )
    r.raise_for_status()
    return [{"url": p["src"]["large2x"], "credit": ""} for p in r.json().get("photos", [])]


def _pexels_videos(query: str, orientation: str) -> list[dict]:
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return []
    r = requests.get(
        PEXELS_VIDEO_API,
        params={"query": query, "orientation": orientation, "per_page": 15, "size": "medium"},
        headers={"Authorization": key},
        timeout=30,
    )
    r.raise_for_status()
    out = []
    for v in r.json().get("videos", []):
        if v.get("duration", 0) < 4:
            continue
        files = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4" and f.get("height")]
        if orientation == "portrait":
            files = [f for f in files if f["height"] > f["width"] and 1280 <= f["height"] <= 2160]
        else:
            files = [f for f in files if f["width"] > f["height"] and 1280 <= f["width"] <= 2560]
        if files:
            best = min(files, key=lambda f: abs(f["height"] - 1920) if orientation == "portrait" else abs(f["width"] - 1920))
            out.append({"url": best["link"], "credit": "", "id": f"pexels-{v['id']}", "thumb": v.get("image"),
                        "portrait": orientation == "portrait"})
    print(f"Pexels video '{query}' ({orientation}): {len(out)} usable")
    return out


def _pixabay_videos(query: str) -> list[dict]:
    """Pixabay stock video (free, commercial use, no credit needed). Mostly landscape."""
    key = os.environ.get("PIXABAY_API_KEY")
    if not key:
        return []
    r = requests.get(PIXABAY_VIDEO_API, params={"key": key, "q": query[:100], "per_page": 20,
                                               "safesearch": "true"}, timeout=30)
    r.raise_for_status()
    out = []
    for hit in r.json().get("hits", []):
        if hit.get("duration", 0) < 4:
            continue
        sizes = [v for v in hit.get("videos", {}).values() if v.get("url") and v.get("width")]
        good = [v for v in sizes if max(v["width"], v["height"]) >= 1280] or sizes
        if not good:
            continue
        best = min(good, key=lambda v: abs(max(v["width"], v["height"]) - 1920))
        out.append({"url": best["url"], "credit": "", "id": f"pixabay-{hit['id']}",
                    "portrait": best["height"] > best["width"], "thumb": best.get("thumbnail")})
    print(f"Pixabay video '{query}': {len(out)} usable")
    return out


def _pixabay_photos(query: str) -> list[dict]:
    key = os.environ.get("PIXABAY_API_KEY")
    if not key:
        return []
    r = requests.get(PIXABAY_API, params={"key": key, "q": query[:100], "image_type": "photo",
                                         "orientation": "horizontal", "per_page": 20,
                                         "safesearch": "true"}, timeout=30)
    r.raise_for_status()
    return [{"url": h["largeImageURL"], "credit": "", "id": f"pixabay-{h['id']}"}
            for h in r.json().get("hits", []) if h.get("largeImageURL")]


def _video_seconds(path: Path) -> float:
    """Length of the video stream in seconds, 0 if it cannot be read."""
    import subprocess
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name:format=duration",
             "-of", "default=nw=1:nk=1", str(path)],
            capture_output=True, text=True, timeout=60,
        ).stdout.split()
        if len(out) < 2:  # no video stream
            return 0.0
        return float(out[-1])
    except (subprocess.SubprocessError, ValueError):
        return 0.0


def _download(url: str, path: Path) -> None:
    r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=180)
    r.raise_for_status()
    path.write_bytes(r.content)


def find_visuals(segments: list[dict], car_name: str, workdir: Path) -> list[list[Clip]]:
    """For every script segment a list of 1 or 2 clips. Never uses the same file twice."""
    workdir.mkdir(parents=True, exist_ok=True)
    used: set[str] = set()
    n = 0

    def take(cands: list[dict], kind: str, fullscreen: bool, limit: int) -> list[Clip]:
        nonlocal n
        clips = []
        for c in cands:
            key = c.get("id") or c["url"]
            if key in used:
                continue
            used.add(key)
            n += 1
            path = workdir / f"{kind}_{n}{'.jpg' if kind == 'photo' else '.webm' if 'wikimedia' in c['url'] else '.mp4'}"
            try:
                _download(c["url"], path)
            except requests.RequestException as e:
                print(f"Download failed, skipping: {e}")
                continue
            if kind == "video" and _video_seconds(path) < 2.5:
                print(f"Unusable video, skipping: {c['url']}")
                continue
            clips.append(Clip(str(path), kind, c.get("portrait", fullscreen), c["credit"]))
            if len(clips) >= limit:
                break
        return clips

    def car_photos(query: str, limit: int) -> list[Clip]:
        for search in (query, car_name, f"{car_name} classic car"):
            clips = take(_commons_candidates(search, "photo"), "photo", False, limit)
            if clips:
                return clips
        return take(_pixabay_photos("classic car") + _pexels_candidates("classic car"), "photo", False, limit)

    def checked(cands: list[dict], sentence: str) -> list[Clip]:
        """Let Claude look at the unused candidates and keep only one that really fits."""
        fresh = [c for c in cands if (c.get("id") or c["url"]) not in used]
        choice = pick(sentence, car_name, fresh) if fresh else None
        return take([choice], "video", False, 1) if choice else []

    result: list[list[Clip]] = []
    car_videos = _commons_candidates(car_name, "video")  # real footage of the exact car, if any
    for seg in segments:
        clips: list[Clip] = []
        if seg.get("visual") == "scene":
            q = seg["scene_query"]
            clips = checked(_pexels_videos(q, "portrait") + _pixabay_videos(q), seg["text"])
        elif car_videos:
            clips = checked(car_videos, seg["text"])
        if not clips:
            clips = car_photos(seg["image_query"], 2)
        if not clips:
            if result:  # reuse the previous visual rather than fail
                clips = result[-1]
            else:
                raise RuntimeError(f"No usable visual found for: {seg['text']}")
        result.append(clips)
    return result
