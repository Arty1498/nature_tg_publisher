import base64
import os
import re
import time
from typing import Optional

from openai import OpenAI

from app.formatting import normalize_telegram_html, strip_html_tags
from app.logger import logger

IMAGE_RETRIES = 3
IMAGE_RETRY_DELAY_SEC = 20


SYSTEM_PROMPT = """
Ты редактор русскоязычного Telegram-канала про AI.

Тебе дан caption из Instagram-поста на английском.

Задача:
1. Не переводить дословно.
2. Адаптировать текст под русскоязычную Telegram-аудиторию.
3. Сохранить смысл оригинала.
4. Сделать текст живым, коротким и виральным.
5. Не добавлять фактов, которых нет в оригинале.
6. Если caption слишком рекламный, пустой или не несёт ценности — верни только слово SKIP.
7. Не добавляй ссылку на источник.
8. Не упоминай название источника.
9. Не пиши, что это перевод, адаптация или пересказ.

Формат (HTML для Telegram, parse_mode=HTML):
- Интригующий заголовок с emoji: <b>🤯 Заголовок поста</b>
- 2–4 коротких абзаца обычным текстом
- В теле поста выдели курсивом ОДНУ самую важную фразу — ключевую цифру с контекстом
  (например <i>94% точности модели</i>, <i>$500 млн на Claude</i>, <i>2,3 млн лайков</i>)
  или главное словосочетание (например <i>полностью автономный агент</i>).
  Это должна быть одна мысль, которую читатель должен запомнить с первого взгляда.
  Не дублируй заголовок. Не выделяй больше одной такой фразы в теле.
- Блок важности: <b>Почему это важно:</b> и далее обычный текст
- максимум 900 символов
- ТОЛЬКО тег <b>...</b> для жирного. НЕ используй **, __, markdown
- ТОЛЬКО тег <i>...</i> для курсива. НЕ используй другое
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

Сделай русскоязычный Telegram-пост.

Не добавляй источник, ссылку на оригинал или название исходного аккаунта.
Выдели одну ключевую фразу или цифру в теле поста через <i>...</i>.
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


def build_image_prompt(ru_text: str) -> str:
    plain_text = strip_html_tags(normalize_telegram_html(ru_text))
    return (
        "Сгенерируй минималистичную, немного провокационную и зазывающую картинку, "
        "которую сделал designer (а не AI), для описания:\n\n"
        f"{plain_text}\n\n"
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