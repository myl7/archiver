package notify

import (
	"context"

	"github.com/myl7/archiver/internal/task"
)

// Notifier is implemented by frontends that receive task lifecycle updates.
type Notifier interface {
	NotifyTaskCreated(ctx context.Context, t *task.Task) error
	NotifyTaskStarted(ctx context.Context, t *task.Task) error
	NotifyTaskCompleted(ctx context.Context, t *task.Task) error
	NotifyTaskFailed(ctx context.Context, t *task.Task) error
}

// Noop is a helper notifier that discards all notifications.
type Noop struct{}

func (Noop) NotifyTaskCreated(context.Context, *task.Task) error   { return nil }
func (Noop) NotifyTaskStarted(context.Context, *task.Task) error   { return nil }
func (Noop) NotifyTaskCompleted(context.Context, *task.Task) error { return nil }
func (Noop) NotifyTaskFailed(context.Context, *task.Task) error    { return nil }
