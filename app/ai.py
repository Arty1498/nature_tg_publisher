import base64
import os
import re
import time
from typing import Optional

from openai import OpenAI

from app.formatting import normalize_telegram_html
from app.logger import logger

IMAGE_RETRIES = 3
IMAGE_RETRY_DELAY_SEC = 20


SYSTEM_PROMPT = """
Ты редактор русскоязычного Telegram-канала о природе, животных, географии и науке.

Тебе дан caption из Instagram-поста на английском.

Задача:
1. Не переводить дословно — адаптировать коротко и живо.
2. Сохранить смысл и факты из оригинала, без выдумок.
3. Если caption рекламный, пустой или бесполезный — верни только SKIP.
4. Не добавляй ссылки, не упоминай National Geographic, Instagram и исходный аккаунт.
5. Не пиши, что это перевод или пересказ.

Формат (HTML для Telegram):
- Ровно 1–2 коротких абзаца обычным текстом (без отдельного заголовка и без блоков «факт»).
- Максимум 450 символов
"""


def make_safe_filename(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9_-]+", "_", value)
    return value.strip("_")[:80]


def adapt_caption_to_russian(
    caption: str,
    api_key: str,
    model: str,
) -> Optional[str]:
    client = OpenAI(api_key=api_key)

    user_prompt = f"""
Оригинальный caption:

{caption}

Сделай короткий русскоязычный пост: 1–2 абзаца, до 450 символов.
"""

    logger.info("Generating Russian post text")

    response = client.responses.create(
        model=model,
        instructions=SYSTEM_PROMPT,
        input=user_prompt,
    )

    text = response.output_text.strip()

    if text.upper() == "SKIP":
        return None

    return normalize_telegram_html(text)


def build_image_prompt(instagram_caption: str) -> str:
    caption = (instagram_caption or "").strip()
    return (
        f"Сгенерируй фото к этому описанию:\n\n{caption}\n"
    )


def generate_image(
    prompt: str,
    output_dir: str,
    external_id: str,
    api_key: str,
    model: str,
    size: str,
    quality: str,
) -> str:
    os.makedirs(output_dir, exist_ok=True)

    client = OpenAI(
        api_key=api_key,
        timeout=300.0,
        max_retries=0,
    )

    last_error = None

    for attempt in range(1, IMAGE_RETRIES + 1):
        try:
            logger.info(
                "Generating image for post %s | attempt %s/%s",
                external_id,
                attempt,
                IMAGE_RETRIES,
            )

            result = client.images.generate(
                model=model,
                prompt=prompt,
                size=size,
                quality=quality,
            )

            image_base64 = result.data[0].b64_json

            filename = make_safe_filename(external_id) + ".png"
            image_path = os.path.join(output_dir, filename)

            with open(image_path, "wb") as f:
                f.write(base64.b64decode(image_base64))

            logger.info("Image saved: %s", image_path)
            return image_path

        except Exception as e:
            last_error = e
            logger.warning(
                "Image generation failed for post %s | attempt %s/%s | error=%s",
                external_id,
                attempt,
                IMAGE_RETRIES,
                e,
            )
            if attempt < IMAGE_RETRIES:
                time.sleep(IMAGE_RETRY_DELAY_SEC * attempt)

    raise RuntimeError(
        f"Image generation failed after retries for post {external_id}: {last_error}"
    )