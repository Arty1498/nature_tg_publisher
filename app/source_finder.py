import json
from typing import Any, Dict, Optional

from openai import OpenAI

from app.logger import logger

SOURCE_SCHEMA = {
    "type": "object",
    "properties": {
        "best_url": {"type": "string"},
        "title": {"type": "string"},
        "source_type": {
            "type": "string",
            "enum": ["official", "primary_media", "reputable_media", "weak", "not_found"],
        },
        "confidence": {"type": "number"},
        "reason": {"type": "string"},
        "telegram_source_line": {"type": "string"},
    },
    "required": [
        "best_url",
        "title",
        "source_type",
        "confidence",
        "reason",
        "telegram_source_line",
    ],
    "additionalProperties": False,
}


def find_best_source(
    post_text: str,
    api_key: str,
    model: str,
    min_confidence: float = 0.6,
) -> Optional[Dict[str, Any]]:
    client = OpenAI(api_key=api_key)

    prompt = f"""
Ты ищешь ОДНУ лучшую ссылку-источник для Telegram-поста.

Пост:
{post_text}

Задача:
1. Найди источник, который лучше всего подтверждает главный факт поста.
2. Приоритет:
   - official / company blog / docs / GitHub / arXiv / paper
   - original / primary media source
   - reputable media
   - avoid low-quality aggregators and random SEO blogs when possible
3. Не выбирай ссылку просто потому, что она похожа по теме.
4. Если факт спорный или плохо подтверждается, поставь confidence ниже 0.6.
5. Верни telegram_source_line в формате:
   🔗 Источник: URL
"""

    logger.info("Searching best source link via web search")

    response = client.responses.create(
        model=model,
        reasoning={"effort": "low"},
        tools=[{"type": "web_search"}],
        tool_choice="required",
        include=["web_search_call.action.sources"],
        input=prompt,
        text={
            "format": {
                "type": "json_schema",
                "name": "best_source",
                "strict": True,
                "schema": SOURCE_SCHEMA,
            }
        },
    )

    result = json.loads(response.output_text)

    confidence = float(result.get("confidence", 0))
    source_type = result.get("source_type", "not_found")
    best_url = (result.get("best_url") or "").strip()

    if source_type == "not_found" or not best_url:
        logger.info("Source not found for post")
        return None

    if confidence < min_confidence:
        logger.info(
            "Source rejected: confidence=%s < %s | type=%s | url=%s",
            confidence,
            min_confidence,
            source_type,
            best_url,
        )
        return None

    logger.info(
        "Source found: %s | type=%s | confidence=%s",
        best_url,
        source_type,
        confidence,
    )
    return result
