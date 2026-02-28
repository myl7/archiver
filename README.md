# tg-url-archiver

一个 Telegram Bot，用于接收消息中的 URL 并自动下载归档。支持 Bilibili 视频（BBDown）和通用文件（curl），多任务并行，状态实时更新。

## 功能

- 发送含 URL 的消息，Bot 自动识别并下载
- Bilibili 链接自动使用 BBDown 下载，其他链接使用 curl
- 多任务并行下载，新任务立即响应，不阻塞
- 状态实时回显：等待 → 下载中 → 完成/失败
- 失败自动重试（最多 3 次），超限后标记失败
- 任务管理指令：查询、列表、取消、重试
- 单用户鉴权，只响应指定用户

## 快速开始

### 环境准备

- Python 3.14+
- [uv](https://github.com/astral-sh/uv)
- [BBDown](https://github.com/nilaoda/BBDown)（下载 Bilibili 视频）
- curl（通常系统自带）
- ffmpeg（BBDown 合并视频所需）

### 安装依赖

```bash
uv sync
```

### 配置

复制并编辑 `.env`：

```bash
cp .env.example .env
```

`.env` 配置项：

| 变量 | 必填 | 说明 | 默认值 |
|------|------|------|--------|
| `BOT_TOKEN` | 是 | Telegram Bot Token | — |
| `ALLOWED_USER_ID` | 是 | 允许使用的 Telegram 用户 ID | — |
| `DATABASE_URL` | 否 | SQLite DSN | `sqlite:///./data/app.db` |
| `DOWNLOAD_ROOT` | 否 | 下载根目录 | `./downloads` |
| `WORKER_COUNT` | 否 | 并行 worker 数 | `4` |
| `MAX_RETRY` | 否 | 最大重试次数 | `3` |
| `BB_DOWN_BIN` | 否 | BBDown 可执行路径 | `BBDown` |
| `CURL_BIN` | 否 | curl 可执行路径 | `curl` |
| `LOG_LEVEL` | 否 | 日志级别 | `INFO` |
| `BBDOWN_COOKIE` | 否 | BBDown 登录 cookie（用于会员资源） | — |
| `CURL_USER_AGENT` | 否 | curl User-Agent | — |
| `TASK_TIMEOUT_SECONDS` | 否 | 任务超时秒数 | — |

### 运行

```bash
uv run python -m bot.app
```

## 使用方法

### 发送 URL

直接发送含 URL 的消息：

- **0 个 URL**：提示未检测到 URL
- **1 个 URL**：直接创建下载任务
- **多个 URL**：弹出选择按钮（取消 / 仅第一个 / 全部下载）

### 任务状态

每个任务对应一条状态消息，状态自动更新（不新发消息）：

- `waiting (retry 0/3)` — 等待下载
- `downloading (retry 0/3)` — 下载中
- `finished` — 下载完成
- `failed (retry 3/3)` — 下载失败，已达最大重试次数
- `cancelled` — 已取消

### 管理指令

| 指令 | 说明 |
|------|------|
| `/help` | 显示帮助信息 |
| `/list` | 分页列出所有任务（支持翻页） |
| `/get <id>` | 查看指定任务详情 |
| `/cancel <id>` | 取消 waiting/downloading 状态的任务 |
| `/retry <id>` | 重试 failed 状态的任务（重置重试次数） |

## 下载目录结构

每个任务独立目录：

```
downloads/
└── 20240101-42/        # YYYYMMDD-{task_id}
    ├── video.mp4       # 下载的文件
    ├── meta.json       # 任务元数据（可选）
    ├── stdout.log      # 标准输出（可选）
    └── stderr.log      # 标准错误（可选）
```

## 下载器路由

| 域名 | 下载器 |
|------|--------|
| `bilibili.com` / `www.bilibili.com` / `m.bilibili.com` / `b23.tv` | BBDown |
| 其他 | curl |
