# tg-url-archiver

A Telegram bot that archives URLs from messages: downloads Bilibili videos via BBDown and any other URL via curl, with parallel workers and real-time status updates.

## Features

- Send a message with URLs and the bot automatically queues and downloads them
- Bilibili links (bilibili.com, b23.tv) use BBDown; all other URLs fall back to curl
- Multiple URLs in one message: pick the first or download all (with confirmation)
- Real-time status updates in a single message: waiting -> downloading -> finished/failed
- Automatic retry on failure (up to 3 times); marks failed after max retries
- Parallel downloads with configurable worker count; new tasks respond immediately
- Per-task isolated download directory
- Single-user access control: only the configured user can interact with the bot
- Management commands: list tasks, view details, cancel, retry

## Get Started

**Prerequisites**

- Python 3.14+
- [uv](https://github.com/astral-sh/uv)
- [BBDown](https://github.com/nilaoda/BBDown) (for Bilibili downloads)
- curl (usually pre-installed)
- ffmpeg (required by BBDown for video merging)

**Install dependencies**

```bash
uv sync
```

**Configure**

Copy the example env file and fill in required values:

```bash
cp .env.example .env
```

At minimum, set `BOT_TOKEN` and `ALLOWED_USER_ID`. See the Config section for all options.

**Run**

```bash
uv run python -m bot.app
```

## Usage

**Sending URLs**

Send any message containing URLs:

- 0 URLs: bot replies with an error prompt
- 1 URL: task is created immediately
- 2+ URLs: bot shows buttons to cancel, take only the first, or download all (all requires confirmation)

**Task status**

Each task gets its own status message that is edited in place:

| Status | Meaning |
|--------|---------|
| `waiting (retry 0/3)` | Queued, waiting for a worker |
| `downloading (retry 1/3)` | Download in progress |
| `finished` | Download complete |
| `failed (retry 3/3)` | Download failed after max retries |
| `cancelled` | Cancelled by user |

**Commands**

| Command | Description |
|---------|-------------|
| `/help` | Show help |
| `/list` | Paginated task list (inline navigation) |
| `/get <id>` | Show details for a specific task |
| `/cancel <id>` | Cancel a waiting or downloading task |
| `/retry <id>` | Retry a failed task (resets retry count) |

## Config

All config is read from environment variables or a `.env` file. Environment variables take precedence.

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `BOT_TOKEN` | Yes | (required) | Telegram Bot API token |
| `ALLOWED_USER_ID` | Yes | (required) | Telegram user ID allowed to use the bot |
| `DATABASE_URL` | No | `sqlite:///./data/app.db` | SQLite DSN |
| `DOWNLOAD_ROOT` | No | `./downloads` | Root directory for downloaded files |
| `WORKER_COUNT` | No | `4` | Number of parallel download workers |
| `MAX_RETRY` | No | `3` | Max retry attempts per task before marking failed |
| `BB_DOWN_BIN` | No | `BBDown` | Path to the BBDown executable |
| `CURL_BIN` | No | `curl` | Path to the curl executable |
| `LOG_LEVEL` | No | `INFO` | Log level (`DEBUG`, `INFO`, `WARNING`, etc.) |
| `BBDOWN_COOKIE` | No | -- | Cookie for BBDown (for member-only Bilibili content) |
| `CURL_USER_AGENT` | No | -- | User-Agent header for curl downloads |
| `TASK_TIMEOUT_SECONDS` | No | -- | Per-task timeout in seconds (no timeout if unset) |

## Download Directory Layout

Each task gets an isolated directory under `DOWNLOAD_ROOT`:

```
downloads/
└── 20240101-42/        # YYYYMMDD-{task_id}
    ├── video.mp4       # Downloaded file(s)
    ├── meta.json       # Task metadata (optional)
    ├── stdout.log      # Downloader stdout (optional)
    └── stderr.log      # Downloader stderr (optional)
```

## Downloader Routing

| Domain | Downloader |
|--------|-----------|
| `bilibili.com`, `www.bilibili.com`, `m.bilibili.com`, `b23.tv` | BBDown |
| Everything else | curl |

## License

Copyright (C) 2026 Yulong Ming <i@myl.moe>.

Apache License, Version 2.0.
