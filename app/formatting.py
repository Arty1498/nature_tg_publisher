import re


_BOLD_PATTERNS = (
    (re.compile(r"\*\*(.+?)\*\*", re.DOTALL), r"<b>\1</b>"),
    (re.compile(r"__(.+?)__", re.DOTALL), r"<b>\1</b>"),
)


def normalize_telegram_html(text: str) -> str:
    """Convert markdown bold to HTML <b> tags for Telegram parse_mode=HTML."""
    if not text:
        return text

    result = text
    for pattern, replacement in _BOLD_PATTERNS:
        result = pattern.sub(replacement, result)

    return result


def strip_html_tags(text: str) -> str:
    if not text:
        return text

    return re.sub(r"<[^>]+>", "", text)
