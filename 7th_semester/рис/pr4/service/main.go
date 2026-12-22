// Сервис ПР4: REST API работы №2, публикующее событие о новой записи в Kafka (Publish/Subscribe).
//
// Запуск: service [-addr 127.0.0.1:8004] [-db pokedex.db] [-brokers 127.0.0.1:9092]
// Токен доступа берётся из переменной окружения API_TOKEN.
package main

import (
	"context"
	"flag"
	"log"
	"net/http"
	"os"
	"strings"
	"time"

	"ris/pr4/event"
)

func main() {
	addr := flag.String("addr", "127.0.0.1:8004", "адрес HTTP")
	dbFile := flag.String("db", "pokedex.db", "файл SQLite из работы №1")
	brokers := flag.String("brokers", "127.0.0.1:9092", "брокеры Kafka через запятую")
	flag.Parse()
	token := os.Getenv("API_TOKEN")
	if token == "" {
		token = "ris-demo-token"
	}

	store, err := OpenStore(*dbFile)
	if err != nil {
		log.Fatal(err)
	}
	pub, err := NewKafkaPublisher(strings.Split(*brokers, ","))
	if err != nil {
		log.Fatal(err)
	}
	defer pub.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	created, err := pub.EnsureTopic(ctx)
	cancel()
	switch {
	case err != nil:
		log.Printf("Топик %s не проверен: %v", event.Topic, err)
	case created:
		log.Printf("Создан топик %s, 3 партиции", event.Topic)
	default:
		log.Printf("Топик %s уже существует", event.Topic)
	}

	srv := &http.Server{Addr: *addr, Handler: (&API{store, pub, token}).Routes(), ReadHeaderTimeout: 10 * time.Second}
	log.Printf("Pokédex API слушает http://%s/api/v1, брокер %s", *addr, *brokers)
	log.Fatal(srv.ListenAndServe())
}
