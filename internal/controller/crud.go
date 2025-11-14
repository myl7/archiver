package controller

import (
	"context"
	"fmt"

	"github.com/myl7/archiver/internal/task"
)

const (
	defaultPageSize = 10
)

// ListTasks returns the most recent tasks for a user with simple paging.
func (c *Controller) ListTasks(ctx context.Context, userID int64, page int) ([]task.Task, error) {
	if c.db == nil {
		return nil, fmt.Errorf("database not initialized")
	}
	if userID == 0 {
		return nil, fmt.Errorf("user id required")
	}

	page = sanitizePage(page)
	offset := (page - 1) * defaultPageSize

	var tasks []task.Task
	if err := c.db.WithContext(ctx).
		Where("user_id = ?", userID).
		Order("id DESC").
		Limit(defaultPageSize).
		Offset(offset).
		Find(&tasks).Error; err != nil {
		return nil, fmt.Errorf("list tasks: %w", err)
	}

	return tasks, nil
}

// GetTask returns a single task for the provided user.
func (c *Controller) GetTask(ctx context.Context, userID int64, id uint) (*task.Task, error) {
	if c.db == nil {
		return nil, fmt.Errorf("database not initialized")
	}
	if userID == 0 {
		return nil, fmt.Errorf("user id required")
	}
	if id == 0 {
		return nil, fmt.Errorf("task id required")
	}

	var t task.Task
	if err := c.db.WithContext(ctx).
		Where("user_id = ? AND id = ?", userID, id).
		First(&t).Error; err != nil {
		return nil, fmt.Errorf("get task: %w", err)
	}

	return &t, nil
}

func sanitizePage(page int) int {
	if page <= 0 {
		return 1
	}
	return page
}
