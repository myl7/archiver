package main

import (
	"context"
	"log"
	"os"
	"os/signal"
	"syscall"

	"github.com/joho/godotenv"
	"github.com/myl7/archiver/internal/config"
	"github.com/myl7/archiver/internal/controller"
	"github.com/myl7/archiver/internal/db"
	"github.com/myl7/archiver/internal/download"
	"github.com/myl7/archiver/internal/queue"
	"github.com/myl7/archiver/internal/task"
	"github.com/myl7/archiver/internal/tgbot"
)

func main() {
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()

	logger := log.New(os.Stdout, "[archiver] ", log.LstdFlags|log.Lmicroseconds)

	if err := godotenv.Load(); err != nil {
		logger.Printf("warning: unable to load .env file: %v", err)
	}

	cfg, err := config.Load()
	if err != nil {
		logger.Fatalf("load config: %v", err)
	}

	database, err := db.New(cfg)
	if err != nil {
		logger.Fatalf("init db: %v", err)
	}
	if err := db.AutoMigrate(database, &task.Task{}); err != nil {
		logger.Fatalf("auto migrate: %v", err)
	}

	queueBuffer := cfg.WorkerNum * 2
	if queueBuffer < 1 {
		queueBuffer = 1
	}
	q := queue.New(queueBuffer)

	router := download.NewRouter()
	// The order matters
	router.Register(download.NewBilibiliStrategy(logger, cfg.BBDownPath, cfg.BBDownConfigPath))
	router.Register(download.NewHTTPStrategy(logger, cfg.CurlPath))

	ctrl := controller.New(database, q, router, cfg.DownloadDir, logger)

	tg, err := tgbot.New(cfg, ctrl, logger)
	if err != nil {
		logger.Fatalf("init telegram bot: %v", err)
	}
	ctrl.SetNotifier(tg)

	q.StartWorkers(ctx, cfg.WorkerNum, func(ctx context.Context, t *task.Task) {
		if err := ctrl.StartDownload(ctx, t); err != nil {
			logger.Printf("task %d failed: %v", t.ID, err)
		}
	})

	tg.Start(ctx)

	logger.Println("archiver is running")
	<-ctx.Done()
	logger.Println("archiver shutdown")
}
