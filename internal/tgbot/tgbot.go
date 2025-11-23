package tgbot

import (
	"context"
	"fmt"
	"log"
	"regexp"
	"strconv"
	"strings"

	"github.com/go-telegram/bot"
	"github.com/go-telegram/bot/models"
	"github.com/myl7/archiver/internal/config"
	"github.com/myl7/archiver/internal/controller"
	"github.com/myl7/archiver/internal/notify"
	"github.com/myl7/archiver/internal/task"
)

// Bot wraps the Telegram client and implements notify.Notifier.
type Bot struct {
	client     *bot.Bot
	cfg        *config.Config
	controller *controller.Controller
	logger     *log.Logger
}

// New instantiates the Telegram bot frontend.
func New(cfg *config.Config, ctrl *controller.Controller, logger *log.Logger) (*Bot, error) {
	if cfg == nil {
		return nil, fmt.Errorf("nil config")
	}
	if ctrl == nil {
		return nil, fmt.Errorf("nil controller")
	}

	wrapper := &Bot{
		cfg:        cfg,
		controller: ctrl,
		logger:     logger,
	}

	client, err := bot.New(cfg.TelegramToken, bot.WithDefaultHandler(wrapper.handleUpdate))
	if err != nil {
		return nil, fmt.Errorf("create telegram bot: %w", err)
	}
	wrapper.client = client

	wrapper.registerCommands(context.Background())

	return wrapper, nil
}

// Start begins the update loop.
func (b *Bot) Start(ctx context.Context) {
	if b.client == nil {
		return
	}
	go b.client.Start(ctx)
}

func (b *Bot) handleUpdate(ctx context.Context, _ *bot.Bot, update *models.Update) {
	msg := update.Message
	if msg == nil {
		return
	}

	text := strings.TrimSpace(msg.Text)
	if text == "" {
		return
	}

	if msg.From == nil {
		return
	}

	userID := msg.From.ID
	if !b.cfg.IsUserAllowed(userID) {
		b.sendMessage(ctx, userID, "You are not allowed to use this bot.")
		return
	}

	if strings.HasPrefix(text, "/") {
		if b.handleCommand(ctx, userID, text) {
			return
		}
	}

	urlText, err := b.extractURL(text)
	if err != nil {
		b.sendMessage(ctx, userID, err.Error())
		return
	}

	if _, err := b.controller.CreateTask(ctx, urlText, userID); err != nil {
		b.sendMessage(ctx, userID, fmt.Sprintf("Failed to create task: %v", err))
		if b.logger != nil {
			b.logger.Printf("create task failed: %v", err)
		}
	}
}

func (b *Bot) sendMessage(ctx context.Context, chatID int64, text string) {
	if b.client == nil || text == "" {
		return
	}
	_, err := b.client.SendMessage(ctx, &bot.SendMessageParams{
		ChatID: chatID,
		Text:   text,
	})
	if err != nil && b.logger != nil {
		b.logger.Printf("send telegram message failed: %v", err)
	}
}

// NotifyTaskCreated informs the user that a task was created.
func (b *Bot) NotifyTaskCreated(ctx context.Context, t *task.Task) error {
	if t == nil {
		return fmt.Errorf("nil task")
	}
	b.sendMessage(ctx, t.UserID, fmt.Sprintf("Task #%d queued for %s", t.ID, t.URL))
	return nil
}

// NotifyTaskStarted informs the user that a task started.
func (b *Bot) NotifyTaskStarted(ctx context.Context, t *task.Task) error {
	if t == nil {
		return fmt.Errorf("nil task")
	}
	b.sendMessage(ctx, t.UserID, fmt.Sprintf("Task #%d started downloading %s", t.ID, t.URL))
	return nil
}

// NotifyTaskCompleted informs the user that a task completed.
func (b *Bot) NotifyTaskCompleted(ctx context.Context, t *task.Task) error {
	if t == nil {
		return fmt.Errorf("nil task")
	}
	b.sendMessage(ctx, t.UserID, fmt.Sprintf("Task #%d completed successfully.", t.ID))
	return nil
}

// NotifyTaskFailed informs the user that a task failed.
func (b *Bot) NotifyTaskFailed(ctx context.Context, t *task.Task) error {
	if t == nil {
		return fmt.Errorf("nil task")
	}
	if t.Error == "" {
		b.sendMessage(ctx, t.UserID, fmt.Sprintf("Task #%d failed.", t.ID))
	} else {
		b.sendMessage(ctx, t.UserID, fmt.Sprintf("Task #%d failed: %s", t.ID, t.Error))
	}
	return nil
}

