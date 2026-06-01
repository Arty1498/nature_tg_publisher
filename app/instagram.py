from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import List

import requests

from app.logger import logger


@dataclass
class InstagramPost:
    external_id: str
    caption: str
    url: str
    published_at: datetime
    like_count: int


def parse_instagram_timestamp(timestamp: str) -> datetime:
    try:
        return datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%S%z")
    except ValueError:
        return datetime.fromisoformat(timestamp.replace("Z", "+00:00"))


def fetch_recent_posts(
    graph_version: str,
    ig_user_id: str,
    source_username: str,
    access_token: str,
    hours_back: int = 24,
    limit: int = 25,
) -> List[InstagramPost]:
    url = f"https://graph.facebook.com/{graph_version}/{ig_user_id}"

    fields = (
        f"business_discovery.username({source_username})"
        f"{{username,media.limit({limit})"
        f"{{id,caption,permalink,timestamp,media_type,like_count}}}}"
    )

    params = {
        "fields": fields,
        "access_token": access_token,
    }

    logger.info("Fetching Instagram posts for @%s", source_username)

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

        if not external_id or not caption or not permalink or not timestamp:
            continue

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
            )
        )

    result.sort(key=lambda x: x.published_at)

    logger.info("Filtered %s posts from last %s hours", len(result), hours_back)

    return result