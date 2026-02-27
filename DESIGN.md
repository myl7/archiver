# Telegram URL Archiver 设计文档

## 1. 目标与范围

### 1.1 项目目标

构建一个 Python Telegram Bot，服务于**特定单个用户**（或白名单中的单用户），接收文本消息中的 URL，按规则选择下载工具执行下载，并可查询/管理下载任务。

### 1.2 明确需求（来自产品描述）

- Bot 只接受指定用户会话。
- 用户发送文本 `msg`，其中包含 `0..N` 个 URL：
    - 0 个 URL：返回错误提示。
    - 1 个 URL：直接进入任务创建与下载流程。
    - 多个 URL：先让用户选操作按钮：
        - 取消
        - 选择第一个
        - 下载全部（需二次确认）
- 对每个 URL 做模式匹配选择下载器：
    - `bilibili.com` / `b23.tv` -> `BBDown`
    - 其他 -> `curl`（兜底）
- 不允许自己写 Python HTTP 下载逻辑（必须调用外部下载工具）。
- 任务创建时：
    - 先写数据库
    - 先回复用户
    - 初始状态为 `waiting`
- 真正开始下载后：
    - 更新同一条消息的状态为 `downloading`（编辑消息，不新发）
- 下载完成后：
    - 更新同一条消息状态为 `finished`
- 每个下载任务对应一个独立目录。
- 下载期间要支持新任务进入并立即响应（异步、非阻塞）。
- 可多 worker 并行/多进程下载。
- 失败重试：
    - 记录重试次数
    - 失败后回到 `waiting` 并继续重试（不引入 `retrying` 状态）
    - 超过 3 次后状态 `failed` 并停止
- 管理指令：
    - `/get [id]` 获取任务详情
    - `/list` 分页展示任务，翻页在同一消息内进行
    - `/cancel` 取消 `waiting/downloading` 下载任务
    - `/retry <id>` 重启指定 failed 下载任务并重置 retry 次数
    - `/help` 或未知指令显示帮助
- 配置来自环境变量，支持 `.env`（dotenv）。

### 1.3 非目标

- 不做 Web 管理后台。
- 不做多租户用户系统（默认单用户授权）。
- 不做自研下载器。

---

## 2. 技术栈建议

- Python 3.14+
- 依赖与虚拟环境管理：`uv`
- Telegram SDK：`python-telegram-bot`（v21+，async）
- 数据库：`SQLite`（本项目指定使用 SQLite）
- ORM：`SQLModel`（统一使用）
- 任务队列：
    - MVP：`asyncio.Queue`（内存队列）+ 多个异步 worker
- 配置：`pydantic-settings` + `python-dotenv`

---

## 3. 总体架构

```
Telegram Update
   -> Update Router
      -> Access Control (allowed user)
      -> Message Parser (extract URLs)
      -> Interaction FSM (buttons/confirm)
      -> Task Service (create tasks in DB, send/edit tg message)
      -> Dispatch Queue

Worker Manager (N async workers)
   -> Downloader Router
      -> BBDown runner OR curl runner
   -> status callback
      -> DB update
      -> Telegram message edit
```

### 3.1 核心模块

- `bot/app.py`：启动入口。
- `bot/config.py`：环境变量与 dotenv 加载。
- `bot/handlers/messages.py`：普通文本 + URL 处理。
- `bot/handlers/commands.py`：`/help` `/list` `/get` `/retry` `/cancel`。
- `bot/handlers/callbacks.py`：Inline Keyboard 回调。
- `bot/services/task_service.py`：任务创建、状态变更、查询。
- `bot/services/dispatcher.py`：任务入队与调度。
- `bot/workers/worker.py`：执行下载子进程，回写状态。
- `bot/downloaders/router.py`：URL -> 下载器。
- `bot/downloaders/bbdown.py`：BBDown 命令构建与执行。
- `bot/downloaders/curl.py`：curl 命令构建与执行。
- `bot/db/models.py`：数据模型。

---

## 4. 配置设计（ENV + dotenv）

建议 `.env` 字段：

- `BOT_TOKEN`：Telegram Bot Token
- `ALLOWED_USER_ID`：允许交互的 Telegram user id
- `DATABASE_URL`：固定为 SQLite DSN，默认 `sqlite:///./data/app.db`
- `DOWNLOAD_ROOT`：下载根目录，如 `./downloads`
- `WORKER_COUNT`：并行 worker 数，如 `4`
- `MAX_RETRY`：最大重试次数，固定要求建议默认 `3`
- `BB_DOWN_BIN`：`BBDown` 可执行程序路径（如 `BBDown`）
- `CURL_BIN`：`curl` 可执行程序路径（如 `curl`）
- `LOG_LEVEL`：`INFO/DEBUG`
- `BBDOWN_COOKIE`（可选）：BBDown 会员资源 cookie
- `CURL_USER_AGENT`（可选）
- `TASK_TIMEOUT_SECONDS`（可选）

配置加载顺序：环境变量 > `.env` 默认值。

---

## 5. 数据库模型设计

### 5.1 `download_tasks`

建议字段：

