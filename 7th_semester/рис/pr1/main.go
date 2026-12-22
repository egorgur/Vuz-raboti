// Утилита ПР1: скачивает набор Pokédex в формате JSON, разбирает его
// и раскладывает по нормализованным таблицам SQLite.
//
// Запуск: pokedex-loader [URL] [файл БД]
package main

import (
	"errors"
	"fmt"
	"os"
)

const (
	defaultURL = "https://raw.githubusercontent.com/Biuni/PokemonGO-Pokedex/master/pokedex.json"
	defaultDB  = "pokedex.db"
	logFile    = "logs/loader.log"
)

var mainLog = NewLogger("Main")

func main() {
	f, err := OpenLog(logFile)
	if err != nil {
		fmt.Fprintln(os.Stderr, "не удалось открыть журнал:", err)
		os.Exit(1)
	}
	defer f.Close()
	os.Exit(run(os.Args[1:]))
}

// run возвращает код завершения: 0 — успех, 1 — сбой сети или БД, 2 — некорректные данные.
func run(args []string) int {
	url, db := defaultURL, defaultDB
	if len(args) > 0 {
		url = args[0]
	}
	if len(args) > 1 {
		db = args[1]
	}
	mainLog.Info("Запуск, источник %s, БД %s", url, db)

	if err := load(url, db); err != nil {
		if errors.Is(err, ErrData) {
			mainLog.Error("Работа прервана: %v", err)
			return 2
		}
		mainLog.Error("Работа прервана: %v", err)
		return 1
	}
	mainLog.Info("Работа завершена успешно")
	return 0
}

func load(url, db string) error {
	body, err := NewDownloader().Download(url)
	if err != nil {
		return err
	}
	list, err := Parse(body)
	if err != nil {
		return err
	}
	mainLog.Info("Разобрано записей: %d", len(list))

	repo, err := OpenRepository(db)
	if err != nil {
		return err
	}
	defer repo.Close()
	if err := repo.CreateSchema(); err != nil {
		return err
	}
	if _, err := repo.Save(list); err != nil {
		return err
	}
	return repo.Report()
}
