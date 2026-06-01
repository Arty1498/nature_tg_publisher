# National Geographic RU — TG Publisher

Автоматизация канала [@national_geographic_ruu](https://t.me/national_geographic_ruu): свежие посты с Instagram [@natgeo](https://instagram.com/natgeo), русский текст, модерация, публикация по расписанию.

## Как это работает

1. **21:00** — забирает посты Nat Geo за 24 часа (Meta Graph API).
2. OpenAI — короткий русский текст (1–2 абзаца).
3. **Медиа с Instagram**: первый слайд карусели (фото или видео) или **полное видео** для Reels/VIDEO.
4. В **админ-чат** — превью с кнопками «ОК» / «Отклонить».
5. В канал — топ-3 одобренных по лайкам в **08:30, 12:45, 18:15**.

## Быстрый старт

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# заполните .env
python -m app.cli run
```

## Настройка Telegram

1. Бот через [@BotFather](https://t.me/BotFather) → `TELEGRAM_BOT_TOKEN`.
2. Бот — **админ** канала [@national_geographic_ruu](https://t.me/national_geographic_ruu) с правом публикации.
3. `TELEGRAM_CHANNEL_ID=@national_geographic_ruu`
4. `TELEGRAM_ADMIN_CHAT_ID` — ваш чат для модерации.

## Медиа

| Тип в Instagram | Что публикуется в Telegram |
|-----------------|----------------------------|
| Фото | Оригинальное фото |
| Видео / Reels | Полное видео (`sendVideo`) |
| Карусель | **Только первый** слайд (фото или видео целиком) |

По умолчанию `USE_AI_IMAGES=false` — медиа с IG, не генерация.

## Ограничения

- Посты без caption пропускаются.
- Видео > 50 МБ Telegram может не принять.
- Карусель: остальные слайды не публикуются.
- Meta API token с **вашего** business-аккаунта (business discovery).

## Переменные

| Переменная | По умолчанию |
|------------|--------------|
| `TELEGRAM_CHANNEL_ID` | `@national_geographic_ruu` в `.env.example` |
| `SOURCE_INSTAGRAM_USERNAME` | `natgeo` |
| `USE_AI_IMAGES` | `false` |
| `REQUIRE_IG_MEDIA` | `true` |
