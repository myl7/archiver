package config

import (
	"fmt"
	"os"
	"strconv"
	"strings"
)

// Config stores runtime configuration loaded from environment variables.
type Config struct {
	DBDSN            string
	TelegramToken    string
	WorkerNum        int
	DownloadDir      string
	AllowedUserIDs   map[int64]struct{}
	CurlPath         string
	BBDownPath       string
	BBDownConfigPath string
}

// Load reads configuration from environment variables and performs basic validation.
func Load() (*Config, error) {
	cfg := &Config{
		DBDSN:            strings.TrimSpace(os.Getenv("ARCHIVER_DB_DSN")),
		TelegramToken:    strings.TrimSpace(os.Getenv("ARCHIVER_TG_TOKEN")),
		DownloadDir:      strings.TrimSpace(os.Getenv("ARCHIVER_DOWNLOAD_DIR")),
		CurlPath:         defaultValue(strings.TrimSpace(os.Getenv("ARCHIVER_CURL_PATH")), "curl"),
		BBDownPath:       defaultValue(strings.TrimSpace(os.Getenv("ARCHIVER_BBDOWN_PATH")), "BBDown"),
		BBDownConfigPath: strings.TrimSpace(os.Getenv("ARCHIVER_BBDOWN_CONFIG_PATH")),
		AllowedUserIDs: func(raw string) map[int64]struct{} {
			ids := make(map[int64]struct{})
			raw = strings.TrimSpace(raw)
			if raw == "" {
				return ids
			}
			for _, part := range strings.Split(raw, ",") {
				part = strings.TrimSpace(part)
				if part == "" {
					continue
				}
				id, err := strconv.ParseInt(part, 10, 64)
				if err != nil {
					continue
				}
				ids[id] = struct{}{}
			}
			return ids
		}(os.Getenv("ARCHIVER_TG_ALLOWED_USER_IDS")),
	}

	if cfg.DBDSN == "" {
		return nil, fmt.Errorf("ARCHIVER_DB_DSN is required")
	}

	if cfg.TelegramToken == "" {
		return nil, fmt.Errorf("ARCHIVER_TG_TOKEN is required")
	}

	if cfg.DownloadDir == "" {
		return nil, fmt.Errorf("ARCHIVER_DOWNLOAD_DIR is required")
	}

	if err := cfg.setWorkerNum(os.Getenv("ARCHIVER_WORKER_NUM")); err != nil {
		return nil, err
	}

	return cfg, nil
}

func (c *Config) setWorkerNum(raw string) error {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		c.WorkerNum = 1
		return nil
	}

	n, err := strconv.Atoi(raw)
	if err != nil {
		return fmt.Errorf("invalid ARCHIVER_WORKER_NUM: %w", err)
	}
	if n <= 0 {
		return fmt.Errorf("ARCHIVER_WORKER_NUM must be greater than 0")
	}

	c.WorkerNum = n
	return nil
}

// IsUserAllowed returns true if the Telegram user ID is in the configured allow-list.
func (c *Config) IsUserAllowed(userID int64) bool {
	if len(c.AllowedUserIDs) == 0 {
		return false
	}

	_, ok := c.AllowedUserIDs[userID]
	return ok
}

func defaultValue(value, fallback string) string {
	if value == "" {
		return fallback
	}
	return value
}
