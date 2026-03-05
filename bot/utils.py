"""URL extraction helpers."""

from __future__ import annotations

import asyncio
import logging
import re
from urllib.parse import urlparse, urlunparse

from bot.config import settings

logger = logging.getLogger(__name__)

_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)

BILIBILI_HOSTS = frozenset({
    "bilibili.com",
    "www.bilibili.com",
    "m.bilibili.com",
    "b23.tv",
})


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


def compute_unique_url(url: str) -> str:
    """Derive a dedup key from *url*.

    For bilibili URLs, strip query parameters and fragment.
    For others, return the URL as-is.
    """
    try:
        parsed = urlparse(url)
        host = parsed.hostname or ""
    except Exception:
        return url
    if host in BILIBILI_HOSTS:
        return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))
    return url


async def resolve_url(url: str) -> str:
    """Follow redirects via curl HEAD and return the final URL."""
    try:
        proc = await asyncio.create_subprocess_exec(
            settings.curl_bin,
            "-sIL",
            "-o",
            "/dev/null",
            "-w",
            "%{url_effective}",
            "--connect-timeout",
            "10",
            "--max-time",
            "15",
            url,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await proc.communicate()
        resolved = stdout.decode().strip()
        if resolved and resolved != url:
            logger.info("Resolved %s -> %s", url, resolved)
        return resolved if resolved else url
    except Exception:
        logger.warning("Failed to resolve URL: %s", url, exc_info=True)
        return url
