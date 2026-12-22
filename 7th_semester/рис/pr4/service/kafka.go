package main

import (
	"context"
	"errors"
	"time"

	"github.com/twmb/franz-go/pkg/kadm"
	"github.com/twmb/franz-go/pkg/kerr"
	"github.com/twmb/franz-go/pkg/kgo"

	"ris/pr4/event"
)

// KafkaPublisher — производитель Kafka на franz-go.
type KafkaPublisher struct{ cl *kgo.Client }

func NewKafkaPublisher(brokers []string) (*KafkaPublisher, error) {
	cl, err := kgo.NewClient(
		kgo.SeedBrokers(brokers...),
		kgo.RequiredAcks(kgo.AllISRAcks()),       // запись подтверждают все синхронные реплики
		kgo.RecordDeliveryTimeout(5*time.Second), // недоставленное за 5 с событие считается потерянным
		kgo.ProducerLinger(0),                    // событие уходит сразу, без накопления пакета
		kgo.DefaultProduceTopic(event.Topic),
		// Идемпотентный производитель не снимает запись, уже отправленную брокеру, пока не получит ответ,
		// и при остановленном брокере повторяет её бесконечно. Без идемпотентности тайм-аут и отмена
		// контекста работают всегда; плата — возможный дубликат события при повторе (at-least-once).
		kgo.DisableIdempotentWrite(),
	)
	if err != nil {
		return nil, err
	}
	return &KafkaPublisher{cl}, nil
}

// EnsureTopic создаёт топик с тремя партициями, если его ещё нет.
func (p *KafkaPublisher) EnsureTopic(ctx context.Context) (created bool, err error) {
	resp, err := kadm.NewClient(p.cl).CreateTopic(ctx, 3, 1, nil, event.Topic)
	switch {
	case err == nil && resp.Err == nil:
		return true, nil
	case err == nil && errors.Is(resp.Err, kerr.TopicAlreadyExists):
		return false, nil
	case err == nil:
		return false, resp.Err
	}
	return false, err
}

// Publish отправляет событие с ключом key (номер записи) и ждёт подтверждения брокера,
// но не дольше срока ctx: обработчик HTTP не должен держать транзакцию из-за брокера.
func (p *KafkaPublisher) Publish(ctx context.Context, key string, value []byte) error {
	done := make(chan error, 1)
	p.cl.Produce(ctx, &kgo.Record{Key: []byte(key), Value: value}, func(_ *kgo.Record, err error) { done <- err })
	select {
	case err := <-done:
		return err
	case <-ctx.Done():
		return ctx.Err()
	}
}

func (p *KafkaPublisher) Close() { p.cl.Close() }
