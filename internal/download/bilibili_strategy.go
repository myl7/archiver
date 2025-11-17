package download

import (
	"bytes"
	"context"
	"fmt"
	"io"
	"log"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"strings"

	"github.com/myl7/archiver/internal/task"
)

var bilibiliHost = map[string]struct{}{
	"bilibili.com":     {},
	"www.bilibili.com": {},
}

// BilibiliStrategy downloads bilibili videos using BBDown.
type BilibiliStrategy struct {
	logger *log.Logger

	ConfigFile string
	BinaryPath string
}

// NewBilibiliStrategy constructs a strategy backed by BBDown.
func NewBilibiliStrategy(logger *log.Logger, binaryPath, configFile string) *BilibiliStrategy {
	binaryPath = strings.TrimSpace(binaryPath)
	if binaryPath != "" {
		// collectMetadata runs BBDown from different working dirs, so always resolve
		// the binary to an absolute path to avoid breaking relative references.
		if abs, err := filepath.Abs(binaryPath); err == nil {
			binaryPath = abs
		}
	}
	return &BilibiliStrategy{
		logger:     logger,
		BinaryPath: binaryPath,
		ConfigFile: strings.TrimSpace(configFile),
	}
}

func (s *BilibiliStrategy) Name() string {
	return "bilibili"
}

func (s *BilibiliStrategy) Match(u *url.URL) bool {
	if u == nil {
		return false
	}
	switch strings.ToLower(u.Scheme) {
	case "http", "https":
	default:
		return false
	}
	host := strings.ToLower(u.Host)
	if _, ok := bilibiliHost[host]; !ok {
		return false
	}

	path := strings.TrimPrefix(strings.ToLower(u.Path), "/")
	segments := strings.Split(path, "/")
	if len(segments) < 2 {
		return false
	}
	if segments[0] != "video" {
		return false
	}
	return strings.HasPrefix(strings.ToUpper(segments[1]), "BV")
}

// UniqueURL strips params/fragments to dedupe bilibili video URLs.
func (s *BilibiliStrategy) UniqueURL(raw string) (string, error) {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return "", fmt.Errorf("url is required")
	}
	u, err := url.Parse(raw)
	if err != nil {
		return "", fmt.Errorf("parse url: %w", err)
	}
	u.RawQuery = ""
	u.Fragment = ""
	return u.String(), nil
}

func (s *BilibiliStrategy) Download(ctx context.Context, t *task.Task, downloadDir string) error {
	if t == nil {
		return fmt.Errorf("nil task")
	}

	taskDir, err := TaskWorkspace(downloadDir, t)
	if err != nil {
		return err
	}

	if err := os.MkdirAll(taskDir, 0o755); err != nil {
		return fmt.Errorf("create task dir: %w", err)
	}

	normalizedURL := strings.TrimSpace(t.UniqueURL)
	if normalizedURL == "" {
		normalizedURL = t.URL
	}
	u, err := url.Parse(normalizedURL)
	if err != nil {
		return fmt.Errorf("parse task url: %w", err)
	}
	normalizedURL = u.String()

	if err := s.collectMetadata(ctx, normalizedURL, taskDir); err != nil && s.logger != nil {
		s.logger.Printf("task %d BBDown metadata failed: %v", t.ID, err)
	}

	downloadArgs := []string{
		normalizedURL,
		"--work-dir", taskDir,
		"-F", "<pageNumber>_<pageTitle>",
	}
	if cfg := strings.TrimSpace(s.ConfigFile); cfg != "" {
		downloadArgs = append(downloadArgs, "--config-file", cfg)
	}

	cmd := exec.CommandContext(ctx, s.binary(), downloadArgs...)
	cmd.Dir = taskDir
	cmd.Stdout = io.Discard
	var stderr bytes.Buffer
	cmd.Stderr = &stderr

	if s.logger != nil {
		s.logger.Printf("task %d BBDown %s", t.ID, strings.Join(downloadArgs, " "))
	}

	err = cmd.Run()
	stderrText := strings.TrimSpace(stderr.String())
	if err != nil {
		if stderrText != "" {
			return fmt.Errorf("bbdown failed: %w: %s", err, stderrText)
		}
		return fmt.Errorf("bbdown failed: %w", err)
	}

	return nil
}

func (s *BilibiliStrategy) collectMetadata(ctx context.Context, url string, workDir string) error {
	args := []string{
		url,
		"--only-show-info",
		"--show-all",
		"--debug",
	}
	if cfg := strings.TrimSpace(s.ConfigFile); cfg != "" {
		args = append(args, "--config-file", cfg)
	}

	cmd := exec.CommandContext(ctx, s.binary(), args...)
	cmd.Dir = workDir
	cmd.Stdout = io.Discard
	cmd.Stderr = io.Discard
	return cmd.Run()
}

func (s *BilibiliStrategy) binary() string {
	if path := strings.TrimSpace(s.BinaryPath); path != "" {
		return path
	}
	return "BBDown"
}
