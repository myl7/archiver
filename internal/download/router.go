package download

import (
	"fmt"
	"net/url"
	"strings"
)

// Router selects strategies based on URL.
type Router struct {
	strategies []Strategy
}

// NewRouter builds a router populated with optional strategies.
func NewRouter(strategies ...Strategy) *Router {
	r := &Router{}
	for _, s := range strategies {
		r.Register(s)
	}
	return r
}

// Register adds a download strategy.
func (r *Router) Register(strategy Strategy) {
	if strategy == nil {
		return
	}
	r.strategies = append(r.strategies, strategy)
}

// Route selects a strategy for the provided URL string.
func (r *Router) Route(rawURL string) (Strategy, error) {
	if rawURL == "" {
		return nil, fmt.Errorf("empty url")
	}

	parsed, err := url.Parse(rawURL)
	if err != nil {
		return nil, fmt.Errorf("parse url: %w", err)
	}

	for _, strategy := range r.strategies {
		if strategy.Match(parsed) {
			return strategy, nil
		}
	}

	return nil, fmt.Errorf("no download strategy for url %s", rawURL)
}

// StrategyByName returns a registered strategy with the given name.
func (r *Router) StrategyByName(name string) (Strategy, error) {
	name = strings.TrimSpace(strings.ToLower(name))
	for _, strategy := range r.strategies {
		if strings.ToLower(strategy.Name()) == name {
			return strategy, nil
		}
	}
	return nil, fmt.Errorf("strategy %s not registered", name)
}
