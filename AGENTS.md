# Repository Guidelines

## Project Structure & Module Organization
`main.go` is the single entrypoint. Core logic lives in `internal/`, split by concern: `config` (env loading), `db` (GORM init), `task` (model), `queue` (in-memory workers), `controller` (task lifecycle), `download` (strategies such as `http_strategy.go`), and `tgbot` (Telegram frontend + notifier). Product specs reside in `docs/ai/`. There are currently no dedicated test or scripts directories; place new packages beside existing peers inside `internal/`.

## Build, Test, and Development Commands
- `go mod tidy` – syncs module dependencies after adding imports.
- `go build ./...` – compiles every package; run after structural changes.
- `go run .` – launches the Telegram bot, worker pool, and queue in one process.
- `go test ./...` – placeholder until tests exist; add once test files are created.

## Coding Style & Naming Conventions
Use Go 1.25 toolchain with `gofmt -w .` before committing. Keep packages focused; each directory under `internal/` should expose a small API (e.g., `config.Load`, `controller.Controller`). Favor descriptive type names (`HTTPStrategy`, `Controller`). New configuration keys should follow the `ARCHIVER_*` environment variable pattern and be documented in `config.Config`. Log via the standard `log` package; no external logging frameworks.

## Testing Guidelines
Unit tests should live next to their packages as `*_test.go` files using Go’s `testing` package. Name tests `TestThingDoesAction`. When a package relies on external commands (e.g., the curl-based downloader), isolate OS interactions behind interfaces so they can be mocked. Target at least the core controller, queue, and strategy routing when tests are introduced. Run `go test ./...` before opening a PR.

## Commit & Pull Request Guidelines
Commits should be scoped and descriptive (e.g., `controller: handle notifier errors`). Reference issue numbers when applicable. Pull requests must explain the change, mention configuration or schema updates, and include testing evidence (`go build`, `go test`). If the bot behavior changes, describe expected Telegram interactions and note any new environment variables.

## Security & Configuration Tips
Never hard-code secrets; all sensitive values come from env vars: `ARCHIVER_DB_DSN`, `ARCHIVER_TG_TOKEN`, `ARCHIVER_TG_ALLOWED_USER_IDS`, etc. Treat an empty allow-list as locked down. Ensure curl downloads writing to `ARCHIVER_DOWNLOAD_DIR` respect filesystem permissions and do not overwrite unrelated files without confirmation.
