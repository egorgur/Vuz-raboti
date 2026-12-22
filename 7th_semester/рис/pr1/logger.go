package main

import (
	"fmt"
	"io"
	"os"
	"path/filepath"
	"time"
)

// Журнал пишется одновременно в logs/loader.log и в консоль.
var out io.Writer = os.Stderr

// OpenLog открывает файл журнала на дозапись и направляет вывод в файл и консоль.
func OpenLog(path string) (*os.File, error) {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return nil, err
	}
	f, err := os.OpenFile(path, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o644)
	if err != nil {
		return nil, err
	}
	out = io.MultiWriter(f, os.Stdout)
	return f, nil
}

// Logger добавляет к сообщению уровень и имя компонента.
type Logger struct{ name string }

func NewLogger(name string) *Logger { return &Logger{name} }

func (l *Logger) write(level, format string, args ...any) {
	// Формат как у Logback: дата, время с миллисекундами, уровень, компонент, сообщение.
	fmt.Fprintf(out, "%s %-5s %s - %s\n", time.Now().Format("2006-01-02 15:04:05.000"),
		level, l.name, fmt.Sprintf(format, args...))
}

func (l *Logger) Info(format string, args ...any)  { l.write("INFO", format, args...) }
func (l *Logger) Error(format string, args ...any) { l.write("ERROR", format, args...) }
