from datetime import datetime
from html import escape
from typing import Optional

import pytz

from app.config import get_config
from app.logger import logger
from app import db
from app.instagram import fetch_recent_posts, download_media
from app.ai import (
    adapt_caption_to_russian,
    build_image_prompt,
    generate_image,
)
from app.formatting import normalize_telegram_html, build_source_footer, strip_html_tags
from app.source_finder import find_best_source
from app.schedule import compute_publish_date
from app.telegram import (
    send_photo,
    send_video,
    send_message,
    edit_message_caption,
    edit_message_text,
    answer_callback_query,
)


def get_today() -> str:
    config = get_config()
    tz = pytz.timezone(config.timezone)
    return datetime.now(tz).strftime("%Y-%m-%d")


def approval_keyboard(post_id: int) -> dict:
    return {
        "inline_keyboard": [
            [
                {
                    "text": "✅ ОК",
                    "callback_data": f"approve:{post_id}",
                },
                {
                    "text": "❌ Отклонить",
                    "callback_data": f"reject:{post_id}",
                },
            ]
        ]
    }


def make_admin_caption(post: dict) -> str:
    status = escape(str(post.get("status") or ""))
    publish_date = escape(str(post.get("publish_date") or post.get("run_date") or ""))
    ig_time = escape(str(post.get("ig_published_at") or "")[:16].replace("T", " "))
    likes = int(post.get("ig_like_count") or 0)
    slot = post.get("slot_time")

    body = normalize_telegram_html(post.get("ru_text") or "")
    article_url = post.get("article_source_url")
    if article_url:
        body += build_source_footer(article_url)

    header = f"❤️ {likes:,} лайков\nПубликация: {publish_date}"
    if slot:
        header += f" · слот {escape(str(slot))}"

    return (
        f"{header}\n"
        f"IG: {ig_time}\n"
        f"Статус: {status}\n\n"
        f"{body}"
    )


def make_final_caption(post: dict) -> str:
    text = normalize_telegram_html(post.get("ru_text") or "")
    article_url = post.get("article_source_url")
    if article_url:
        text += build_source_footer(article_url)
    return text


def _post_media_kind(post: dict) -> str:
    return post.get("media_kind") or "photo"


def send_post_media(
    *,
    bot_token: str,
    chat_id: str,
    post: dict,
    caption: str,
    reply_markup: Optional[dict] = None,
) -> dict:
    media_path = post.get("image_path")
    if not media_path:
        return send_message(
            bot_token=bot_token,
            chat_id=chat_id,
            text=caption,
            reply_markup=reply_markup,
        )

    if _post_media_kind(post) == "video":
        return send_video(
            bot_token=bot_token,
            chat_id=chat_id,
            video_path=media_path,
            caption=caption,
            reply_markup=reply_markup,
        )

    return send_photo(
        bot_token=bot_token,
        chat_id=chat_id,
        photo_path=media_path,
        caption=caption,
        reply_markup=reply_markup,
    )


def update_admin_message(post: dict, message: dict) -> None:
    config = get_config()
    message_id = message.get("message_id")
    if not message_id:
        return

    caption = make_admin_caption(post)
    has_media_caption = bool(message.get("photo") or message.get("video"))

    try:
        if has_media_caption:
            edit_message_caption(
                bot_token=config.telegram_bot_token,
                chat_id=config.telegram_admin_chat_id,
                message_id=message_id,
                caption=caption,
                reply_markup=None,
            )
        else:
            edit_message_text(
                bot_token=config.telegram_bot_token,
                chat_id=config.telegram_admin_chat_id,
                message_id=message_id,
                text=caption,
                reply_markup=None,
            )
    except Exception as e:
        logger.warning("Could not update admin message for post %s: %s", post["id"], e)


def set_post_status(post_id: int, status: str) -> dict:
    post = db.get_post_by_id(post_id)
    if not post:
        raise ValueError(f"Post {post_id} not found")

    if post["status"] == status:
        return post

    db.update_post(post_id, status=status, error=None)
    return db.get_post_by_id(post_id)


