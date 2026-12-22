package main

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"

	"ris/pr4/event"
)

// fakePublisher запоминает события; fail имитирует недоступный брокер.
type fakePublisher struct {
	events []event.Event
	fail   bool
}

func (f *fakePublisher) Publish(_ context.Context, _ string, value []byte) error {
	if f.fail {
		return errors.New("broker down")
	}
	var e event.Event
	json.Unmarshal(value, &e)
	f.events = append(f.events, e)
	return nil
}

// newTestAPI создаёт базу со схемой работы №1 и одной записью 001 Bulbasaur.
func newTestAPI(t *testing.T) (*httptest.Server, *fakePublisher) {
	file := filepath.Join(t.TempDir(), "p.db")
	db, err := sql.Open("sqlite", file)
	if err != nil {
		t.Fatal(err)
	}
	for _, q := range []string{
		`CREATE TABLE pokemon (id INTEGER PRIMARY KEY, num CHAR(3) NOT NULL UNIQUE, name VARCHAR(50) NOT NULL,
			img_url VARCHAR(200), height_m DECIMAL(5,2), weight_kg DECIMAL(6,1), candy VARCHAR(50), candy_count INTEGER,
			egg VARCHAR(20), spawn_chance DECIMAL(6,3), avg_spawns DECIMAL(8,1), spawn_time VARCHAR(5))`,
		`CREATE TABLE pokemon_type (pokemon_id INTEGER NOT NULL REFERENCES pokemon(id), type_name VARCHAR(20) NOT NULL,
			PRIMARY KEY (pokemon_id, type_name))`,
		`CREATE TABLE pokemon_weakness (pokemon_id INTEGER NOT NULL REFERENCES pokemon(id), type_name VARCHAR(20) NOT NULL,
			PRIMARY KEY (pokemon_id, type_name))`,
		`CREATE TABLE pokemon_evolution (pokemon_id INTEGER NOT NULL REFERENCES pokemon(id), direction VARCHAR(4) NOT NULL,
			position INTEGER NOT NULL, target_num CHAR(3) NOT NULL, PRIMARY KEY (pokemon_id, direction, position))`,
		`INSERT INTO pokemon VALUES (1,'001','Bulbasaur',NULL,0.71,6.9,'Bulbasaur Candy',25,'2 km',0.69,69,'20:00')`,
		`INSERT INTO pokemon_type VALUES (1,'Grass'),(1,'Poison')`,
		`INSERT INTO pokemon_evolution VALUES (1,'next',1,'002'),(1,'next',2,'003')`,
	} {
		if _, err := db.Exec(q); err != nil {
			t.Fatal(err)
		}
	}
	db.Close()
	store, err := OpenStore(file)
	if err != nil {
		t.Fatal(err)
	}
	pub := &fakePublisher{}
	srv := httptest.NewServer((&API{store, pub, "tok"}).Routes())
	t.Cleanup(srv.Close)
	return srv, pub
}

func call(t *testing.T, srv *httptest.Server, method, path, token, body string) (int, map[string]any, []any) {
	req, _ := http.NewRequest(method, srv.URL+path, strings.NewReader(body))
	if token != "" {
		req.Header.Set("Authorization", "Bearer "+token)
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	var v any
	json.NewDecoder(resp.Body).Decode(&v)
	obj, _ := v.(map[string]any)
	arr, _ := v.([]any)
	return resp.StatusCode, obj, arr
}

const chikorita = `{"num":"152","name":"Chikorita","height_m":0.89,"weight_kg":6.4,"types":["Grass"],"weaknesses":["Fire","Ice"]}`

func TestAPI(t *testing.T) {
	srv, pub := newTestAPI(t)

	if code, _, _ := call(t, srv, "GET", "/api/v1/pokemon/count", "", ""); code != 401 {
		t.Fatalf("без токена: %d", code)
	}
	if code, _, _ := call(t, srv, "GET", "/api/v1/pokemon/count", "bad", ""); code != 401 {
		t.Fatalf("чужой токен: %d", code)
	}
	if code, obj, _ := call(t, srv, "GET", "/api/v1/pokemon/count", "tok", ""); code != 200 || obj["count"] != 1.0 {
		t.Fatalf("count: %d %v", code, obj)
	}
	code, _, arr := call(t, srv, "GET", "/api/v1/pokemon?type=Poison", "tok", "")
	if code != 200 || len(arr) != 1 || arr[0].(map[string]any)["next_evolution"].([]any)[1] != "003" {
		t.Fatalf("by type: %d %v", code, arr)
	}
	if code, _, _ := call(t, srv, "GET", "/api/v1/pokemon?type=Plastic&limit=0", "tok", ""); code != 422 {
		t.Fatalf("неверный тип: %d", code)
	}
	if code, _, _ := call(t, srv, "GET", "/api/v1/pokemon/999", "tok", ""); code != 404 {
		t.Fatalf("нет записи: %d", code)
	}

	code, obj, _ := call(t, srv, "POST", "/api/v1/pokemon", "tok", chikorita)
	if code != 201 || obj["id"] != 2.0 || obj["spawn_time"] != nil {
		t.Fatalf("create: %d %v", code, obj)
	}
	if len(pub.events) != 1 || pub.events[0].Num != "152" || pub.events[0].ID != 2 || pub.events[0].Event != event.Created {
		t.Fatalf("событие: %+v", pub.events)
	}
	if code, _, _ := call(t, srv, "POST", "/api/v1/pokemon", "tok", chikorita); code != 409 {
		t.Fatalf("повтор: %d", code)
	}
	code, obj, _ = call(t, srv, "POST", "/api/v1/pokemon", "tok", `{"num":"15","name":"X","height_m":-1,"weight_kg":1,"types":["Plastic"]}`)
	if code != 422 || len(obj["detail"].([]any)) != 3 {
		t.Fatalf("валидация: %d %v", code, obj)
	}
	if code, _, _ := call(t, srv, "POST", "/api/v1/pokemon", "tok", `{"num":`); code != 422 {
		t.Fatalf("битый JSON: %d", code)
	}

	// Брокер недоступен: 503, запись не сохранена, дата обновления не изменилась.
	_, before, _ := call(t, srv, "GET", "/api/v1/pokemon/last-update", "tok", "")
	pub.fail = true
	if code, _, _ := call(t, srv, "POST", "/api/v1/pokemon", "tok", strings.Replace(chikorita, "152", "155", 1)); code != 503 {
		t.Fatalf("брокер недоступен: %d", code)
	}
	if code, _, _ := call(t, srv, "GET", "/api/v1/pokemon/155", "tok", ""); code != 404 {
		t.Fatalf("запись не должна сохраниться: %d", code)
	}
	_, after, _ := call(t, srv, "GET", "/api/v1/pokemon/last-update", "tok", "")
	if before["updated_at"] != after["updated_at"] {
		t.Fatalf("дата обновления изменилась при откате: %v %v", before, after)
	}
}

func TestValidate(t *testing.T) {
	s := func(v string) *string { return &v }
	f := func(v float64) *float64 { return &v }
	ok := PokemonIn{Num: s("152"), Name: s("A"), HeightM: f(1), WeightKg: f(1), Types: []string{"Grass", "Ice"},
		SpawnTime: s("12:00")}
	if errs := ok.Validate(); errs != nil {
		t.Fatalf("корректная запись: %v", errs)
	}
	bad := PokemonIn{Num: s("1a2"), Types: []string{"A", "B", "C"}, SpawnTime: s("1200")}
	if errs := bad.Validate(); len(errs) != 9 {
		t.Fatalf("ожидалось 9 ошибок: %v", errs)
	}
}
