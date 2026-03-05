"""Route a URL to the appropriate downloader module."""

from __future__ import annotations

from urllib.parse import urlparse

from bot.db.models import DownloaderType
from bot.downloaders import bbdown, curl
from bot.downloaders.base import DownloadResult
from bot.utils import BILIBILI_HOSTS


def choose_downloader(url: str) -> DownloaderType:
    """Return the downloader type appropriate for *url*."""
    try:
        host = urlparse(url).hostname or ""
    except Exception:
        host = ""
    if host in BILIBILI_HOSTS:
        return DownloaderType.bbdown
    return DownloaderType.curl


async def execute(downloader: DownloaderType, url: str, task_dir: str) -> DownloadResult:
    """Dispatch a download to the correct runner."""
    if downloader is DownloaderType.bbdown:
        return await bbdown.run(url, task_dir)
    return await curl.run(url, task_dir)
