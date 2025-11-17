package download

import (
	"context"
	"fmt"
	"log"
	"net/url"
	"os"
	"os/exec"
	"path"
	"path/filepath"
	"strings"

	"github.com/myl7/archiver/internal/task"
)

// HTTPStrategy downloads HTTP/HTTPS URLs using curl for resumable downloads.
type HTTPStrategy struct {
	logger *log.Logger
	binary string
}

// NewHTTPStrategy creates an HTTPStrategy.
func NewHTTPStrategy(logger *log.Logger, binary string) *HTTPStrategy {
	if strings.TrimSpace(binary) == "" {
		binary = "curl"
	}
	return &HTTPStrategy{logger: logger, binary: binary}
}

func (s *HTTPStrategy) Name() string {
	return "http"
}

func (s *HTTPStrategy) Match(u *url.URL) bool {
	if u == nil {
		return false
	}
	switch strings.ToLower(u.Scheme) {
	case "http", "https":
		return true
	default:
		return false
	}
}

// UniqueURL returns the normalized identifier for HTTP tasks.
func (s *HTTPStrategy) UniqueURL(raw string) (string, error) {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return "", fmt.Errorf("url is required")
	}
	return raw, nil
}

func (s *HTTPStrategy) Download(ctx context.Context, t *task.Task, downloadDir string) error {
	if t == nil {
		return fmt.Errorf("nil task")
	}
	if downloadDir == "" {
		return fmt.Errorf("download dir is required")
	}

	taskDir, err := TaskWorkspace(downloadDir, t)
	if err != nil {
		return err
	}

	if err := os.MkdirAll(taskDir, 0o755); err != nil {
		return fmt.Errorf("create task dir: %w", err)
	}

	u, err := url.Parse(t.URL)
	if err != nil {
		return fmt.Errorf("parse task url: %w", err)
	}

	filename := determineFilename(u, t.ID)
	outputPath := filepath.Join(taskDir, filename)

	cmd := exec.CommandContext(ctx, s.binary,
		"--fail-with-body",
		"--location",
		"--continue-at", "-",
		"--output", outputPath,
		t.URL,
	)

	out, err := cmd.CombinedOutput()
	if err != nil {
		return fmt.Errorf("curl download failed: %w: %s", err, strings.TrimSpace(string(out)))
	}

	if s.logger != nil {
		s.logger.Printf("task %d downloaded to %s", t.ID, outputPath)
	}

	return nil
}

// TODO: determine name from http headers
func determineFilename(u *url.URL, fallbackID uint) string {
	base := path.Base(u.Path)
	base = strings.TrimSpace(base)
	if base == "" || base == "." || base == "/" {
		base = fmt.Sprintf("task_%d", fallbackID)
	}
	return base
}