- `id` (PK, int, auto increment)
- `chat_id` (bigint)
- `user_id` (bigint)
- `source_message_id` (int, 用户原消息)
- `status_message_id` (int, bot 用于状态更新的消息)
- `source_text` (text, 原始 msg)
- `url` (text)
- `url_domain` (varchar)
- `downloader` (enum: `bbdown` / `curl`)
- `status` (enum: `waiting` / `downloading` / `finished` / `failed` / `cancelled`)
- `retry_count` (int, default 0)
- `max_retry` (int, default 3)
- `task_dir` (text, 任务目录绝对或相对路径)
- `command_line` (text, 脱敏后的实际命令)
- `last_error` (text)
- `created_at` / `updated_at` / `started_at` / `finished_at`

索引建议：

- `(status, created_at)` 用于队列扫描
- `(chat_id, id desc)` 用于 `/list`

### 5.2 `task_events`（可选但推荐）

记录状态变更审计：

- `id`, `task_id`, `from_status`, `to_status`, `reason`, `created_at`

---

## 6. 状态机设计

### 6.1 任务状态

- `waiting`：已入库、已回复用户，等待 worker 抢占
- `downloading`：下载中
- `finished`：成功
- `failed`：超过最大重试次数
- `cancelled`：用户主动取消（支持取消 `waiting/downloading` 任务）

### 6.2 转换规则

- 新任务：`waiting`
- worker 开始：`waiting -> downloading`
- 下载成功：`downloading -> finished`
- 下载失败：
    - 若 `retry_count < max_retry`：`downloading -> waiting`，`retry_count += 1`，再入队
    - 否则：`downloading -> failed`
- 用户取消：
    - `waiting -> cancelled`
    - `downloading -> cancelled`（需要同时终止底层下载进程）

### 6.3 重试次数展示规则

- 不引入 `retrying` 状态。
- 状态文案统一带重试计数，例如：
    - `waiting (retry 1/3)`
    - `downloading (retry 2/3)`
    - `failed (retry 3/3)`
- `retry_count=0` 时可显示 `retry 0/3` 或省略，建议统一显示便于排障。

### 6.4 消息更新约束

- 状态变化必须编辑 `status_message_id` 对应消息，不新发状态消息。
- 编辑失败（消息过旧/权限问题）时记录日志，不影响任务状态机推进。

---

## 7. 消息交互流程

### 7.1 文本消息 URL 提取

- 使用稳健正则提取 `http://` / `https://` URL。
- 解析后数量分支：

1. `0` 个 URL -> 返回：未检测到 URL，请重新发送。
2. `1` 个 URL -> 直接创建任务。
3. `>=2` 个 URL -> 发送按钮：
    - 取消
    - 选择第一个
    - 下载全部

### 7.2 多 URL 的“下载全部”二次确认

- 点击“下载全部”后，进入确认提示：
    - 确认下载全部
    - 返回上一步
- 确认后批量创建任务。

### 7.3 批量任务回复策略

- 每个 URL 对应一个任务与一个状态消息（便于单任务跟踪）。
- 批量场景可先发简短汇总，再逐条发任务状态消息（状态初始 `waiting`）。

---

## 8. 下载器路由与命令策略

### 8.1 路由规则

- 若 URL host 命中：
    - `bilibili.com`
    - `www.bilibili.com`
    - `m.bilibili.com`
    - `b23.tv`
      -> 下载器：`BBDown`
- 否则：`curl`

### 8.2 BBDown 命令（示例）

建议命令形态（按需加参数）：

- `BBDown <url> --work-dir <task_dir>`
- 可选：`-c <cookie>`（来自 env）

注意事项：

- 依赖外部 `ffmpeg/mp4box`（由 BBDown 自身能力决定，文档中提示环境准备）。
- 通过 `subprocess` 传参列表执行，禁止拼接字符串 shell 执行。

### 8.3 curl 兜底命令（示例）

建议参数（兼顾失败退出与重试友好）：

- `curl --fail --location --output <task_dir>/<safe_filename> <url>`
- 可加：`--connect-timeout <sec>`、`--max-time <sec>`

说明：

- `--fail` 可使 HTTP 4xx/5xx 返回非零退出码（便于统一失败逻辑）。
- `--location` 跟随重定向。
- `<safe_filename>` 由 URL 推断（优先路径 basename，缺失则回退 `download.bin`），并做文件名清洗：
    - 去除路径分隔符与控制字符
    - 限制长度（如 128）
    - 过滤 `..`、前导点、保留系统关键名
    - 空结果回退 `download.bin`

### 8.4 安全执行原则

- 一律 `subprocess.run([...], shell=False, cwd=task_dir, ...)`。
- 禁止将用户原文直接拼到 shell 字符串。
- URL 做基础校验（scheme + host）。
- 日志脱敏（cookie/token 不落盘明文）。

---

## 9. 任务目录规范

### 9.1 目录命名

每个任务独立目录：

- `<DOWNLOAD_ROOT>/<YYYYMMDD>-<task_id>/`

### 9.2 目录内容建议

- 下载文件主体
- `meta.json`（可选，记录 url/downloader/时间）
- `stdout.log` / `stderr.log`（可选）

