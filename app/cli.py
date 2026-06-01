import sys

from app import db
from app.config import get_config, validate_config
from app.formatting import normalize_telegram_html
from app.service import (
    get_today,
    prepare_daily_posts,
    send_generated_posts_for_approval,
    publish_slot,
    set_post_status,
)
from app.worker import polling_loop, main as run_worker
from app.logger import logger


def print_usage() -> None:
    print("Usage:")
    print("  python -m app.cli run              # production: scheduler + TG buttons")
    print("  python -m app.cli prepare-live     # debug: prepare + listen for buttons")
    print("  python -m app.cli status")
    print("  python -m app.cli prepare")
    print("  python -m app.cli resend")
    print("  python -m app.cli publish <slot_index>")
    print("  python -m app.cli publish-all")
    print("  python -m app.cli approve <post_id>")
    print("  python -m app.cli reject <post_id>")
    print("  python -m app.cli reset <post_id>")
    print("  python -m app.cli delete <post_id>")
    print("  python -m app.cli fix-format <post_id>")
    print("  python -m app.cli poll")


def _init() -> None:
    db.init_db()
    config = get_config()
    updated = db.backfill_publish_dates(config.prepare_time, config.timezone)
    if updated:
        logger.info("Backfilled publish_date for %s posts", updated)


def print_status() -> None:
    today = get_today()
    published_today = db.count_published_on_date(today)
    backlog = db.count_approved_unpublished()
    posts = db.list_posts_for_publish_date(today)

    print(f"Today: {today}")
    print(f"Published today: {published_today}")
    print(f"Approved backlog: {backlog}")
    print(f"Posts (publish_date={today}): {len(posts)}")

    for post in posts:
        has_media = "yes" if post.get("image_path") else "no"
        media_kind = post.get("media_kind") or "photo"
        likes = post.get("ig_like_count") or 0
        slot = post.get("slot_time") or "—"
        print(
            f"#{post['id']} | ❤️ {likes} | slot={slot} | "
            f"status={post['status']} | media={has_media} ({media_kind}) | "
            f"publish={post.get('publish_date') or post.get('run_date')}"
        )


def start_polling() -> None:
    from app.telegram import delete_webhook

    config = get_config()
    delete_webhook(config.telegram_bot_token)
    logger.info("Polling Telegram callbacks. Press Ctrl+C to stop.")
    polling_loop()


def main() -> None:
    _init()

    if len(sys.argv) < 2:
        print_usage()
        return

    command = sys.argv[1]

    if command in ("run", "worker"):
        validate_config()
        run_worker()
        return

    if command == "prepare-live":
        validate_config()
        prepare_daily_posts()
        start_polling()
        return

    if command == "status":
        print_status()
        return

    if command == "prepare":
        validate_config()
        prepare_daily_posts()
        print("\nNext: run worker for TG buttons -> python -m app.cli run")
        print("Or debug in this terminal -> python -m app.cli poll")
        return

    if command == "resend":
        validate_config()
        send_generated_posts_for_approval(get_today())
        return

    if command == "publish":
        if len(sys.argv) < 3:
            print("Missing slot_index (0=08:30, 1=12:45, 2=18:15)")
            return

        validate_config()
        slot_index = int(sys.argv[2])
        publish_slot(slot_index)
        return

    if command == "publish-all":
        validate_config()
        config = get_config()

        for index, _ in enumerate(config.post_times):
            publish_slot(index)

        return

    if command == "approve":
        if len(sys.argv) < 3:
            print("Missing post_id")
            return

        post_id = int(sys.argv[2])
        post = set_post_status(post_id, "approved")
        print(f"Post #{post_id} approved (status={post['status']})")
        return

    if command == "reject":
        if len(sys.argv) < 3:
            print("Missing post_id")
            return

        post_id = int(sys.argv[2])
        post = set_post_status(post_id, "rejected")
        print(f"Post #{post_id} rejected (status={post['status']})")
        return

    if command == "reset":
        if len(sys.argv) < 3:
            print("Missing post_id")
            return

        post_id = int(sys.argv[2])
        db.reset_post_for_resend(post_id)
        print(f"Post #{post_id} reset to generated. Run: python -m app.cli resend")
        return

    if command == "delete":
        if len(sys.argv) < 3:
            print("Missing post_id")
            return

        post_id = int(sys.argv[2])
        db.delete_post(post_id)
        print(f"Post #{post_id} deleted from database")
        return

    if command == "fix-format":
        if len(sys.argv) < 3:
            print("Missing post_id")
            return

        post_id = int(sys.argv[2])
        post = db.get_post_by_id(post_id)
        if not post:
            print(f"Post #{post_id} not found")
            return

        fixed = normalize_telegram_html(post.get("ru_text") or "")
        db.update_post(post_id, ru_text=fixed)
        print(f"Post #{post_id} text updated with HTML formatting")
        return

    if command == "poll":
        validate_config()
        start_polling()
        return

    print(f"Unknown command: {command}")
    print_usage()


if __name__ == "__main__":
    main()
