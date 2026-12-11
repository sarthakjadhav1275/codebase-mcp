"""Small helpers with no dependencies on the rest of the package."""

import re

_SLUG_SEPARATOR = re.compile(r"[^a-z0-9]+")


def slugify(text: str) -> str:
    """Turn a title into a lowercase dash separated id."""
    cleaned = _SLUG_SEPARATOR.sub("-", text.strip().lower()).strip("-")
    return cleaned or "untitled"


def truncate(text: str, limit: int) -> str:
    """Cut text to a limit and add an ellipsis when it was longer."""
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "\u2026"


def parse_tags(raw: str) -> list[str]:
    """Split a comma separated tag string and drop empty values."""
    return [part.strip() for part in raw.split(",") if part.strip()]