---

## 10. 并发与 worker 设计

### 10.1 要求

- 下载是耗时任务，不能阻塞 Bot update 线程。
- 允许新任务随时进入并立即响应。

### 10.2 方案（MVP）

- 运行形态：单进程、单实例。
- 主进程：处理 Telegram updates。
- Worker 管理（简单方案）：
    - 使用单个 `asyncio.Queue` 作为内存任务队列
    - 启动 `WORKER_COUNT` 个异步 worker（`asyncio.create_task`）
    - 每个 worker 从队列 `get()` 任务，处理后 `task_done()`
- 每个 worker：
    1. 抢任务（状态 `waiting`）
    2. 原子更新为 `downloading`
    3. 执行下载命令
    4. 根据退出码更新状态并触发消息编辑

补充：

- 队列仅做运行时调度，任务真值仍在 SQLite（进程重启后可从 `waiting` 任务重建队列）。
- 保持实现简单，不引入 Redis/Celery/RQ。

### 10.3 抢占与幂等

- 抢任务需“先更新后执行”，防止多 worker 重复消费。
- 推荐 SQL 条件更新（带状态条件）实现轻量锁。

---

## 11. 指令设计

### 11.1 `/help` 与未知命令

显示：

- 发送文本附 URL 的基本用法
- `/list` `/get <id>` `/retry` `/cancel` 用法

### 11.2 `/get [id]`

返回任务详情：

- id/status/retry/downloader/url/task_dir/时间戳/last_error

### 11.3 `/list`（分页，单消息翻页）

- 默认按 `id desc`
- 每页如 10 条
- 通过 inline keyboard：`上一页` `下一页`
- 翻页使用 `edit_message_text` 更新同一条消息

### 11.4 `/retry`

建议行为：

- 必须使用 `/retry <id>`，仅重试指定任务
- 仅允许目标任务当前为 `failed`
- 执行后将其 `status=waiting`, `retry_count=0`, `last_error=NULL` 并重新入队

### 11.5 `/cancel`

建议行为：

- `/cancel <id>`：取消指定任务，允许状态为 `waiting/downloading`
- 若任务为 `waiting`：直接更新为 `cancelled`
- 若任务为 `downloading`：执行软取消（先尝试终止对应子进程，再更新为 `cancelled`）
- 对 `finished/failed/cancelled` 返回“不可取消”提示
- 取消为 best-effort：若进程终止失败，记录日志并提示“已标记取消，后台可能仍在收尾”

---

## 12. 错误处理与可观测性

- 外部命令失败：保存退出码与 stderr 摘要到 `last_error`。
- Telegram API 失败（消息编辑失败）：重试有限次数并记录日志。
- 关键日志字段：`task_id`, `status`, `downloader`, `retry_count`, `exit_code`。
- 结构化日志（JSON）优先。

---

## 13. 权限与安全

- 仅允许 `ALLOWED_USER_ID` 交互，其余用户统一拒绝。
- 不执行任意用户命令；仅执行内部构造的 `BBDown/curl` 参数列表。
- 对 URL 做协议白名单（`http/https`）。
- 不把敏感 env（cookie/token）回显给用户。

---

## 14. 关键时序（单 URL）

1. 用户发送含 1 个 URL 的消息
2. Bot 验证用户权限并提取 URL
3. DB 新建任务（`waiting`）
4. Bot 回复任务状态消息（记录 `status_message_id`）
5. Worker 抢到任务，状态 -> `downloading`，编辑原状态消息
6. 执行下载命令（BBDown 或 curl）
7. 成功：状态 -> `finished`，编辑原状态消息
8. 失败：`retry_count += 1`，若未超限则回到 `waiting`（消息中显示 retry 次数）；超限则 `failed`

---

## 15. MVP 里程碑

### M1（最小可用）

- 单用户鉴权
- 文本 URL 提取
- 单 URL 任务创建
- BBDown/curl 路由与下载
- 状态消息更新（waiting/downloading/finished/failed）
- `/help` `/get` `/list` `/cancel`

### M2（增强）

- 多 URL 交互按钮 + 下载全部二次确认
- 多 worker 并行
- `/retry <id>`
- 更完整日志与错误展示

### M3（工程化）

- SQLModel 迁移策略完善（可选 Alembic）
- 可观测性（metrics）

---

## 16. 实现注意事项清单

- 不写 Python HTTP 下载代码。
- 下载前先入库并回复 `waiting`。
- 状态更新尽量只编辑同一条消息。
- 失败最多重试 3 次，超过即 `failed`。
- 并发下载不阻塞新请求处理。
- 每任务独立目录。
- 配置必须 env + dotenv。

---

## 17. 可直接采用的默认约定

- 默认分页大小：10
- 最大重试：3
- worker 数：4
- 任务目录：`./downloads/<task_id>/`
- 任务状态文案：
    - `waiting`: 等待下载
    - `downloading`: 下载中
    - `finished`: 下载完成
    - `cancelled`: 已取消
    - `failed`: 下载失败（已达最大重试次数）

状态文案建议统一附带重试信息：`<status> (retry x/3)`。

以上约定可在实现阶段配置化。
