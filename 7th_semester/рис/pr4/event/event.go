// Package event — формат события, общий для сервиса (издателя) и подписчиков.
package event

// Topic — топик Kafka с событиями набора Pokédex.
const Topic = "pokedex.events"

// Created — тип события о новой записи.
const Created = "pokemon.created"

// Event — тело сообщения в формате JSON; ключ сообщения — номер записи (num).
type Event struct {
	Event     string `json:"event"`
	ID        int64  `json:"id"`
	Num       string `json:"num"`
	Name      string `json:"name"`
	CreatedAt string `json:"created_at"`
}
