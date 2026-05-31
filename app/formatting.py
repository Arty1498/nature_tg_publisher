import re


_BOLD_PATTERNS = (
    (re.compile(r"\*\*(.+?)\*\*", re.DOTALL), r"<b>\1</b>"),
    (re.compile(r"__(.+?)__", re.DOTALL), r"<b>\1</b>"),
)


_ITALIC_PATTERNS = (
    (re.compile(r"\*(.+?)\*", re.DOTALL), r"<i>\1</i>"),
)


def normalize_telegram_html(text: str) -> str:
    """Convert markdown to HTML for Telegram parse_mode=HTML."""
    if not text:
        return text

    result = text
    for pattern, replacement in _BOLD_PATTERNS:
        result = pattern.sub(replacement, result)
    for pattern, replacement in _ITALIC_PATTERNS:
        result = pattern.sub(replacement, result)

    return result


def build_source_footer(url: str) -> str:
    from html import escape

    safe_url = escape(url.strip(), quote=True)
    return f'\n\n<a href="{safe_url}">🔗 Источник</a>'


def strip_html_tags(text: str) -> str:
    if not text:
        return text

    return re.sub(r"<[^>]+>", "", text)
