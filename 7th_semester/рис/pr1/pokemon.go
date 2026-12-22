package main

import (
	"encoding/json"
	"errors"
	"fmt"
)

// Evolution — ссылка на соседнюю ступень эволюции.
type Evolution struct {
	Num  string `json:"num"`
	Name string `json:"name"`
}

// Pokemon — запись набора Pokédex. Неизвестные поля encoding/json пропускает,
// вложенные списки при сохранении разносятся по отдельным таблицам.
// Обязательные числовые поля объявлены указателями, чтобы отличить
// отсутствие поля от нулевого значения.
type Pokemon struct {
	ID            *int        `json:"id"`
	Num           string      `json:"num"`
	Name          string      `json:"name"`
	Img           string      `json:"img"`
	Type          []string    `json:"type"`
	Height        string      `json:"height"`
	Weight        string      `json:"weight"`
	Candy         string      `json:"candy"`
	CandyCount    *int        `json:"candy_count"`
	Egg           string      `json:"egg"`
	SpawnChance   *float64    `json:"spawn_chance"`
	AvgSpawns     *float64    `json:"avg_spawns"`
	SpawnTime     string      `json:"spawn_time"`
	Multipliers   []float64   `json:"multipliers"`
	Weaknesses    []string    `json:"weaknesses"`
	PrevEvolution []Evolution `json:"prev_evolution"`
	NextEvolution []Evolution `json:"next_evolution"`
}

// Pokedex — корневой объект файла: {"pokemon": [...]}.
type Pokedex struct {
	Pokemon []Pokemon `json:"pokemon"`
}

// ErrData помечает ошибки содержимого документа (код завершения 2).
var ErrData = errors.New("некорректный JSON")

// Parse разбирает документ и проверяет обязательные поля каждой записи.
func Parse(data []byte) ([]Pokemon, error) {
	var dex Pokedex
	if err := json.Unmarshal(data, &dex); err != nil {
		return nil, fmt.Errorf("%w: %v", ErrData, err)
	}
	if len(dex.Pokemon) == 0 {
		return nil, fmt.Errorf("%w: в документе нет массива pokemon", ErrData)
	}
	for i, p := range dex.Pokemon {
		if err := p.validate(); err != nil {
			return nil, fmt.Errorf("%w: запись %d: %v", ErrData, i+1, err)
		}
	}
	return dex.Pokemon, nil
}

func (p Pokemon) validate() error {
	switch {
	case p.ID == nil:
		return errors.New("нет поля id")
	case p.Num == "" || p.Name == "":
		return errors.New("нет поля num или name")
	case p.SpawnChance == nil || p.AvgSpawns == nil:
		return fmt.Errorf("%s: нет поля spawn_chance или avg_spawns", p.Num)
	}
	return nil
}
