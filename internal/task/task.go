package task

import (
	"gorm.io/gorm"
)

// TaskStatus represents the lifecycle state of a Task.
type TaskStatus string

const (
	TaskStatusCreated   TaskStatus = "created"
	TaskStatusStarted   TaskStatus = "started"
	TaskStatusCompleted TaskStatus = "completed"
	TaskStatusFailed    TaskStatus = "failed"
)

// Task is the persistent representation of a download job.
type Task struct {
	gorm.Model

	URL       string     `gorm:"not null"`
	UniqueURL string     `gorm:"not null;uniqueIndex"`
	Strategy  string     `gorm:"not null"`
	Status    TaskStatus `gorm:"not null"`

	UserID   int64 `gorm:"not null"`
	ParentID *uint
	Error    string
}

// UpdateStatus persists a status change on the task.
func UpdateStatus(db *gorm.DB, t *Task, status TaskStatus) error {
	return db.Model(t).Update("status", status).Error
}
