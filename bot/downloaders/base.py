"""Base protocol / result type for all downloaders."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass
class DownloadResult:
    success: bool
    exit_code: int
    command_line: str  # sanitised for display / DB storage
    error_message: str = ""


class Downloader(Protocol):
    async def run(self, url: str, task_dir: str) -> DownloadResult: ...
