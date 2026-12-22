package main

import (
	"fmt"
	"regexp"
	"slices"
)

// Types — допустимые типы покемонов, ключ выборки GET /pokemon?type=.
var Types = []string{"Bug", "Dragon", "Electric", "Fairy", "Fighting", "Fire", "Flying", "Ghost", "Grass",
	"Ground", "Ice", "Normal", "Poison", "Psychic", "Rock", "Steel", "Water", "Dark"}

var (
	reNum  = regexp.MustCompile(`^\d{3}$`)
	reTime = regexp.MustCompile(`^\d{2}:\d{2}$`)
)

// PokemonIn — тело POST /pokemon. Обязательные поля — указатели: так отсутствие поля
// отличается от нулевого значения.
type PokemonIn struct {
	Num         *string  `json:"num"`
	Name        *string  `json:"name"`
	ImgURL      *string  `json:"img_url"`
	HeightM     *float64 `json:"height_m"`
	WeightKg    *float64 `json:"weight_kg"`
	Candy       *string  `json:"candy"`
	CandyCount  *int64   `json:"candy_count"`
	Egg         *string  `json:"egg"`
	SpawnChance float64  `json:"spawn_chance"`
	AvgSpawns   float64  `json:"avg_spawns"`
	SpawnTime   *string  `json:"spawn_time"`
	Types       []string `json:"types"`
	Weaknesses  []string `json:"weaknesses"`
}

// Pokemon — запись набора в ответах API; порядок полей тот же, что в версии на Python.
type Pokemon struct {
	Num           string   `json:"num"`
	Name          string   `json:"name"`
	ImgURL        *string  `json:"img_url"`
	HeightM       *float64 `json:"height_m"`
	WeightKg      *float64 `json:"weight_kg"`
	Candy         *string  `json:"candy"`
	CandyCount    *int64   `json:"candy_count"`
	Egg           *string  `json:"egg"`
	SpawnChance   float64  `json:"spawn_chance"`
	AvgSpawns     float64  `json:"avg_spawns"`
	SpawnTime     *string  `json:"spawn_time"`
	Types         []string `json:"types"`
	Weaknesses    []string `json:"weaknesses"`
	ID            int64    `json:"id"`
	PrevEvolution []string `json:"prev_evolution"`
	NextEvolution []string `json:"next_evolution"`
}

// FieldError — ошибка проверки одного поля, ответ 422 содержит их список.
type FieldError struct {
	Loc []string `json:"loc"`
	Msg string   `json:"msg"`
}

func body(field, format string, args ...any) FieldError {
	return FieldError{Loc: []string{"body", field}, Msg: fmt.Sprintf(format, args...)}
}

// Validate проверяет те же правила, что модель Pydantic в работе №2.
func (p *PokemonIn) Validate() []FieldError {
	var errs []FieldError
	switch {
	case p.Num == nil:
		errs = append(errs, body("num", "обязательное поле"))
	case !reNum.MatchString(*p.Num):
		errs = append(errs, body("num", "номер должен состоять из трёх цифр"))
	}
	switch {
	case p.Name == nil:
		errs = append(errs, body("name", "обязательное поле"))
	case len([]rune(*p.Name)) < 1 || len([]rune(*p.Name)) > 50:
		errs = append(errs, body("name", "длина имени от 1 до 50 символов"))
	}
	if p.ImgURL != nil && len(*p.ImgURL) > 200 {
		errs = append(errs, body("img_url", "адрес длиннее 200 символов"))
	}
	for field, v := range map[string]*float64{"height_m": p.HeightM, "weight_kg": p.WeightKg} {
		switch {
		case v == nil:
			errs = append(errs, body(field, "обязательное поле"))
		case *v <= 0:
			errs = append(errs, body(field, "значение должно быть больше 0"))
		}
	}
	if p.CandyCount != nil && *p.CandyCount < 0 {
		errs = append(errs, body("candy_count", "значение не может быть отрицательным"))
	}
	if p.SpawnChance < 0 {
		errs = append(errs, body("spawn_chance", "значение не может быть отрицательным"))
	}
	if p.AvgSpawns < 0 {
		errs = append(errs, body("avg_spawns", "значение не может быть отрицательным"))
	}
	if p.SpawnTime != nil && !reTime.MatchString(*p.SpawnTime) {
		errs = append(errs, body("spawn_time", "время в формате ЧЧ:ММ"))
	}
	if len(p.Types) < 1 || len(p.Types) > 2 {
		errs = append(errs, body("types", "нужен один или два типа"))
	}
	for i, t := range p.Types {
		if !slices.Contains(Types, t) {
			errs = append(errs, FieldError{[]string{"body", "types", fmt.Sprint(i)}, "неизвестный тип " + t})
		}
	}
	for i, t := range p.Weaknesses {
		if !slices.Contains(Types, t) {
			errs = append(errs, FieldError{[]string{"body", "weaknesses", fmt.Sprint(i)}, "неизвестный тип " + t})
		}
	}
	slices.SortStableFunc(errs, func(a, b FieldError) int { // порядок ошибок не зависит от обхода map
		return slices.Compare(a.Loc, b.Loc)
	})
	return errs
}
