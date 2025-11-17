package controller

import (
	"context"
	"fmt"
	"log"
	"strings"

	"github.com/myl7/archiver/internal/download"
	"github.com/myl7/archiver/internal/notify"
	"github.com/myl7/archiver/internal/queue"
	"github.com/myl7/archiver/internal/task"
	"gorm.io/gorm"
)

// Controller orchestrates task lifecycle changes.
type Controller struct {
	db          *gorm.DB
	queue       *queue.Queue
	router      *download.Router
	notifier    notify.Notifier
	downloadDir string
	logger      *log.Logger
}

// New returns a configured Controller instance.
func New(db *gorm.DB, q *queue.Queue, router *download.Router, downloadDir string, logger *log.Logger) *Controller {
	return &Controller{
		db:          db,
		queue:       q,
		router:      router,
		downloadDir: downloadDir,
		logger:      logger,
	}
}

// SetNotifier wires the notifier used for callbacks.
func (c *Controller) SetNotifier(n notify.Notifier) {
	c.notifier = n
}

// CreateTask validates the URL, persists the task, and enqueues it.
func (c *Controller) CreateTask(ctx context.Context, rawURL string, userID int64) (*task.Task, error) {
	rawURL = strings.TrimSpace(rawURL)
	if rawURL == "" {
		return nil, fmt.Errorf("url is required")
	}
	if c.db == nil {
		return nil, fmt.Errorf("database not initialized")
	}
	if c.queue == nil {
		return nil, fmt.Errorf("queue not initialized")
	}
	if c.router == nil {
		return nil, fmt.Errorf("router not initialized")
	}

	strategy, err := c.router.Route(rawURL)
	if err != nil {
		return nil, err
	}
	uniqueURL := rawURL
	if provider, ok := strategy.(interface {
		UniqueURL(string) (string, error)
	}); ok {
		uniqueURL, err = provider.UniqueURL(rawURL)
		if err != nil {
			return nil, err
		}
	}

	newTask := &task.Task{
		URL:       rawURL,
		UniqueURL: uniqueURL,
		Strategy:  strategy.Name(),
		Status:    task.TaskStatusCreated,
		UserID:    userID,
	}

	if err := c.db.WithContext(ctx).Create(newTask).Error; err != nil {
		return nil, fmt.Errorf("create task: %w", err)
	}

	c.notify(ctx, func(ctx context.Context) error {
		return c.notifier.NotifyTaskCreated(ctx, newTask)
	})

	c.queue.Enqueue(newTask)
	return newTask, nil
}

// StartDownload transitions a task through started -> completion/failure.
func (c *Controller) StartDownload(ctx context.Context, t *task.Task) error {
	if t == nil {
		return fmt.Errorf("nil task")
	}
	if err := c.updateStatus(ctx, t, task.TaskStatusStarted, ""); err != nil {
		return err
	}
	c.notify(ctx, func(ctx context.Context) error {
		return c.notifier.NotifyTaskStarted(ctx, t)
	})

	strategy, err := c.router.StrategyByName(t.Strategy)
	if err != nil {
		strategy, err = c.router.Route(t.URL)
		if err != nil {
			return c.failTask(ctx, t, fmt.Errorf("route strategy: %w", err))
		}
	}

	if err := strategy.Download(ctx, t, c.downloadDir); err != nil {
		return c.failTask(ctx, t, err)
	}

	if err := c.updateStatus(ctx, t, task.TaskStatusCompleted, ""); err != nil {
		return err
	}
	c.notify(ctx, func(ctx context.Context) error {
		return c.notifier.NotifyTaskCompleted(ctx, t)
	})
	return nil
}

func (c *Controller) failTask(ctx context.Context, t *task.Task, downloadErr error) error {
	_ = c.updateStatus(ctx, t, task.TaskStatusFailed, downloadErr.Error())
	c.notify(ctx, func(ctx context.Context) error {
		return c.notifier.NotifyTaskFailed(ctx, t)
	})
	return downloadErr
}

func (c *Controller) updateStatus(ctx context.Context, t *task.Task, status task.TaskStatus, errMsg string) error {
	if t == nil {
		return fmt.Errorf("nil task")
	}
	t.Status = status
	if errMsg != "" {
		t.Error = errMsg
	}
	update := map[string]any{
		"status": status,
	}
	if errMsg != "" {
		update["error"] = errMsg
	}
	if err := c.db.WithContext(ctx).Model(t).Updates(update).Error; err != nil {
		return fmt.Errorf("update status: %w", err)
	}
	return nil
}

func (c *Controller) notify(ctx context.Context, fn func(context.Context) error) {
	if c.notifier == nil || fn == nil {
		return
	}
	if err := fn(ctx); err != nil && c.logger != nil {
		c.logger.Printf("notifier error: %v", err)
	}
}
