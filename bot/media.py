"""Find free-to-use photos: Wikimedia Commons first, Pexels as a fallback."""

from __future__ import annotations

import html
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path

import requests

USER_AGENT = "CarloreDailyBot/1.0 (https://github.com/carloredaily/carlore-bot)"
COMMONS_API = "https://commons.wikimedia.org/w/api.php"
PEXELS_API = "https://api.pexels.com/v1/search"

# Licenses that allow commercial reuse (credit is given in the caption).
ALLOWED_LICENSES = re.compile(r"^(cc0|public domain|pd|cc by(-sa)? [0-9.]+)", re.I)
BAD_WORDS = re.compile(r"logo|badge|emblem|interior|engine bay|diagram|map|drawing|toy|model kit|lego", re.I)


@dataclass
class Photo:
    path: str
    credit: str  # empty when no credit is required


def _strip_html(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def _commons_candidates(query: str) -> list[dict]:
    params = {
        "action": "query",
        "format": "json",
        "generator": "search",
        "gsrsearch": f"{query} filetype:bitmap",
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
        if info.get("mime") not in ("image/jpeg", "image/png"):
            reason = f"type {info.get('mime')}"
        elif not ALLOWED_LICENSES.match(license_name):
            reason = f"license {license_name!r}"
        elif info.get("width", 0) < 900 or info.get("width", 0) < info.get("height", 1):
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
                "url": info.get("thumburl") or info["url"],
                "credit": f"{artist[:60]} ({license_name}, Wikimedia Commons)" if needs_credit else "",
            }
        )
    print(f"Commons '{query}': {len(pages)} results, {len(out)} usable, skipped {reasons}")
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


def _download(url: str, path: Path) -> None:
    r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=60)
    r.raise_for_status()
    path.write_bytes(r.content)


def find_photos(queries: list[str], car_name: str, workdir: Path) -> list[Photo]:
    """One photo per query, never the same photo twice."""
    workdir.mkdir(parents=True, exist_ok=True)
    used: set[str] = set()
    photos: list[Photo] = []
    for i, query in enumerate(queries):
        chosen = None
        for search in (query, car_name, f"{car_name} classic car"):
            for c in _commons_candidates(search):
                if c["url"] not in used:
                    chosen = c
                    break
            if chosen:
                break
        if not chosen:
            for c in _pexels_candidates(f"{car_name} classic car") + _pexels_candidates("classic car"):
                if c["url"] not in used:
                    chosen = c
                    break
        if not chosen:
            if photos:  # reuse the previous photo rather than fail
                photos.append(photos[-1])
                continue
            raise RuntimeError(f"No usable photo found for: {query}")
        used.add(chosen["url"])
        path = workdir / f"photo_{i}.jpg"
        _download(chosen["url"], path)
        photos.append(Photo(str(path), chosen["credit"]))
    return photos
