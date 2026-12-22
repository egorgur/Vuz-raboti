package main

import (
	"fmt"
	"io"
	"net"
	"net/http"
	"time"
)

const maxBody = 50 << 20 // защита от неожиданно большого ответа, 50 МБ

// Downloader скачивает документ по URL стандартным net/http.
type Downloader struct {
	client *http.Client
	log    *Logger
}

func NewDownloader() *Downloader {
	return &Downloader{
		client: &http.Client{
			Timeout: 30 * time.Second, // весь запрос; перенаправления клиент выполняет сам
			Transport: &http.Transport{
				Proxy:       http.ProxyFromEnvironment,
				DialContext: (&net.Dialer{Timeout: 15 * time.Second}).DialContext,
			},
		},
		log: NewLogger("Downloader"),
	}
}

func (d *Downloader) Download(url string) ([]byte, error) {
	d.log.Info("Запрос GET %s", url)
	start := time.Now()
	req, err := http.NewRequest(http.MethodGet, url, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Accept", "application/json")
	resp, err := d.client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		d.log.Error("Сервер вернул код %d", resp.StatusCode)
		return nil, fmt.Errorf("HTTP %d", resp.StatusCode)
	}
	body, err := io.ReadAll(io.LimitReader(resp.Body, maxBody+1))
	if err != nil {
		return nil, err
	}
	if len(body) > maxBody {
		return nil, fmt.Errorf("ответ больше %d байт", maxBody)
	}
	d.log.Info("Получен ответ 200, %d байт за %d мс", len(body), time.Since(start).Milliseconds())
	return body, nil
}
