package main

import (
	"context"
	"crypto/subtle"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"net/http"
	"slices"
	"strconv"
	"strings"
	"time"

	"ris/pr4/event"
)

// Publisher публикует событие в брокер и ждёт подтверждения.
type Publisher interface {
	Publish(ctx context.Context, key string, value []byte) error
}

// API — REST API работы №2 с публикацией событий о новых записях.
type API struct {
	store *Store
	pub   Publisher
	token string
}

func (a *API) Routes() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/v1/pokemon/count", a.count)
	mux.HandleFunc("GET /api/v1/pokemon/last-update", a.lastUpdate)
	mux.HandleFunc("GET /api/v1/pokemon", a.byType)
	mux.HandleFunc("GET /api/v1/pokemon/{num}", a.getOne)
	mux.HandleFunc("POST /api/v1/pokemon", a.create)
	return a.auth(logRequests(mux))
}

// auth пропускает только запросы с заголовком Authorization: Bearer <токен>.
func (a *API) auth(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		tok, ok := strings.CutPrefix(r.Header.Get("Authorization"), "Bearer ")
		if !ok || subtle.ConstantTimeCompare([]byte(tok), []byte(a.token)) != 1 {
			w.Header().Set("WWW-Authenticate", "Bearer")
			problem(w, http.StatusUnauthorized, "Неверный или отсутствующий токен")
			log.Printf("%s %s %s 401", r.RemoteAddr, r.Method, r.URL.Path)
			return
		}
		next.ServeHTTP(w, r)
	})
}

type statusWriter struct {
	http.ResponseWriter
	status int
}

func (s *statusWriter) WriteHeader(code int) { s.status = code; s.ResponseWriter.WriteHeader(code) }

func logRequests(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		sw := &statusWriter{w, http.StatusOK}
		next.ServeHTTP(sw, r)
		log.Printf("%s %s %s %d", r.RemoteAddr, r.Method, r.URL.RequestURI(), sw.status)
	})
}

func (a *API) count(w http.ResponseWriter, r *http.Request) {
	n, err := a.store.Count(r.Context())
	if err != nil {
		internal(w, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]int64{"count": n})
}

func (a *API) lastUpdate(w http.ResponseWriter, r *http.Request) {
	v, err := a.store.LastUpdate(r.Context())
	if err != nil {
		internal(w, err)
		return
	}
	writeJSON(w, http.StatusOK, map[string]string{"updated_at": v})
}

func (a *API) byType(w http.ResponseWriter, r *http.Request) {
	q := r.URL.Query()
	var errs []FieldError
	typ := q.Get("type")
	if !slices.Contains(Types, typ) {
		errs = append(errs, FieldError{[]string{"query", "type"}, "ожидается один из типов: " + strings.Join(Types, ", ")})
	}
	limit, ok := intParam(q.Get("limit"), 50, 1, 200)
	if !ok {
		errs = append(errs, FieldError{[]string{"query", "limit"}, "целое число от 1 до 200"})
	}
	offset, ok := intParam(q.Get("offset"), 0, 0, 1<<31-1)
	if !ok {
		errs = append(errs, FieldError{[]string{"query", "offset"}, "целое неотрицательное число"})
	}
	if errs != nil {
		writeJSON(w, http.StatusUnprocessableEntity, map[string]any{"detail": errs})
		return
	}
	list, err := a.store.ByType(r.Context(), typ, limit, offset)
	if err != nil {
		internal(w, err)
		return
	}
	writeJSON(w, http.StatusOK, list)
}

func intParam(s string, def, lo, hi int) (int, bool) {
	if s == "" {
		return def, true
	}
	v, err := strconv.Atoi(s)
	return v, err == nil && v >= lo && v <= hi
}

func (a *API) getOne(w http.ResponseWriter, r *http.Request) {
	num := r.PathValue("num")
	p, err := a.store.ByNum(r.Context(), num)
	switch {
	case err != nil:
		internal(w, err)
	case p == nil:
		problem(w, http.StatusNotFound, fmt.Sprintf("Покемон %s не найден", num))
	default:
		writeJSON(w, http.StatusOK, p)
	}
}

// errBroker — брокер не подтвердил событие, вставка отменена (ответ 503).
var errBroker = errors.New("брокер не подтвердил событие")

func (a *API) create(w http.ResponseWriter, r *http.Request) {
	var in PokemonIn
	if err := json.NewDecoder(http.MaxBytesReader(w, r.Body, 1<<20)).Decode(&in); err != nil {
		writeJSON(w, http.StatusUnprocessableEntity, map[string]any{
			"detail": []FieldError{{[]string{"body"}, "некорректный JSON: " + err.Error()}}})
		return
	}
	if errs := in.Validate(); errs != nil {
		writeJSON(w, http.StatusUnprocessableEntity, map[string]any{"detail": errs})
		return
	}
	p, err := a.store.Create(r.Context(), &in, func(id int64) error {
		ev, _ := json.Marshal(event.Event{Event: event.Created, ID: id, Num: *in.Num, Name: *in.Name,
			CreatedAt: time.Now().UTC().Format(time.RFC3339)})
		ctx, cancel := context.WithTimeout(r.Context(), 5*time.Second)
		defer cancel()
		if err := a.pub.Publish(ctx, *in.Num, ev); err != nil {
			log.Printf("Событие %s %s не опубликовано: %v", event.Created, *in.Num, err)
			return errBroker
		}
		log.Printf("Опубликовано %s %s %s", event.Created, *in.Num, *in.Name)
		return nil
	})
	switch {
	case errors.Is(err, ErrExists):
		problem(w, http.StatusConflict, fmt.Sprintf("Покемон с номером %s уже существует", *in.Num))
	case errors.Is(err, errBroker):
		problem(w, http.StatusServiceUnavailable, "Брокер сообщений недоступен")
	case err != nil:
		internal(w, err)
	default:
		writeJSON(w, http.StatusCreated, p)
	}
}

func writeJSON(w http.ResponseWriter, status int, v any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	json.NewEncoder(w).Encode(v)
}

func problem(w http.ResponseWriter, status int, detail string) {
	writeJSON(w, status, map[string]string{"detail": detail})
}

func internal(w http.ResponseWriter, err error) {
	log.Printf("Внутренняя ошибка: %v", err)
	problem(w, http.StatusInternalServerError, "Внутренняя ошибка сервера")
}
