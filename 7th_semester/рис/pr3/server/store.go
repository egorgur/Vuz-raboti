package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"log"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"syscall"
	"time"

	"ris/pr3/soap"
)

// Store — журнал файлов в памяти, каталог хранения и пул обработчиков.
type Store struct {
	dir     string
	quota   int64
	started time.Time
	jobs    chan job
	http    *http.Client

	mu    sync.Mutex
	files []*soap.FileInfo
	last  map[string]*soap.FileInfo
	used  int64 // байты принятых файлов и файлов, место под которые уже зарезервировано
	seq   int
}

type job struct {
	info     *soap.FileInfo
	data     []byte
	callback string
}

func NewStore(dir string, quota int64, workers int) (*Store, error) {
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return nil, err
	}
	s := &Store{
		dir: dir, quota: quota, started: time.Now(),
		jobs: make(chan job, 64),
		http: &http.Client{Timeout: 5 * time.Second},
		last: map[string]*soap.FileInfo{},
	}
	for range workers {
		go s.worker()
	}
	return s, nil
}

// Accept регистрирует файл со статусом PROCESSING и ставит проверку в очередь.
func (s *Store) Accept(owner, name string, a *soap.Attachment, callback string) string {
	s.mu.Lock()
	s.seq++
	info := &soap.FileInfo{
		UploadID: "U" + strconv.Itoa(s.seq), Owner: owner, FileName: name, Size: a.Size,
		Status: "PROCESSING", ReceivedAt: time.Now().UTC().Format(time.RFC3339Nano),
	}
	s.files = append(s.files, info)
	s.last[owner] = info
	s.mu.Unlock()
	log.Printf("Принят %s %s от %s, %d байт", info.UploadID, name, owner, a.Size)
	s.jobs <- job{info, a.Data, callback}
	return info.UploadID
}

func (s *Store) worker() {
	for j := range s.jobs {
		s.process(j)
	}
}

func (s *Store) process(j job) {
	info := j.info // FileName и Size после создания не меняются, их можно читать без блокировки
	s.mu.Lock()
	reason := Verdict(info.FileName, info.Size, j.data, freeSpace(s.dir), s.used, s.quota)
	reserved := reason == ""
	if reserved {
		s.used += info.Size // резерв места, чтобы два обработчика не превысили квоту вместе
	}
	s.mu.Unlock()

	if reason == "" {
		name := info.UploadID + "_" + strings.NewReplacer(`/`, "_", `\`, "_", ":", "_").Replace(info.FileName)
		if err := os.WriteFile(filepath.Join(s.dir, name), j.data, 0o644); err != nil {
			reason = "ошибка записи: " + err.Error()
		}
	}

	s.mu.Lock()
	if reason == "" {
		info.Status = "ACCEPTED"
	} else {
		if reserved {
			s.used -= info.Size // запись не удалась: резерв снимается
		}
		info.Status, info.Reason = "REJECTED", reason
	}
	snapshot := *info
	s.mu.Unlock()

	if reason == "" {
		log.Printf("Итог %s: ACCEPTED", info.UploadID)
	} else {
		log.Printf("Итог %s: REJECTED (%s)", info.UploadID, reason)
	}
	s.notify(snapshot, j.callback)
}

// Verdict — причина отклонения файла или пустая строка, если файл можно принять.
func Verdict(name string, size int64, data []byte, free, used, quota int64) string {
	switch {
	case size > soap.MaxFileSize:
		return "размер файла превышает 3 МБ"
	case size == 0:
		return "файл пустой"
	case strings.Contains(strings.ToLower(name), "ж"):
		return "имя файла содержит букву Ж"
	case json.Valid(data): // весь файл — один JSON-документ, без текста после него
		return "файл содержит только валидный JSON"
	case free < size || used+size > quota:
		return "нет места для хранения"
	}
	return ""
}

func freeSpace(dir string) int64 {
	var st syscall.Statfs_t
	if err := syscall.Statfs(dir, &st); err != nil {
		return 0
	}
	return int64(st.Bavail) * st.Bsize
}

// notify отправляет итог проверки POST-запросом с JSON на адрес, указанный клиентом.
func (s *Store) notify(info soap.FileInfo, url string) {
	if strings.TrimSpace(url) == "" {
		return
	}
	var reason *string
	if info.Reason != "" {
		reason = &info.Reason
	}
	body, _ := json.Marshal(struct {
		UploadID string  `json:"uploadId"`
		FileName string  `json:"fileName"`
		Status   string  `json:"status"`
		Reason   *string `json:"reason"`
	}{info.UploadID, info.FileName, info.Status, reason})
	resp, err := s.http.Post(url, "application/json; charset=utf-8", bytes.NewReader(body))
	if err != nil {
		log.Printf("Не удалось уведомить %s: %v", url, err)
		return
	}
	resp.Body.Close()
	log.Printf("Уведомление %s отправлено на %s, ответ %d", info.UploadID, url, resp.StatusCode)
}

// Last — копия сведений о последнем файле пользователя.
func (s *Store) Last(owner string) (soap.FileInfo, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if f, ok := s.last[owner]; ok {
		return *f, true
	}
	return soap.FileInfo{}, false
}

// CSV — выгрузка журнала файлов; разделитель «;», как в исходной версии.
func (s *Store) CSV() []byte {
	s.mu.Lock()
	defer s.mu.Unlock()
	var b strings.Builder
	b.WriteString("upload_id;owner;file_name;size;status;reason;received_at\n")
	for _, f := range s.files {
		fmt.Fprintf(&b, "%s;%s;%s;%d;%s;%s;%s\n", f.UploadID, f.Owner, csvField(f.FileName), f.Size,
			f.Status, f.Reason, f.ReceivedAt)
	}
	return []byte(b.String())
}

// csvField берёт в кавычки поле с разделителем, кавычкой или переводом строки (RFC 4180).
func csvField(s string) string {
	if strings.ContainsAny(s, ";\"\r\n") {
		return `"` + strings.ReplaceAll(s, `"`, `""`) + `"`
	}
	return s
}

func (s *Store) Uptime() soap.UptimeInfo {
	return soap.UptimeInfo{
		StartedAt:     s.started.UTC().Format(time.RFC3339Nano),
		UptimeSeconds: int64(time.Since(s.started).Seconds()),
		Status:        "READY",
	}
}
