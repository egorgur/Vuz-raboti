package main

import (
	"database/sql"
	"fmt"

	_ "modernc.org/sqlite" // драйвер SQLite на чистом Go, регистрируется под именем "sqlite"
)

// Repository: нормализованная схема, только атомарные столбцы, списки вынесены в дочерние таблицы.
type Repository struct {
	db  *sql.DB
	log *Logger
}

func OpenRepository(file string) (*Repository, error) {
	// Внешние ключи включаются в каждом соединении пула через параметр _pragma.
	dsn := "file:" + file + "?_pragma=foreign_keys(1)"
	db, err := sql.Open("sqlite", dsn)
	if err != nil {
		return nil, err
	}
	if err := db.Ping(); err != nil {
		db.Close()
		return nil, err
	}
	r := &Repository{db: db, log: NewLogger("Repository")}
	r.log.Info("Подключение к БД %s", file)
	return r, nil
}

var ddl = []string{
	"DROP TABLE IF EXISTS pokemon_evolution",
	"DROP TABLE IF EXISTS pokemon_weakness",
	"DROP TABLE IF EXISTS pokemon_type",
	"DROP TABLE IF EXISTS pokemon_multiplier",
	"DROP TABLE IF EXISTS pokemon",
	`CREATE TABLE pokemon (
		id            INTEGER PRIMARY KEY,
		num           CHAR(3)      NOT NULL UNIQUE,
		name          VARCHAR(50)  NOT NULL,
		img_url       VARCHAR(200),
		height_m      DECIMAL(5,2),
		weight_kg     DECIMAL(6,1),
		candy         VARCHAR(50),
		candy_count   INTEGER,
		egg           VARCHAR(20),
		spawn_chance  DECIMAL(6,3),
		avg_spawns    DECIMAL(8,1),
		spawn_time    VARCHAR(5)
	)`,
	`CREATE TABLE pokemon_type (
		pokemon_id INTEGER NOT NULL REFERENCES pokemon(id),
		type_name  VARCHAR(20) NOT NULL,
		PRIMARY KEY (pokemon_id, type_name)
	)`,
	`CREATE TABLE pokemon_weakness (
		pokemon_id INTEGER NOT NULL REFERENCES pokemon(id),
		type_name  VARCHAR(20) NOT NULL,
		PRIMARY KEY (pokemon_id, type_name)
	)`,
	`CREATE TABLE pokemon_multiplier (
		pokemon_id INTEGER NOT NULL REFERENCES pokemon(id),
		position   INTEGER NOT NULL,
		value      DECIMAL(5,2) NOT NULL,
		PRIMARY KEY (pokemon_id, position)
	)`,
	`CREATE TABLE pokemon_evolution (
		pokemon_id INTEGER NOT NULL REFERENCES pokemon(id),
		direction  VARCHAR(4) NOT NULL CHECK (direction IN ('prev', 'next')),
		position   INTEGER NOT NULL,
		target_num CHAR(3) NOT NULL,
		PRIMARY KEY (pokemon_id, direction, position)
	)`,
}

var tables = []string{"pokemon", "pokemon_type", "pokemon_weakness", "pokemon_multiplier", "pokemon_evolution"}

func (r *Repository) CreateSchema() error {
	for _, q := range ddl {
		if _, err := r.db.Exec(q); err != nil {
			return fmt.Errorf("создание схемы: %w", err)
		}
	}
	r.log.Info("Схема БД создана: %d таблиц", len(tables))
	return nil
}

// Save вставляет все записи одной транзакцией; при ошибке изменения откатываются.
func (r *Repository) Save(list []Pokemon) (int, error) {
	tx, err := r.db.Begin()
	if err != nil {
		return 0, err
	}
	rows, err := insertAll(tx, list)
	if err != nil {
		tx.Rollback()
		r.log.Error("Ошибка вставки, транзакция отменена: %v", err)
		return 0, err
	}
	if err := tx.Commit(); err != nil {
		return 0, err
	}
	r.log.Info("Транзакция зафиксирована, строк: %d", rows)
	return rows, nil
}

func insertAll(tx *sql.Tx, list []Pokemon) (int, error) {
	queries := []string{
		"INSERT INTO pokemon VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
		"INSERT INTO pokemon_type VALUES (?,?)",
		"INSERT INTO pokemon_weakness VALUES (?,?)",
		"INSERT INTO pokemon_multiplier VALUES (?,?,?)",
		"INSERT INTO pokemon_evolution VALUES (?,?,?,?)",
	}
	200
	201
	303
	404

	500
	502
	//
	// 
	st := make([]*sql.Stmt, len(queries))
	for i, q := range queries {
		s, err := tx.Prepare(q)
		if err != nil {
			return 0, err
		}
		defer s.Close()
		st[i] = s
	}
	p, t, w, m, e := st[0], st[1], st[2], st[3], st[4]

	rows := 0
	exec := func(s *sql.Stmt, args ...any) error {
		if _, err := s.Exec(args...); err != nil {
			return err
		}
		rows++
		return nil
	}
	for _, x := range list {
		height, err := Number(x.Height, "m")
		if err != nil {
			return 0, err
		}
		weight, err := Number(x.Weight, "kg")
		if err != nil {
			return 0, err
		}
		id := *x.ID
		if err := exec(p, id, x.Num, x.Name, null(x.Img), height, weight, null(x.Candy), x.CandyCount,
			null(x.Egg), *x.SpawnChance, *x.AvgSpawns, null(x.SpawnTime)); err != nil {
			return 0, fmt.Errorf("pokemon %s: %w", x.Num, err)
		}
		for _, v := range x.Type {
			if err := exec(t, id, v); err != nil {
				return 0, fmt.Errorf("pokemon_type %s: %w", x.Num, err)
			}
		}
		for _, v := range x.Weaknesses {
			if err := exec(w, id, v); err != nil {
				return 0, fmt.Errorf("pokemon_weakness %s: %w", x.Num, err)
			}
		}
		for i, v := range x.Multipliers {
			if err := exec(m, id, i+1, v); err != nil {
				return 0, fmt.Errorf("pokemon_multiplier %s: %w", x.Num, err)
			}
		}
		for _, ev := range []struct {
			dir  string
			list []Evolution
		}{{"prev", x.PrevEvolution}, {"next", x.NextEvolution}} {
			for i, v := range ev.list {
				if err := exec(e, id, ev.dir, i+1, v.Num); err != nil {
					return 0, fmt.Errorf("pokemon_evolution %s: %w", x.Num, err)
				}
			}
		}
	}
	return rows, nil
}

// null превращает пустую строку в NULL, как это делал бы разбор отсутствующего поля.
func null(s string) any {
	if s == "" {
		return nil
	}
	return s
}

func (r *Repository) Report() error {
	for _, table := range tables {
		var n int
		if err := r.db.QueryRow("SELECT COUNT(*) FROM " + table).Scan(&n); err != nil {
			return err
		}
		r.log.Info("Таблица %s: %d строк", table, n)
	}
	return nil
}

func (r *Repository) Close() error {
	err := r.db.Close()
	r.log.Info("Соединение с БД закрыто")
	return err
}