var _ notify.Notifier = (*Bot)(nil)

var urlPattern = regexp.MustCompile(`(?i)https?://[^\s]+`)

func (b *Bot) registerCommands(ctx context.Context) {
	if b.client == nil {
		return
	}

	commands := []models.BotCommand{
		{Command: "start", Description: "Show how to use the bot"},
		{Command: "list", Description: "List tasks, e.g. /list 2 for page 2"},
		{Command: "get", Description: "Get task details, e.g. /get 10"},
	}

	if _, err := b.client.SetMyCommands(ctx, &bot.SetMyCommandsParams{Commands: commands}); err != nil && b.logger != nil {
		b.logger.Printf("set telegram commands failed: %v", err)
	}
}

func (b *Bot) extractURL(text string) (string, error) {
	text = strings.TrimSpace(text)
	if text == "" {
		return "", fmt.Errorf("url is required")
	}
	matches := urlPattern.FindAllString(text, -1)
	switch len(matches) {
	case 0:
		return "", fmt.Errorf("Please send a valid URL.")
	case 1:
		return strings.Trim(matches[0], "<>[](){}.,!?:;\"'"), nil
	default:
		return "", fmt.Errorf("Please send only one URL at a time.")
	}
}

func (b *Bot) handleCommand(ctx context.Context, userID int64, text string) bool {
	parts := strings.Fields(text)
	if len(parts) == 0 {
		return false
	}

	switch parts[0] {
	case "/start":
		b.sendMessage(ctx, userID, "Send me a direct download URL and I'll queue it.")
		return true
	case "/list":
		page := 1
		if len(parts) > 1 {
			if n, err := strconv.Atoi(parts[1]); err == nil {
				page = n
			} else {
				b.sendMessage(ctx, userID, "Page must be a positive number.")
				return true
			}
		}
		tasks, err := b.controller.ListTasks(ctx, userID, page)
		if err != nil {
			b.sendMessage(ctx, userID, fmt.Sprintf("Failed to list tasks: %v", err))
			return true
		}
		if len(tasks) == 0 {
			b.sendMessage(ctx, userID, "No tasks found.")
			return true
		}
		var builder strings.Builder
		builder.WriteString(fmt.Sprintf("Tasks page %d:\n", page))
		for _, t := range tasks {
			builder.WriteString("#")
			builder.WriteString(strconv.FormatUint(uint64(t.ID), 10))
			builder.WriteString(" [")
			builder.WriteString(string(t.Status))
			builder.WriteString("] ")
			builder.WriteString(t.URL)
			if t.Error != "" {
				builder.WriteString(" (err: ")
				builder.WriteString(t.Error)
				builder.WriteString(")")
			}
			builder.WriteByte('\n')
		}
		b.sendMessage(ctx, userID, strings.TrimRight(builder.String(), "\n"))
		return true
	case "/get":
		if len(parts) < 2 {
			b.sendMessage(ctx, userID, "Usage: /get <taskID>")
			return true
		}
		id, err := strconv.ParseUint(parts[1], 10, 64)
		if err != nil {
			b.sendMessage(ctx, userID, "Task ID must be a number.")
			return true
		}
		taskData, err := b.controller.GetTask(ctx, userID, uint(id))
		if err != nil {
			b.sendMessage(ctx, userID, fmt.Sprintf("Failed to get task: %v", err))
			return true
		}
		builder := strings.Builder{}
		builder.WriteString(fmt.Sprintf("Task #%d\n", taskData.ID))
		builder.WriteString(fmt.Sprintf("Status: %s\n", taskData.Status))
		builder.WriteString(fmt.Sprintf("URL: %s\n", taskData.URL))
		builder.WriteString(fmt.Sprintf("Unique URL: %s\n", taskData.UniqueURL))
		builder.WriteString(fmt.Sprintf("Strategy: %s\n", taskData.Strategy))
		if taskData.Error != "" {
			builder.WriteString(fmt.Sprintf("Error: %s\n", taskData.Error))
		}
		b.sendMessage(ctx, userID, strings.TrimRight(builder.String(), "\n"))
		return true
	default:
		return false
	}
}
