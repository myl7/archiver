# URL Redirect Resolution and Unique URL Design

## Problem

1. Users may send URLs with redirects (e.g. b23.tv short links). The bot should resolve redirects and use the final URL for downloading.
2. The bot needs a `unique_url` field to deduplicate downloads. For bilibili URLs, query params are stripped to derive the unique key.

## URL Processing Pipeline

```
extract_urls(text)
  -> resolve_url(raw_url)        # curl -sIL follows redirects, returns final URL
  -> compute_unique_url(url)     # bilibili: strip query params; others: as-is
  -> dedup check by unique_url   # query DB
  -> create task / skip / retry
```

## New Model Field

`DownloadTask.unique_url: str = ""` -- normalized URL used as dedup key.

The existing `url` field stores the resolved (final) download URL.

## Dedup Logic

Before creating a task, query for existing tasks matching `unique_url`:

| Existing task status  | Action                                                        |
|-----------------------|---------------------------------------------------------------|
| finished              | Skip. Reply "已下载 (任务 #N)"                                |
| waiting / downloading | Skip. Reply "任务 #N 正在进行中"                              |
| failed                | Update that task's `url` to new resolved URL, retry, enqueue  |
| cancelled / none      | Create new task                                               |

## resolve_url()

Location: `bot/utils.py`

Uses `curl -sIL -o /dev/null -w '%{url_effective}' --connect-timeout 10 --max-time 15 <url>` via asyncio subprocess. HEAD requests avoid downloading file bodies. Falls back to the original URL on any error.

## compute_unique_url()

Location: `bot/utils.py`

For bilibili hosts (`bilibili.com`, `www.bilibili.com`, `m.bilibili.com`, `b23.tv`): strip query params and fragment using `urlunparse`. For all other URLs: return as-is.

## BILIBILI_HOSTS

Moved from `bot/downloaders/router.py` to `bot/utils.py` so both the router and the unique URL logic can share it.

## Handler Changes

Both `bot/handlers/messages.py` and `bot/handlers/callbacks.py` call `resolve_url()` before `create_task()`. The resolved URL and computed `unique_url` are passed to `create_task()`.

## Routing

`choose_downloader()` uses the resolved `url`. Since b23.tv resolves to bilibili.com, routing still works correctly.

## Files Modified

- `bot/utils.py` -- add `BILIBILI_HOSTS`, `resolve_url()`, `compute_unique_url()`
- `bot/db/models.py` -- add `unique_url` field
- `bot/services/task_service.py` -- accept `unique_url`, add dedup query, add retry-failed logic
- `bot/handlers/messages.py` -- call `resolve_url()` before task creation
- `bot/handlers/callbacks.py` -- call `resolve_url()` before task creation
- `bot/downloaders/router.py` -- import `BILIBILI_HOSTS` from `bot.utils`