def prepare_daily_posts() -> None:
    config = get_config()
    run_date = get_today()

    logger.info("=== PREPARE DAILY POSTS START | run_date=%s ===", run_date)

    try:
        ig_posts = fetch_recent_posts(
            graph_version=config.meta_graph_version,
            ig_user_id=config.ig_user_id,
            source_username=config.source_instagram_username,
            access_token=config.instagram_access_token,
            hours_back=24,
            limit=config.ig_fetch_limit,
            caption_only=config.use_ai_images,
        )
    except Exception as e:
        logger.exception("Failed to fetch Instagram posts: %s", e)
        send_message(
            config.telegram_bot_token,
            config.telegram_admin_chat_id,
            f"❌ Ошибка при получении Instagram-постов:\n{e}",
        )
        return

    if not ig_posts:
        logger.info("No Instagram posts for last 24 hours")
        send_message(
            config.telegram_bot_token,
            config.telegram_admin_chat_id,
            "Сегодня новых постов за последние 24 часа не найдено.",
        )
        return

    publish_date = compute_publish_date(
        run_date=run_date,
        slot_time=config.post_times[0],
        prepare_time=config.prepare_time,
        timezone=config.timezone,
    )

    logger.info(
        "Preparing all %s posts for moderation (publish max %s by likes at %s)",
        len(ig_posts),
        config.max_posts_per_day,
        ", ".join(config.post_times),
    )

    created_count = 0

    for ig_post in ig_posts:
        if db.external_id_exists(ig_post.external_id):
            logger.info("Post already exists, skipping: %s", ig_post.external_id)
            continue

        try:
            ru_text = adapt_caption_to_russian(
                caption=ig_post.caption,
                api_key=config.openai_api_key,
                model=config.openai_text_model,
            )

            if not ru_text:
                logger.info("Post skipped by text model: %s", ig_post.external_id)
                continue

            article_source_url = None
            if config.use_article_source_search:
                try:
                    source = find_best_source(
                        post_text=strip_html_tags(ru_text),
                        api_key=config.openai_api_key,
                        model=config.openai_text_model,
                        min_confidence=config.source_min_confidence,
                    )
                    if source:
                        article_source_url = source.get("best_url")
                except Exception as e:
                    logger.warning(
                        "Source search failed for post %s: %s",
                        ig_post.external_id,
                        e,
                    )

            image_path = None
            media_kind = "photo"
            image_prompt = ""

            if config.use_ai_images:
                image_prompt = build_image_prompt(ig_post.caption)
                try:
                    image_path = generate_image(
                        prompt=image_prompt,
                        output_dir=config.image_dir,
                        external_id=ig_post.external_id,
                        api_key=config.openai_api_key,
                        model=config.openai_image_model,
                        size=config.openai_image_size,
                        quality=config.openai_image_quality,
                    )
                except Exception as e:
                    logger.warning(
                        "Image generation failed for post %s. Continuing with text only. Error: %s",
                        ig_post.external_id,
                        e,
                    )
            else:
                if not ig_post.media_url:
                    if config.require_ig_media:
                        logger.info(
                            "Post skipped: no IG media URL: %s",
                            ig_post.external_id,
                        )
                        continue
                else:
                    media_kind = ig_post.media_kind
                    try:
                        image_path = download_media(
                            media_url=ig_post.media_url,
                            output_dir=config.image_dir,
                            external_id=ig_post.external_id,
                            media_kind=media_kind,
                        )
                    except Exception as e:
                        logger.warning(
                            "IG media download failed for post %s: %s",
                            ig_post.external_id,
                            e,
                        )
                        if config.require_ig_media:
                            continue

            inserted = db.insert_post(
                run_date=run_date,
                publish_date=publish_date,
                external_id=ig_post.external_id,
                source_username=config.source_instagram_username,
                source_url=ig_post.url,
                ig_published_at=ig_post.published_at.isoformat(),
                original_caption=ig_post.caption,
                ru_text=ru_text,
                image_prompt=image_prompt,
                image_path=image_path,
                media_kind=media_kind,
                ig_like_count=ig_post.like_count,
                article_source_url=article_source_url,
            )

            if inserted:
                created_count += 1
                logger.info(
                    "Created post %s | likes=%s | publish_date=%s",
                    ig_post.external_id,
                    ig_post.like_count,
                    publish_date,
                )

        except Exception as e:
            logger.exception("Failed to process IG post %s: %s", ig_post.external_id, e)
            send_message(
                config.telegram_bot_token,
                config.telegram_admin_chat_id,
                f"❌ Ошибка при подготовке поста {ig_post.external_id}:\n{e}",
            )

    logger.info("Created %s posts. Sending approvals.", created_count)

    send_generated_posts_for_approval(run_date)

    posts = db.list_posts_for_date(run_date)
    pending = [p for p in posts if p["status"] == "sent_for_approval"]

    if pending:
        send_message(
            config.telegram_bot_token,
            config.telegram_admin_chat_id,
            (
                f"📋 Отправлено постов на модерацию: {len(pending)}.\n"
                f"В канал — топ-{config.max_posts_per_day} одобренных по лайкам "
                f"({', '.join(config.post_times)}), остальные не публикуются.\n"
                "Нажми ✅ ОК или ❌ Отклонить под каждым постом.\n\n"
                "Кнопки работают, если запущен worker:\n"
                "python -m app.cli run"
            ),
        )

    logger.info("=== PREPARE DAILY POSTS END ===")


