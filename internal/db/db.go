package db

import (
	"fmt"

	"github.com/myl7/archiver/internal/config"
	"gorm.io/driver/sqlite"
	"gorm.io/gorm"
)

// New initializes a gorm.DB using the configured DSN.
func New(cfg *config.Config) (*gorm.DB, error) {
	if cfg == nil {
		return nil, fmt.Errorf("nil config")
	}

	database, err := gorm.Open(sqlite.Open(cfg.DBDSN), &gorm.Config{})
	if err != nil {
		return nil, fmt.Errorf("open database: %w", err)
	}

	return database, nil
}

// AutoMigrate runs gorm auto-migrations for provided models.
func AutoMigrate(database *gorm.DB, models ...any) error {
	if database == nil {
		return fmt.Errorf("nil database")
	}
	return database.AutoMigrate(models...)
}
