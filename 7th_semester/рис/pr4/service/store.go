package main

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"os"
	"slices"
	"sync"
	"time"

	_ "modernc.org/sqlite"
)

// ErrExists — запись с таким номером уже есть (ответ 409).
var ErrExists = errors.New("номер занят")

// Store — доступ к базе pokedex.db, заполненной утилитой из работы №1.
type Store struct {
	db      *sql.DB
	writeMu sync.Mutex // вставки выполняются по одной: номер id вычисляется как MAX(id)+1
}

func OpenStore(file string) (*Store, error) {
	db, err := sql.Open("sqlite", "file:"+file+"?_pragma=foreign_keys(1)&_pragma=busy_timeout(5000)")
	if err != nil {
		return nil, err
	}
	if err := db.Ping(); err != nil {
		return nil, err
	}
	// Служебная таблица с датой последнего изменения набора; при первом запуске — время изменения файла.
	mtime := time.Now()
	if st, err := os.Stat(file); err == nil {
		mtime = st.ModTime()
	}
	if _, err := db.Exec(`CREATE TABLE IF NOT EXISTS dataset_meta (
		key VARCHAR(30) PRIMARY KEY, value VARCHAR(40) NOT NULL)`); err != nil {
		return nil, fmt.Errorf("dataset_meta: %w", err)
	}
	if _, err := db.Exec("INSERT OR IGNORE INTO dataset_meta VALUES ('updated_at', ?)", stamp(mtime)); err != nil {
		return nil, fmt.Errorf("dataset_meta: %w", err)
	}
	return &Store{db: db}, nil
}

func stamp(t time.Time) string { return t.UTC().Format(time.RFC3339) }

func (s *Store) Count(ctx context.Context) (n int64, err error) {
	err = s.db.QueryRowContext(ctx, "SELECT COUNT(*) FROM pokemon").Scan(&n)
	return
}

func (s *Store) LastUpdate(ctx context.Context) (v string, err error) {
	err = s.db.QueryRowContext(ctx, "SELECT value FROM dataset_meta WHERE key='updated_at'").Scan(&v)
	return
}

func (s *Store) ByType(ctx context.Context, typ string, limit, offset int) ([]Pokemon, error) {
	rows, err := s.db.QueryContext(ctx, `SELECT p.id FROM pokemon p JOIN pokemon_type t ON t.pokemon_id = p.id
		WHERE t.type_name = ? ORDER BY p.id LIMIT ? OFFSET ?`, typ, limit, offset)
	if err != nil {
		return nil, err
	}
	var ids []int64
	for rows.Next() {
		var id int64
		if err := rows.Scan(&id); err != nil {
			rows.Close()
			return nil, err
		}
		ids = append(ids, id)
	}
	rows.Close()
	if err := rows.Err(); err != nil {
		return nil, err
	}
	list := make([]Pokemon, 0, len(ids))
	for _, id := range ids {
		p, err := load(ctx, s.db, "id = ?", id)
		if err != nil {
			return nil, err
		}
		list = append(list, *p)
	}
	return list, nil
}

// ByNum — запись по номеру; nil, если её нет.
func (s *Store) ByNum(ctx context.Context, num string) (*Pokemon, error) {
	p, err := load(ctx, s.db, "num = ?", num)
	if errors.Is(err, sql.ErrNoRows) {
		return nil, nil
	}
	return p, err
}

// Create вставляет запись в одной транзакции и вызывает publish до фиксации:
// если событие не опубликовано, транзакция откатывается и записи в наборе нет.
func (s *Store) Create(ctx context.Context, in *PokemonIn, publish func(id int64) error) (*Pokemon, error) {
	s.writeMu.Lock()
	defer s.writeMu.Unlock()
	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback() // после Commit ничего не делает

	var exists int
	switch err := tx.QueryRowContext(ctx, "SELECT 1 FROM pokemon WHERE num = ?", *in.Num).Scan(&exists); {
	case err == nil:
		return nil, ErrExists
	case !errors.Is(err, sql.ErrNoRows):
		return nil, err
	}
	var id int64
	if err := tx.QueryRowContext(ctx, "SELECT COALESCE(MAX(id), 0) + 1 FROM pokemon").Scan(&id); err != nil {
		return nil, err
	}
	if _, err := tx.ExecContext(ctx, "INSERT INTO pokemon VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
		id, *in.Num, *in.Name, in.ImgURL, *in.HeightM, *in.WeightKg, in.Candy, in.CandyCount, in.Egg,
		in.SpawnChance, in.AvgSpawns, in.SpawnTime); err != nil {
		return nil, err
	}
	for table, list := range map[string][]string{"pokemon_type": in.Types, "pokemon_weakness": in.Weaknesses} {
		for _, t := range unique(list) {
			if _, err := tx.ExecContext(ctx, "INSERT INTO "+table+" VALUES (?,?)", id, t); err != nil {
				return nil, err
			}
		}
	}
	if _, err := tx.ExecContext(ctx, "UPDATE dataset_meta SET value=? WHERE key='updated_at'", stamp(time.Now())); err != nil {
		return nil, err
	}
	if err := publish(id); err != nil {
		return nil, err
	}
	p, err := load(ctx, tx, "id = ?", id)
	if err != nil {
		return nil, err
	}
	return p, tx.Commit()
}

func unique(list []string) []string {
	var out []string
	for _, v := range list {
		if !slices.Contains(out, v) {
			out = append(out, v)
		}
	}
	return out
}

type querier interface {
	QueryRowContext(ctx context.Context, query string, args ...any) *sql.Row
	QueryContext(ctx context.Context, query string, args ...any) (*sql.Rows, error)
}

// load собирает запись вместе с типами, слабостями и эволюциями из дочерних таблиц.
func load(ctx context.Context, q querier, where string, arg any) (*Pokemon, error) {
	var p Pokemon
	err := q.QueryRowContext(ctx, `SELECT id, num, name, img_url, height_m, weight_kg, candy, candy_count, egg,
		spawn_chance, avg_spawns, spawn_time FROM pokemon WHERE `+where, arg).Scan(
		&p.ID, &p.Num, &p.Name, &p.ImgURL, &p.HeightM, &p.WeightKg, &p.Candy, &p.CandyCount, &p.Egg,
		&p.SpawnChance, &p.AvgSpawns, &p.SpawnTime)
	if err != nil {
		return nil, err
	}
	if p.SpawnTime != nil && *p.SpawnTime == "N/A" {
		p.SpawnTime = nil
	}
	lists := []struct {
		dst   *[]string
		query string
	}{
		{&p.Types, "SELECT type_name FROM pokemon_type WHERE pokemon_id=? ORDER BY rowid"},
		{&p.Weaknesses, "SELECT type_name FROM pokemon_weakness WHERE pokemon_id=? ORDER BY rowid"},
		{&p.PrevEvolution, "SELECT target_num FROM pokemon_evolution WHERE pokemon_id=? AND direction='prev' ORDER BY position"},
		{&p.NextEvolution, "SELECT target_num FROM pokemon_evolution WHERE pokemon_id=? AND direction='next' ORDER BY position"},
	}
	for _, l := range lists {
		if *l.dst, err = column(ctx, q, l.query, p.ID); err != nil {
			return nil, err
		}
	}
	return &p, nil
}

func column(ctx context.Context, q querier, query string, id int64) ([]string, error) {
	rows, err := q.QueryContext(ctx, query, id)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	out := []string{} // в JSON пустой список, а не null
	for rows.Next() {
		var v string
		if err := rows.Scan(&v); err != nil {
			return nil, err
		}
		out = append(out, v)
	}
	return out, rows.Err()
}
