"""URL extraction helpers."""

from __future__ import annotations

import re

_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)


def extract_urls(text: str) -> list[str]:
    """Return a deduplicated, order-preserving list of HTTP(S) URLs in *text*."""
    seen: set[str] = set()
    urls: list[str] = []
    for m in _URL_RE.finditer(text):
        url = m.group(0).rstrip(".,;:!?")
        if url not in seen:
            seen.add(url)
            urls.append(url)
    return urls
