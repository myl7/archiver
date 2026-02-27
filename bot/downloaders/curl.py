"""curl fallback downloader."""

from __future__ import annotations

import asyncio
import logging
import re
from pathlib import PurePosixPath
from urllib.parse import urlparse

from bot.config import settings
from bot.downloaders.base import DownloadResult

logger = logging.getLogger(__name__)

_UNSAFE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_MAX_FILENAME_LEN = 128


def _safe_filename(url: str) -> str:
    """Derive a safe filename from the URL path, or fall back to ``download.bin``."""
    parsed = urlparse(url)
    basename = PurePosixPath(parsed.path).name if parsed.path else ""
    basename = _UNSAFE_CHARS.sub("_", basename)
    basename = basename.lstrip(".").replace("..", "")
    if not basename:
        basename = "download.bin"
    return basename[:_MAX_FILENAME_LEN]


async def run(url: str, task_dir: str) -> DownloadResult:
    """Execute curl to download a URL."""
    filename = _safe_filename(url)
    output_path = f"{task_dir}/{filename}"

    cmd: list[str] = [
        settings.curl_bin,
        "--fail",
        "--location",
        "--connect-timeout",
        "30",
        "--max-time",
        str(settings.task_timeout_seconds),
        "--output",
        output_path,
    ]
    if settings.curl_user_agent:
        cmd.extend(["--user-agent", settings.curl_user_agent])
    cmd.append(url)

    # Sanitised (no secrets in curl command usually, but keep pattern consistent).
    cmd_str = " ".join(cmd)
    logger.info("curl command: %s", cmd_str)

    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=task_dir,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    exit_code = proc.returncode or 0

    if exit_code != 0:
        err_msg = stderr.decode(errors="replace").strip()[-500:]
        logger.error("curl failed (exit %d): %s", exit_code, err_msg)
        return DownloadResult(
            success=False,
            exit_code=exit_code,
            command_line=cmd_str,
            error_message=err_msg,
        )

    return DownloadResult(success=True, exit_code=0, command_line=cmd_str)
