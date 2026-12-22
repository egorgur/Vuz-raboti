// Приложение-подписчик ПР4: следит за событиями сервиса через Kafka.
//
// Запуск: subscriber [-api URL] [-brokers 127.0.0.1:9092] ИМЯ
// Команды: h — история событий с момента запуска, l — последняя запись из сервиса, q — выход.
package main

import (
	"bufio"
	"bytes"
	"context"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"net/http"
	"os"
	"slices"
	"strings"
	"sync"
	"time"

	"github.com/twmb/franz-go/pkg/kgo"

	"ris/pr4/event"
)

type received struct {
	event.Event
	At time.Time
}

type subscriber struct {
	name, api, token string

	mu      sync.Mutex
	history []received
}

func main() {
	api := flag.String("api", "http://127.0.0.1:8004/api/v1", "адрес REST API сервиса")
	brokers := flag.String("brokers", "127.0.0.1:9092", "брокеры Kafka через запятую")
	flag.Parse()
	name := flag.Arg(0)
	if name == "" {
		name = "sub"
	}
	token := os.Getenv("API_TOKEN")
	if token == "" {
		token = "ris-demo-token"
	}
	s := &subscriber{name: name, api: *api, token: token}

	started := time.Now()
	cl, err := kgo.NewClient(
		kgo.SeedBrokers(strings.Split(*brokers, ",")...),
		// Своя группа у каждого экземпляра: каждый подписчик получает все события (pub/sub).
		kgo.ConsumerGroup(name+"-"+randomSuffix()),
		kgo.ConsumeTopics(event.Topic),
		// Новая группа начинает с первого события, записанного не раньше запуска подписчика,
		// поэтому событие, пришедшее до назначения партиций, не теряется.
		kgo.ConsumeResetOffset(kgo.NewOffset().AfterMilli(started.UnixMilli())),
		kgo.OnPartitionsAssigned(func(_ context.Context, _ *kgo.Client, m map[string][]int32) {
			parts := slices.Clone(m[event.Topic])
			slices.Sort(parts)
			s.printf("подписан на %s, партиции %s", event.Topic, list(parts))
		}),
	)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	ctx, cancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	go func() { s.listen(ctx, cl); close(done) }()

	in := bufio.NewScanner(os.Stdin)
loop:
	for in.Scan() {
		switch strings.TrimSpace(in.Text()) {
		case "h":
			s.showHistory()
		case "l":
			s.lastRecord()
		case "q":
			break loop
		}
	}
	cancel()
	<-done
	cl.Close() // выход из группы
}

func (s *subscriber) listen(ctx context.Context, cl *kgo.Client) {
	for {
		fetches := cl.PollFetches(ctx)
		if ctx.Err() != nil || fetches.IsClientClosed() {
			return
		}
		fetches.EachError(func(t string, p int32, err error) {
			s.printf("ошибка чтения %s/%d: %v", t, p, err)
		})
		fetches.EachRecord(func(r *kgo.Record) {
			var ev event.Event
			if err := json.Unmarshal(r.Value, &ev); err != nil {
				s.printf("пропущено сообщение не в формате события (offset %d)", r.Offset)
				return
			}
			s.mu.Lock()
			s.history = append(s.history, received{ev, time.Now()})
			s.mu.Unlock()
			s.printf("событие %s: %s %s (partition %d, offset %d)", ev.Event, ev.Num, ev.Name, r.Partition, r.Offset)
		})
	}
}

func (s *subscriber) showHistory() {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.printf("история (%d):", len(s.history))
	for i, e := range s.history {
		fmt.Printf("    %d. %s %s %s %s\n", i+1, e.At.Format("15:04:05"), e.Event.Event, e.Num, e.Name)
	}
}

// lastRecord запрашивает у сервиса запись из последнего события истории и печатает все её поля.
func (s *subscriber) lastRecord() {
	s.mu.Lock()
	if len(s.history) == 0 {
		s.mu.Unlock()
		s.printf("событий ещё не было")
		return
	}
	num := s.history[len(s.history)-1].Num
	s.mu.Unlock()

	req, _ := http.NewRequest(http.MethodGet, s.api+"/pokemon/"+num, nil)
	req.Header.Set("Authorization", "Bearer "+s.token)
	resp, err := (&http.Client{Timeout: 5 * time.Second}).Do(req)
	if err != nil {
		s.printf("сервис недоступен: %v", err)
		return
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if resp.StatusCode != http.StatusOK {
		s.printf("сервис ответил %d: %s", resp.StatusCode, bytes.TrimSpace(body))
		return
	}
	s.printf("последняя запись из сервиса:")
	if err := printFields(body); err != nil {
		s.printf("ответ не разобран: %v", err)
	}
}

// printFields печатает поля JSON-объекта в том порядке, в каком их прислал сервис.
func printFields(body []byte) error {
	d := json.NewDecoder(bytes.NewReader(body))
	if t, err := d.Token(); err != nil || t != json.Delim('{') {
		return fmt.Errorf("ожидался объект JSON")
	}
	for d.More() {
		key, err := d.Token()
		if err != nil {
			return err
		}
		var v json.RawMessage
		if err := d.Decode(&v); err != nil {
			return err
		}
		fmt.Printf("    %s: %s\n", key, v)
	}
	return nil
}

func (s *subscriber) printf(format string, args ...any) {
	fmt.Printf("[%s] %s\n", s.name, fmt.Sprintf(format, args...))
}

func list(parts []int32) string {
	s := make([]string, len(parts))
	for i, p := range parts {
		s[i] = fmt.Sprint(p)
	}
	return "[" + strings.Join(s, ", ") + "]"
}

func randomSuffix() string {
	b := make([]byte, 3)
	rand.Read(b)
	return hex.EncodeToString(b)
}
