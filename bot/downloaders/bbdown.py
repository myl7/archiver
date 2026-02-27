"""BBDown downloader for Bilibili videos."""

from __future__ import annotations

import asyncio
import logging

from bot.config import settings
from bot.downloaders.base import DownloadResult

logger = logging.getLogger(__name__)


async def run(url: str, task_dir: str) -> DownloadResult:
    """Execute BBDown to download a Bilibili video."""
    cmd: list[str] = [settings.bb_down_bin, url, "--work-dir", task_dir]
    if settings.bbdown_cookie:
        cmd.extend(["-c", settings.bbdown_cookie])

    # Build a sanitised command string (hide cookie value).
    sanitised = [settings.bb_down_bin, url, "--work-dir", task_dir]
    if settings.bbdown_cookie:
        sanitised.extend(["-c", "***"])
    cmd_str = " ".join(sanitised)

    logger.info("BBDown command: %s", cmd_str)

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
        logger.error("BBDown failed (exit %d): %s", exit_code, err_msg)
        return DownloadResult(
            success=False,
            exit_code=exit_code,
            command_line=cmd_str,
            error_message=err_msg,
        )

    return DownloadResult(success=True, exit_code=0, command_line=cmd_str)
