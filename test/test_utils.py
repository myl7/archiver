"""Tests for bot.utils."""

from unittest.mock import AsyncMock, patch

import pytest

from bot.utils import compute_unique_url, resolve_url


def test_bilibili_strips_query_params():
    url = "https://www.bilibili.com/video/BV1xx411c7XW?spm_id_from=333.999&vd_source=abc123"
    assert compute_unique_url(url) == "https://www.bilibili.com/video/BV1xx411c7XW"


def test_bilibili_strips_fragment():
    url = "https://www.bilibili.com/video/BV1xx411c7XW#reply"
    assert compute_unique_url(url) == "https://www.bilibili.com/video/BV1xx411c7XW"


def test_bilibili_mobile_strips_query():
    url = "https://m.bilibili.com/video/BV1xx411c7XW?from=seo"
    assert compute_unique_url(url) == "https://m.bilibili.com/video/BV1xx411c7XW"


def test_bilibili_b23tv_strips_query():
    url = "https://b23.tv/abcdef?share_medium=web"
    assert compute_unique_url(url) == "https://b23.tv/abcdef"


def test_bilibili_no_query_unchanged():
    url = "https://www.bilibili.com/video/BV1xx411c7XW"
    assert compute_unique_url(url) == url


def test_non_bilibili_keeps_query():
    url = "https://example.com/file.mp4?token=abc123"
    assert compute_unique_url(url) == url


def test_non_bilibili_plain_url():
    url = "https://example.com/page"
    assert compute_unique_url(url) == url


@pytest.mark.asyncio
async def test_resolve_url_follows_redirect():
    """Mock curl to simulate a redirect from b23.tv to bilibili.com."""
    mock_proc = AsyncMock()
    mock_proc.communicate.return_value = (
        b"https://www.bilibili.com/video/BV1xx411c7XW?spm=123",
        b"",
    )
    mock_proc.returncode = 0

    with patch("asyncio.create_subprocess_exec", return_value=mock_proc) as mock_exec:
        result = await resolve_url("https://b23.tv/abcdef")

    assert result == "https://www.bilibili.com/video/BV1xx411c7XW?spm=123"
    mock_exec.assert_called_once()


@pytest.mark.asyncio
async def test_resolve_url_returns_original_on_failure():
    """If curl fails, fall back to the original URL."""
    with patch("asyncio.create_subprocess_exec", side_effect=OSError("curl not found")):
        result = await resolve_url("https://b23.tv/abcdef")

    assert result == "https://b23.tv/abcdef"


@pytest.mark.asyncio
async def test_resolve_url_returns_original_on_empty_output():
    """If curl returns empty stdout, fall back to the original URL."""
    mock_proc = AsyncMock()
    mock_proc.communicate.return_value = (b"", b"")
    mock_proc.returncode = 1

    with patch("asyncio.create_subprocess_exec", return_value=mock_proc):
        result = await resolve_url("https://b23.tv/abcdef")

    assert result == "https://b23.tv/abcdef"
