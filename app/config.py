import os
from dataclasses import dataclass
from typing import List, Optional

from dotenv import load_dotenv

load_dotenv()


def _split_times(value: str) -> List[str]:
    return [x.strip() for x in value.split(",") if x.strip()]


def _is_railway() -> bool:
    return bool(os.getenv("RAILWAY_ENVIRONMENT"))


def _default_data_dir() -> str:
    # Railway injects this when a Volume is attached to the service
    volume_path = os.getenv("RAILWAY_VOLUME_MOUNT_PATH")
    if volume_path:
        return volume_path

    if os.getenv("DATA_DIR"):
        return os.getenv("DATA_DIR", "data")

    if _is_railway():
        return "/data"

    return "data"


def ensure_data_dirs(data_dir: str, image_dir: str, log_file: str) -> None:
    try:
        os.makedirs(data_dir, exist_ok=True)
        os.makedirs(image_dir, exist_ok=True)

        if log_file:
            log_dir = os.path.dirname(log_file)
            if log_dir:
                os.makedirs(log_dir, exist_ok=True)
    except OSError as e:
        if _is_railway():
            raise RuntimeError(
                f"Cannot create storage directory {data_dir}. "
                "Add a Railway Volume mounted at /data."
            ) from e
        raise


@dataclass
class Config:
    openai_api_key: str
    openai_text_model: str
    openai_image_model: str
    openai_image_size: str
    openai_image_quality: str

    meta_graph_version: str
    ig_user_id: str
    source_instagram_username: str
    instagram_access_token: str

    telegram_bot_token: str
    telegram_admin_chat_id: str
    telegram_channel_id: str

    timezone: str
    prepare_time: str
    post_times: List[str]
    max_posts_per_day: int
    ig_fetch_limit: int
    source_min_confidence: float
    use_ai_images: bool
    use_article_source_search: bool
    require_ig_media: bool

    data_dir: str
    database_path: str
    image_dir: str
    log_file: str


def get_config() -> Config:
    data_dir = _default_data_dir()

    database_path = os.getenv("DATABASE_PATH") or os.path.join(data_dir, "app.db")
    image_dir = os.getenv("IMAGE_DIR") or os.path.join(data_dir, "images")

    if os.getenv("LOG_FILE") is not None:
        log_file = os.getenv("LOG_FILE", "")
    elif _is_railway():
        log_file = ""
    else:
        log_file = os.path.join("logs", "app.log")

    config = Config(
        openai_api_key=os.getenv("OPENAI_API_KEY", ""),
        openai_text_model=os.getenv("OPENAI_TEXT_MODEL", "gpt-5.5"),
        openai_image_model=os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-2"),
        openai_image_size=os.getenv("OPENAI_IMAGE_SIZE", "1024x1024"),
        openai_image_quality=os.getenv("OPENAI_IMAGE_QUALITY", "medium"),

        meta_graph_version=os.getenv("META_GRAPH_VERSION", "v25.0"),
        ig_user_id=os.getenv("IG_USER_ID", ""),
        source_instagram_username=os.getenv("SOURCE_INSTAGRAM_USERNAME", "natgeo"),
        instagram_access_token=os.getenv("INSTAGRAM_ACCESS_TOKEN", ""),

        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", ""),
        telegram_admin_chat_id=os.getenv("TELEGRAM_ADMIN_CHAT_ID", ""),
        telegram_channel_id=os.getenv("TELEGRAM_CHANNEL_ID", ""),

        timezone=os.getenv("TIMEZONE", "Europe/Moscow"),
        prepare_time=os.getenv("PREPARE_TIME", "21:00"),
        post_times=_split_times(os.getenv("POST_TIMES", "08:30,12:45,18:15")),
        max_posts_per_day=int(os.getenv("MAX_POSTS_PER_DAY", "3")),
        ig_fetch_limit=int(os.getenv("IG_FETCH_LIMIT", "25")),
        source_min_confidence=float(os.getenv("SOURCE_MIN_CONFIDENCE", "0.6")),
        use_ai_images=os.getenv("USE_AI_IMAGES", "false").lower() in ("1", "true", "yes"),
        use_article_source_search=os.getenv(
            "USE_ARTICLE_SOURCE_SEARCH", "false"
        ).lower() in ("1", "true", "yes"),
        require_ig_media=os.getenv("REQUIRE_IG_MEDIA", "true").lower() in ("1", "true", "yes"),

        data_dir=data_dir,
        database_path=database_path,
        image_dir=image_dir,
        log_file=log_file,
    )

    ensure_data_dirs(config.data_dir, config.image_dir, config.log_file)
    return config


def validate_config(config: Optional[Config] = None) -> Config:
    config = config or get_config()
    missing = []

    if not config.openai_api_key:
        missing.append("OPENAI_API_KEY")
    if not config.ig_user_id:
        missing.append("IG_USER_ID")
    if not config.instagram_access_token:
        missing.append("INSTAGRAM_ACCESS_TOKEN")
    if not config.telegram_bot_token:
        missing.append("TELEGRAM_BOT_TOKEN")
    if not config.telegram_admin_chat_id:
        missing.append("TELEGRAM_ADMIN_CHAT_ID")
    if not config.telegram_channel_id:
        missing.append("TELEGRAM_CHANNEL_ID")

    if missing:
        raise RuntimeError(
            "Missing required env vars: " + ", ".join(missing)
        )

    if not config.post_times:
        raise RuntimeError("POST_TIMES must contain at least one time")

    if config.max_posts_per_day > len(config.post_times):
        raise RuntimeError(
            f"MAX_POSTS_PER_DAY ({config.max_posts_per_day}) cannot exceed "
            f"number of POST_TIMES ({len(config.post_times)})"
        )

    return config
