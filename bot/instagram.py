"""Publish a Reel with the Instagram API with Instagram Login (no Facebook Page needed)."""

from __future__ import annotations

import os
import time

import requests

API_VERSION = os.environ.get("IG_API_VERSION", "v24.0")


def _base(token: str) -> str:
    """Instagram-login tokens (IG...) use graph.instagram.com, Facebook-style tokens (EAA...) graph.facebook.com."""
    host = "graph.facebook.com" if token.startswith("EAA") else "graph.instagram.com"
    return f"https://{host}/{API_VERSION}"


def _check(r: requests.Response) -> dict:
    data = r.json()
    if r.status_code >= 400 or "error" in data:
        raise RuntimeError(f"Instagram API error {r.status_code}: {data}")
    return data


def refresh_token(token: str) -> str:
    """Extend the long-lived token by 60 days. Returns the (possibly new) token."""
    if token.startswith("EAA"):
        return token  # system-user tokens never expire
    r = requests.get(
        "https://graph.instagram.com/refresh_access_token",
        params={"grant_type": "ig_refresh_token", "access_token": token},
        timeout=30,
    )
    data = r.json()
    if "access_token" not in data:
        print(f"Token refresh skipped: {data}")
        return token
    days = int(data.get("expires_in", 0)) // 86400
    print(f"Token refreshed, valid for {days} more days")
    if data["access_token"] != token:
        print("::warning::Instagram returned a new token. Update the IG_ACCESS_TOKEN secret (see README).")
    return data["access_token"]


def publish_reel(video_url: str, caption: str, token: str, cover_url: str | None = None) -> str:
    BASE = _base(token)
    ig_id = os.environ.get("IG_USER_ID", "").strip()
    if not ig_id:
        me = _check(requests.get(f"{BASE}/me", params={"fields": "user_id,username", "access_token": token}, timeout=30))
        ig_id = me["user_id"]
    print(f"Publishing to Instagram account {ig_id}")

    data = {
        "media_type": "REELS",
        "video_url": video_url,
        "caption": caption,
        "share_to_feed": "true",
        "access_token": token,
    }
    if cover_url:
        data["cover_url"] = cover_url
        print(f"Cover: {cover_url}")
    container = _check(requests.post(f"{BASE}/{ig_id}/media", data=data, timeout=60))["id"]

    for _ in range(20):  # up to 10 minutes
        time.sleep(30)
        status = _check(
            requests.get(f"{BASE}/{container}", params={"fields": "status_code,status", "access_token": token}, timeout=30)
        )
        print(f"Upload status: {status.get('status_code')}")
        if status.get("status_code") == "FINISHED":
            break
        if status.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the video: {status}")
    else:
        raise RuntimeError("Instagram took too long to process the video")

    media = _check(
        requests.post(f"{BASE}/{ig_id}/media_publish", data={"creation_id": container, "access_token": token}, timeout=60)
    )
    print(f"Published! Media id {media['id']}")
    return media["id"]
