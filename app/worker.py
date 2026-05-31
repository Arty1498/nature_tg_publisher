import os
import json
import threading
import time

import pytz
from apscheduler.schedulers.background import BackgroundScheduler

from app.config import get_config, validate_config
from app.health import start_health_server
from app.logger import logger
from app import db
from app.telegram import get_updates, delete_webhook
from app.service import prepare_daily_posts, publish_slot, handle_callback


def parse_hour_minute(value: str):
    hour, minute = value.strip().split(":")
    return int(hour), int(minute)


def polling_loop() -> None:
    config = get_config()

    logger.info("Telegram polling started")

    offset = None

    while True:
        try:
            updates = get_updates(
                bot_token=config.telegram_bot_token,
                offset=offset,
                timeout=30,
            )

            for update in updates.get("result", []):
                offset = update["update_id"] + 1

                if "callback_query" in update:
                    handle_callback(update["callback_query"])

        except Exception as e:
            logger.exception("Polling error: %s", e)
            time.sleep(5)


def start_scheduler() -> BackgroundScheduler:
    config = get_config()
    tz = pytz.timezone(config.timezone)

    scheduler = BackgroundScheduler(timezone=tz)

    prepare_hour, prepare_minute = parse_hour_minute(config.prepare_time)

    scheduler.add_job(
        prepare_daily_posts,
        trigger="cron",
        hour=prepare_hour,
        minute=prepare_minute,
        id="prepare_daily_posts",
        replace_existing=True,
    )

    for index, post_time in enumerate(config.post_times):
        hour, minute = parse_hour_minute(post_time)

        scheduler.add_job(
            publish_slot,
            trigger="cron",
            hour=hour,
            minute=minute,
            args=[index],
            id=f"publish_slot_{index}",
            replace_existing=True,
        )

    scheduler.start()

    logger.info("Scheduler started")
    logger.info("Timezone: %s", config.timezone)
    logger.info("Prepare time: %s", config.prepare_time)
    logger.info("Post times: %s", config.post_times)

    return scheduler


def main() -> None:
    validate_config()
    config = get_config()

    db.init_db()

    updated = db.backfill_publish_dates(config.prepare_time, config.timezone)
    if updated:
        logger.info("Backfilled publish_date for %s posts", updated)

    if config.data_dir:
        logger.info("Data directory: %s", config.data_dir)
    volume_path = os.getenv("RAILWAY_VOLUME_MOUNT_PATH")
    if volume_path:
        logger.info("Railway volume mounted at: %s", volume_path)
    elif os.getenv("RAILWAY_ENVIRONMENT"):
        logger.warning(
            "No Railway Volume detected — data resets on redeploy. "
            "Remove DATA_DIR from Variables or mount Volume at /data."
        )
    logger.info("Database: %s", config.database_path)
    logger.info("Images: %s", config.image_dir)

    start_health_server()
    delete_webhook(config.telegram_bot_token)

    thread = threading.Thread(target=polling_loop, daemon=True)
    thread.start()

    start_scheduler()

    logger.info("Worker is running")

    while True:
        time.sleep(60)


if __name__ == "__main__":
    main()