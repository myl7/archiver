package queue

import (
	"context"

	"github.com/myl7/archiver/internal/task"
)

// Handler processes tasks pulled from the queue.
type Handler func(ctx context.Context, t *task.Task)

// Queue represents the in-memory buffered task queue.
type Queue struct {
	tasks chan *task.Task
}

// New creates a queue with the provided buffer capacity.
func New(buffer int) *Queue {
	if buffer <= 0 {
		buffer = 1
	}
	return &Queue{
		tasks: make(chan *task.Task, buffer),
	}
}

// Enqueue schedules a task for workers to process.
func (q *Queue) Enqueue(t *task.Task) {
	if t == nil {
		return
	}
	q.tasks <- t
}

// StartWorkers launches worker goroutines that process tasks until ctx is cancelled.
func (q *Queue) StartWorkers(ctx context.Context, workers int, handler Handler) {
	if handler == nil {
		return
	}
	if workers <= 0 {
		workers = 1
	}

	for i := 0; i < workers; i++ {
		go func() {
			for {
				select {
				case <-ctx.Done():
					return
				case t := <-q.tasks:
					if t == nil {
						continue
					}
					handler(ctx, t)
				}
			}
		}()
	}
}