def send_generated_posts_for_approval(run_date: str) -> None:
    config = get_config()

    posts = db.list_unsent_generated_posts(run_date)

    if not posts:
        logger.info("No generated unsent posts for approval")
        return

    for post in posts:
        try:
            result = send_post_media(
                bot_token=config.telegram_bot_token,
                chat_id=config.telegram_admin_chat_id,
                post=post,
                caption=make_admin_caption(post),
                reply_markup=approval_keyboard(post["id"]),
            )

            message_id = result.get("result", {}).get("message_id")

            db.update_post(
                post["id"],
                status="sent_for_approval",
                admin_message_id=message_id,
                admin_sent_at=datetime.utcnow().isoformat(),
            )

            logger.info("Sent post %s for approval", post["id"])

        except Exception as e:
            logger.exception("Failed to send post %s for approval: %s", post["id"], e)
            db.update_post(post["id"], error=str(e))


def handle_callback(callback_query: dict) -> None:
    config = get_config()

    callback_id = callback_query.get("id")
    data = callback_query.get("data", "")
    message = callback_query.get("message", {})

    logger.info("Received callback: %s", data)

    if ":" not in data:
        answer_callback_query(config.telegram_bot_token, callback_id, "Неизвестная команда")
        return

    action, raw_post_id = data.split(":", 1)

    try:
        post_id = int(raw_post_id)
    except ValueError:
        answer_callback_query(config.telegram_bot_token, callback_id, "Некорректный ID")
        return

    post = db.get_post_by_id(post_id)

    if not post:
        answer_callback_query(config.telegram_bot_token, callback_id, "Пост не найден")
        return

    if action == "approve":
        if post.get("published_at") or post["status"] == "published":
            answer_callback_query(config.telegram_bot_token, callback_id, "Уже опубликовано")
            return

        if post["status"] == "approved":
            answer_callback_query(config.telegram_bot_token, callback_id, "Уже одобрено")
            return

        if post["status"] not in ("sent_for_approval", "generated"):
            answer_callback_query(
                config.telegram_bot_token,
                callback_id,
                "Нельзя одобрить в этом статусе",
            )
            return

        updated_post = set_post_status(post_id, "approved")
        answer_callback_query(config.telegram_bot_token, callback_id, "Одобрено ✅")
        update_admin_message(updated_post, message)
        logger.info("Post approved: %s", post_id)
        return

    if action == "reject":
        if post["status"] == "rejected":
            answer_callback_query(config.telegram_bot_token, callback_id, "Уже отклонено")
            return

        updated_post = set_post_status(post_id, "rejected")
        answer_callback_query(config.telegram_bot_token, callback_id, "Отклонено")
        update_admin_message(updated_post, message)
        logger.info("Post rejected: %s", post_id)
        return

    answer_callback_query(config.telegram_bot_token, callback_id, "Неизвестная команда")


def publish_slot(slot_index: int) -> None:
    config = get_config()
    today = get_today()

    if slot_index >= len(config.post_times):
        logger.info("Invalid slot index %s", slot_index)
        return

    if slot_index >= config.max_posts_per_day:
        logger.info("Slot %s exceeds max posts per day", slot_index)
        return

    published_today = db.count_published_on_date(today)
    if published_today >= config.max_posts_per_day:
        logger.info(
            "Daily limit reached (%s/%s on %s)",
            published_today,
            config.max_posts_per_day,
            today,
        )
        return

    slot_time = config.post_times[slot_index]

    logger.info(
        "Publishing likes rank %s at %s on %s",
        slot_index,
        slot_time,
        today,
    )

    post = db.get_approved_post_by_likes_rank(slot_index)

    if not post:
        backlog = db.count_approved_unpublished()
        logger.info(
            "No approved post for rank %s (%s in backlog)",
            slot_index,
            backlog,
        )
        return

    try:
        send_post_media(
            bot_token=config.telegram_bot_token,
            chat_id=config.telegram_channel_id,
            post=post,
            caption=make_final_caption(post),
            reply_markup=None,
        )

        db.update_post(
            post["id"],
            status="published",
            published_at=datetime.utcnow().isoformat(),
            slot_index=slot_index,
            slot_time=slot_time,
            error=None,
        )

        logger.info(
            "Published post %s | likes=%s | slot=%s",
            post["id"],
            post.get("ig_like_count"),
            slot_time,
        )

    except Exception as e:
        logger.exception("Failed to publish post %s: %s", post["id"], e)
        db.update_post(post["id"], error=str(e))