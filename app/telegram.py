import json
import time
from typing import Optional, Dict, Any

import requests

from app.formatting import normalize_telegram_html
from app.logger import logger

PARSE_MODE = "HTML"


def _with_html(text: str) -> str:
    return normalize_telegram_html(text)


def _post_with_parse_mode(url: str, payload: dict) -> Dict[str, Any]:
    try:
        return _request_with_retries("POST", url, json=payload)
    except RuntimeError as e:
        if "can't parse entities" not in str(e):
            raise

        logger.warning("HTML parse failed, sending without formatting")
        payload = dict(payload)
        payload.pop("parse_mode", None)
        return _request_with_retries("POST", url, json=payload)


def _request_with_retries(
    method: str,
    url: str,
    *,
    data: Optional[dict] = None,
    json: Optional[dict] = None,
    params: Optional[dict] = None,
    files: Optional[dict] = None,
    retries: int = 3,
    connect_timeout: int = 10,
    read_timeout: int = 120,
) -> Dict[str, Any]:
    last_error = None

    for attempt in range(1, retries + 1):
        try:
            if method.upper() == "POST":
                response = requests.post(
                    url,
                    data=data,
                    json=json,
                    params=params,
                    files=files,
                    timeout=(connect_timeout, read_timeout),
                )
            else:
                response = requests.get(
                    url,
                    params=params,
                    timeout=(connect_timeout, read_timeout),
                )

            if not response.ok:
                raise RuntimeError(
                    f"Telegram API error: {response.status_code} {response.text}"
                )

            return response.json()

        except Exception as e:
            last_error = e
            logger.warning(
                "Telegram request failed attempt %s/%s: %s",
                attempt,
                retries,
                e,
            )
            time.sleep(2 * attempt)

    raise RuntimeError(f"Telegram request failed after retries: {last_error}")


def delete_webhook(bot_token: str) -> None:
    url = f"https://api.telegram.org/bot{bot_token}/deleteWebhook"

    try:
        _request_with_retries(
            "POST",
            url,
            json={"drop_pending_updates": False},
            retries=2,
            read_timeout=60,
        )
        logger.info("Telegram webhook deleted")
    except Exception as e:
        logger.warning("Could not delete webhook: %s", e)


def send_message(
    bot_token: str,
    chat_id: str,
    text: str,
    reply_markup: Optional[dict] = None,
) -> Dict[str, Any]:
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    payload = {
        "chat_id": chat_id,
        "text": _with_html(text),
        "parse_mode": PARSE_MODE,
        "disable_web_page_preview": True,
    }

    if reply_markup:
        payload["reply_markup"] = reply_markup

    return _post_with_parse_mode(url, payload)


def send_video(
    bot_token: str,
    chat_id: str,
    video_path: str,
    caption: str,
    reply_markup: Optional[dict] = None,
) -> Dict[str, Any]:
    url = f"https://api.telegram.org/bot{bot_token}/sendVideo"

    data = {
        "chat_id": chat_id,
        "caption": _with_html(caption),
        "parse_mode": PARSE_MODE,
        "supports_streaming": True,
    }

    if reply_markup:
        data["reply_markup"] = json.dumps(reply_markup, ensure_ascii=False)

    with open(video_path, "rb") as video:
        files = {"video": video}
        try:
            return _request_with_retries(
                "POST",
                url,
                data=data,
                files=files,
                read_timeout=600,
            )
        except RuntimeError as e:
            if "can't parse entities" not in str(e):
                raise

            logger.warning("HTML parse failed for video caption, sending plain")
            data.pop("parse_mode", None)
            video.seek(0)
            return _request_with_retries(
                "POST",
                url,
                data=data,
                files=files,
                read_timeout=600,
            )


def send_photo(
    bot_token: str,
    chat_id: str,
    photo_path: str,
    caption: str,
    reply_markup: Optional[dict] = None,
) -> Dict[str, Any]:
    url = f"https://api.telegram.org/bot{bot_token}/sendPhoto"

    data = {
        "chat_id": chat_id,
        "caption": _with_html(caption),
        "parse_mode": PARSE_MODE,
    }

    if reply_markup:
        import json
        data["reply_markup"] = json.dumps(reply_markup, ensure_ascii=False)

    with open(photo_path, "rb") as photo:
        files = {"photo": photo}
        try:
            return _request_with_retries(
                "POST",
                url,
                data=data,
                files=files,
                read_timeout=180,
            )
        except RuntimeError as e:
            if "can't parse entities" not in str(e):
                raise

            logger.warning("HTML parse failed for photo caption, sending plain")
            data.pop("parse_mode", None)
            photo.seek(0)
            return _request_with_retries(
                "POST",
                url,
                data=data,
                files=files,
                read_timeout=180,
            )


def edit_message_caption(
    bot_token: str,
    chat_id: str,
    message_id: int,
    caption: str,
    reply_markup: Optional[dict] = None,
) -> Dict[str, Any]:
    url = f"https://api.telegram.org/bot{bot_token}/editMessageCaption"

    payload = {
        "chat_id": chat_id,
        "message_id": message_id,
        "caption": _with_html(caption),
        "parse_mode": PARSE_MODE,
    }

    if reply_markup is not None:
        payload["reply_markup"] = reply_markup

    try:
        return _post_with_parse_mode(url, payload)
    except RuntimeError as e:
        if "message is not modified" in str(e):
            logger.info("Telegram edit skipped: message is not modified")
            return {"ok": True, "result": None}
        raise


def edit_message_text(
    bot_token: str,
    chat_id: str,
    message_id: int,
    text: str,
    reply_markup: Optional[dict] = None,
) -> Dict[str, Any]:
    url = f"https://api.telegram.org/bot{bot_token}/editMessageText"

    payload = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": _with_html(text),
        "parse_mode": PARSE_MODE,
        "disable_web_page_preview": True,
    }

    if reply_markup is not None:
        payload["reply_markup"] = reply_markup

    try:
        return _post_with_parse_mode(url, payload)
    except RuntimeError as e:
        if "message is not modified" in str(e):
            logger.info("Telegram edit skipped: message is not modified")
            return {"ok": True, "result": None}
        raise


def answer_callback_query(
    bot_token: str,
    callback_query_id: str,
    text: str = "",
) -> None:
    url = f"https://api.telegram.org/bot{bot_token}/answerCallbackQuery"

    try:
        _request_with_retries(
            "POST",
            url,
            json={"callback_query_id": callback_query_id, "text": text},
            retries=2,
            read_timeout=60,
        )
    except Exception as e:
        logger.warning("answerCallbackQuery failed: %s", e)


def get_updates(
    bot_token: str,
    offset: Optional[int] = None,
    timeout: int = 30,
) -> Dict[str, Any]:
    url = f"https://api.telegram.org/bot{bot_token}/getUpdates"

    params = {
        "timeout": timeout,
        "allowed_updates": json.dumps(["callback_query"]),
    }

    if offset is not None:
        params["offset"] = offset

    return _request_with_retries(
        "GET",
        url,
        params=params,
        read_timeout=timeout + 90,
    )