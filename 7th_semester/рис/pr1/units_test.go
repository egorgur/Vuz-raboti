package main

import (
	"errors"
	"testing"
)

func TestNumber(t *testing.T) {
	v, err := Number("0.71 m", "m")
	if err != nil || v == nil || *v != 0.71 {
		t.Fatalf("0.71 m: %v %v", v, err)
	}
	if v, err := Number("  ", "kg"); err != nil || v != nil {
		t.Fatalf("пустая строка должна давать NULL: %v %v", v, err)
	}
	if _, err := Number("6.9 lb", "kg"); err == nil {
		t.Fatal("чужая единица должна давать ошибку")
	}
	if _, err := Number("abc kg", "kg"); err == nil {
		t.Fatal("не число должно давать ошибку")
	}
}

func TestParse(t *testing.T) {
	good := `{"pokemon":[{"id":1,"num":"001","name":"Bulbasaur","spawn_chance":0.69,"avg_spawns":69,
		"type":["Grass"],"extra_field":true}]}`
	list, err := Parse([]byte(good))
	if err != nil || len(list) != 1 || *list[0].ID != 1 {
		t.Fatalf("корректный документ: %v %v", list, err)
	}
	for name, doc := range map[string]string{
		"битый JSON":          `{"pokemon":[`,
		"нет массива":         `{"emoji":"x"}`,
		"нет id":              `{"pokemon":[{"num":"001","name":"A","spawn_chance":1,"avg_spawns":1}]}`,
		"нет spawn_chance":    `{"pokemon":[{"id":1,"num":"001","name":"A","avg_spawns":1}]}`,
		"строка вместо числа": `{"pokemon":[{"id":"1","num":"001","name":"A","spawn_chance":1,"avg_spawns":1}]}`,
	} {
		if _, err := Parse([]byte(doc)); !errors.Is(err, ErrData) {
			t.Errorf("%s: ожидалась ErrData, получено %v", name, err)
		}
	}
}
