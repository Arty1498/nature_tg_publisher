import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import List, Literal, Optional

import requests

from app.logger import logger

MediaKind = Literal["photo", "video"]


@dataclass
class PostMedia:
    url: Optional[str]
    kind: MediaKind


@dataclass
class InstagramPost:
    external_id: str
    caption: str
    url: str
    published_at: datetime
    like_count: int
    media_type: str
    media_url: Optional[str] = None
    media_kind: MediaKind = "photo"


def _safe_filename(external_id: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9_-]+", "_", external_id)
    return value.strip("_")[:80]


def resolve_post_media(item: dict) -> PostMedia:
    """Карусель — только первый слайд; видео/Reels — полный media_url."""
    media_type = (item.get("media_type") or "").upper()

    if media_type == "IMAGE":
        return PostMedia(url=item.get("media_url"), kind="photo")

    if media_type == "VIDEO":
        return PostMedia(url=item.get("media_url"), kind="video")

    if media_type == "CAROUSEL_ALBUM":
        children = (item.get("children") or {}).get("data") or []
        if not children:
            return PostMedia(url=None, kind="photo")

        first = children[0]
        child_type = (first.get("media_type") or "").upper()
        if child_type == "IMAGE":
            return PostMedia(url=first.get("media_url"), kind="photo")
        if child_type == "VIDEO":
            return PostMedia(url=first.get("media_url"), kind="video")
        return PostMedia(
            url=first.get("media_url") or first.get("thumbnail_url"),
            kind="photo",
        )

    url = item.get("media_url") or item.get("thumbnail_url")
    kind: MediaKind = "video" if media_type == "VIDEO" else "photo"
    return PostMedia(url=url, kind=kind)


def download_media(
    media_url: str,
    output_dir: str,
    external_id: str,
    media_kind: MediaKind = "photo",
) -> str:
    os.makedirs(output_dir, exist_ok=True)

    timeout = (15, 600) if media_kind == "video" else (15, 120)
    response = requests.get(media_url, timeout=timeout, stream=True)
    if not response.ok:
        raise RuntimeError(
            f"Failed to download IG media: {response.status_code} {response.text[:200]}"
        )

    content_type = (response.headers.get("Content-Type") or "").lower()
    if media_kind == "video" or "video" in content_type:
        ext = "mp4"
    elif "png" in content_type:
        ext = "png"
    elif "webp" in content_type:
        ext = "webp"
    else:
        ext = "jpg"

    path = os.path.join(output_dir, f"{_safe_filename(external_id)}.{ext}")

    with open(path, "wb") as f:
        for chunk in response.iter_content(chunk_size=1024 * 256):
            if chunk:
                f.write(chunk)

    logger.info("Downloaded IG %s: %s", media_kind, path)
    return path


def parse_instagram_timestamp(timestamp: str) -> datetime:
    try:
        return datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        return datetime.fromisoformat(timestamp.replace("Z", "+00:00"))


def _media_fields(caption_only: bool) -> str:
    base = f"id,caption,permalink,timestamp,like_count"
    if caption_only:
        return base
    return (
        f"{base},media_type,media_url,thumbnail_url,"
        f"children{{media_url,media_type,thumbnail_url}}"
    )


def fetch_recent_posts(
    graph_version: str,
    ig_user_id: str,
    source_username: str,
    access_token: str,
    hours_back: int = 24,
    limit: int = 25,
    caption_only: bool = False,
) -> List[InstagramPost]:
    url = f"https://graph.facebook.com/{graph_version}/{ig_user_id}"

    media_fields = _media_fields(caption_only)
    fields = (
        f"business_discovery.username({source_username})"
        f"{{username,media.limit({limit}){{{media_fields}}}}}"
    )

    params = {
        "fields": fields,
        "access_token": access_token,
    }

    mode = "caption only (AI images)" if caption_only else "caption + media"
    logger.info("Fetching Instagram posts for @%s | mode=%s", source_username, mode)

    response = requests.get(url, params=params, timeout=60)

    if not response.ok:
        raise RuntimeError(
            f"Instagram API error: {response.status_code} {response.text}"
        )

    data = response.json()
    items = (
        data.get("business_discovery", {})
        .get("media", {})
        .get("data", [])
    )

    logger.info("Instagram returned %s media items", len(items))

    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=hours_back)

    result = []

    for item in items:
        external_id = item.get("id")
        caption = (item.get("caption") or "").strip()
        permalink = item.get("permalink")
        timestamp = item.get("timestamp")

        if not external_id or not permalink or not timestamp:
            continue

        if not caption:
            logger.info("Skipping post without caption: %s", external_id)
            continue

        if caption_only:
            media_type = ""
            media_url = None
            media_kind: MediaKind = "photo"
        else:
            media_type = (item.get("media_type") or "IMAGE").upper()
            post_media = resolve_post_media(item)
            media_url = post_media.url
            media_kind = post_media.kind

        try:
            published_at = parse_instagram_timestamp(timestamp)
        except Exception as e:
            logger.warning("Cannot parse IG timestamp %s: %s", timestamp, e)
            continue

        if published_at < since:
            continue

        like_count = int(item.get("like_count") or 0)

        result.append(
            InstagramPost(
                external_id=external_id,
                caption=caption,
                url=permalink,
                published_at=published_at,
                like_count=like_count,
                media_type=media_type,
                media_url=media_url,
                media_kind=media_kind,
            )
        )

    result.sort(key=lambda x: x.published_at)

    logger.info("Filtered %s posts from last %s hours", len(result), hours_back)

    return result