package download

import (
	"context"
	"fmt"
	"net/url"
	"path/filepath"
	"strings"

	"github.com/myl7/archiver/internal/task"
)

// Strategy downloads content for a task.
type Strategy interface {
	Name() string
	Match(u *url.URL) bool
	Download(ctx context.Context, t *task.Task, downloadDir string) error
}

// TaskWorkspace returns the per-task directory path inside downloadDir.
func TaskWorkspace(downloadDir string, t *task.Task) (string, error) {
	if downloadDir == "" {
		return "", fmt.Errorf("download dir is required")
	}
	if t == nil {
		return "", fmt.Errorf("nil task")
	}
	input := t.UniqueURL
	if strings.TrimSpace(input) == "" {
		input = t.URL
	}
	sanitized := strings.ReplaceAll(input, "://", "___")
	sanitized = strings.ReplaceAll(sanitized, "/", "_")
	sanitized = strings.ReplaceAll(sanitized, "?", "_")

	name := fmt.Sprintf("%d_%s", t.ID, sanitized)
	return filepath.Join(downloadDir, name), nil
}
