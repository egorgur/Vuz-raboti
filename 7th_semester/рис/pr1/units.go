package main

import (
	"fmt"
	"strconv"
	"strings"
)

// Number разбирает строку вида «0.71 m» в число; пустая строка даёт nil (NULL в БД).
func Number(value, unit string) (*float64, error) {
	s := strings.TrimSpace(value)
	if s == "" {
		return nil, nil
	}
	num, ok := strings.CutSuffix(s, " "+unit)
	if !ok {
		return nil, fmt.Errorf("ожидалась единица %s: %q", unit, value)
	}
	f, err := strconv.ParseFloat(num, 64)
	if err != nil {
		return nil, fmt.Errorf("не число в %q: %w", value, err)
	}
	return &f, nil
}
