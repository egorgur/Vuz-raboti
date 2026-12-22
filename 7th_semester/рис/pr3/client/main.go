// Демонстрационный клиент службы FileStoreService.
//
// Запуск: client [-wsdl URL] [-dump] логин пароль [порт уведомлений|none] [файл ...]
// Без файлов в аргументах путь запрашивается у пользователя.
package main

import (
	"bufio"
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"time"

	"ris/pr3/soap"
)

var operations = []string{"uploadFile", "getLastFileInfo", "listFilesCsv", "getUptime"}

func main() {
	wsdlURL := flag.String("wsdl", "http://localhost:8090/filestore?wsdl", "адрес WSDL службы")
	dumpFlag := flag.Bool("dump", false, "печатать HTTP-сообщения SOAP")
	flag.Usage = func() {
		fmt.Fprintln(os.Stderr, "client [-wsdl URL] [-dump] логин пароль [порт|none] [файл ...]")
		flag.PrintDefaults()
	}
	flag.Parse()
	args := flag.Args()
	if len(args) < 2 {
		flag.Usage()
		os.Exit(2)
	}
	portArg := "9091"
	if len(args) > 2 {
		portArg = args[2]
	}
	var files []string
	if len(args) > 3 {
		files = args[3:]
	}
	if !run(*wsdlURL, *dumpFlag, args[0], args[1], portArg, files) {
		os.Exit(1)
	}
}

func run(wsdlURL string, dumpOn bool, login, password, portArg string, files []string) bool {
	httpc := &http.Client{Timeout: 30 * time.Second}

	// 1. Проверка доступности: WSDL отдаётся, в нём есть все операции и адрес службы
	info, err := fetchWSDL(httpc, wsdlURL)
	if err != nil {
		fmt.Println("Сервер недоступен:", err)
		return false
	}
	fmt.Printf("[1] WSDL доступен: %s, служба %s, адрес %s\n", wsdlURL, info.Service, info.Address)

	// 2. Аутентификация: логин и пароль уходят в заголовке HTTP Basic
	c := &Client{endpoint: info.Address, login: login, password: password, http: httpc, dump: dumpOn}
	up, err := c.GetUptime()
	if err != nil {
		fmt.Println("[2] Аутентификация не пройдена:", err)
		return false
	}
	if up.Status != "READY" {
		fmt.Println("[2] Сервер не готов, статус", up.Status)
		return false
	}
	fmt.Printf("[2] Вход выполнен как %s, сервер %s, аптайм %d с с %s\n", login, up.Status, up.UptimeSeconds, up.StartedAt)

	// 4. Собственный веб-сервер для уведомлений и проверка, что он принимает запросы
	inbox := make(chan string, 16)
	callback := ""
	if portArg != "none" {
		stop, url, err := startNotifyServer(portArg, inbox)
		switch {
		case err != nil:
			fmt.Println("[4] Сервер уведомлений не запущен:", err, "- будет опрос")
		case !selfCheck(url):
			fmt.Println("[4] Сервер уведомлений не отвечает, будет опрос")
			stop()
		default:
			callback = url
			defer stop()
			fmt.Println("[4] Сервер уведомлений слушает", url)
		}
	} else {
		fmt.Println("[4] Сервер уведомлений не запущен, результат будет получен опросом")
	}

	// 3. Выбор файла пользователем: из аргументов или с консоли
	next := fileSource(files)
	for {
		path, ok := next()
		if !ok {
			break
		}
		st, err := os.Stat(path)
		if err != nil || !st.Mode().IsRegular() {
			fmt.Println("Файл не найден:", path)
			continue
		}
		name := filepath.Base(path)
		id, err := c.UploadFile(path, name, callback)
		if err != nil {
			fmt.Println("[3] Ошибка отправки:", err)
			continue
		}
		fmt.Printf("[3] Отправлен %s (%d байт), id %s\n", name, st.Size(), id)
		if note, ok := waitNote(inbox, id, callback != "", 5*time.Second); ok {
			fmt.Println("[4] Уведомление от сервера:", note)
			continue
		}
		// 5. Уведомление не пришло: проактивная проверка через getLastFileInfo
		fi, err := poll(c, id)
		if err != nil {
			fmt.Println("[5] Опрос не удался:", err)
			continue
		}
		fmt.Println("[5] Уведомление не пришло, опрос getLastFileInfo:", fi)
	}

	// 6. Файлы всех пользователей
	csv, ct, err := c.ListFilesCsv()
	if err != nil {
		fmt.Println("[6] Список файлов не получен:", err)
		return false
	}
	fmt.Printf("[6] Файлы на сервере (CSV, %s):\n%s", ct, csv)
	return true
}

func fetchWSDL(c *http.Client, url string) (*soap.WSDLInfo, error) {
	resp, err := c.Get(url)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("WSDL вернул %d", resp.StatusCode)
	}
	data, err := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if err != nil {
		return nil, err
	}
	info, err := soap.ParseWSDL(data)
	if err != nil {
		return nil, fmt.Errorf("WSDL не разобран: %v", err)
	}
	for _, op := range operations {
		if !slices.Contains(info.Operations, op) {
			return nil, fmt.Errorf("в WSDL нет операции %s", op)
		}
	}
	return info, nil
}

// startNotifyServer поднимает HTTP-сервер с обработчиком /notify на локальном интерфейсе.
func startNotifyServer(port string, inbox chan<- string) (stop func(), url string, err error) {
	ln, err := net.Listen("tcp", "127.0.0.1:"+port)
	if err != nil {
		return nil, "", err
	}
	mux := http.NewServeMux()
	mux.HandleFunc("POST /notify", func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(io.LimitReader(r.Body, 64<<10))
		w.WriteHeader(http.StatusNoContent)
		if len(body) > 0 {
			select {
			case inbox <- string(body):
			default: // очередь переполнена: результат будет получен опросом
			}
		}
	})
	srv := &http.Server{Handler: mux, ReadHeaderTimeout: 5 * time.Second}
	go srv.Serve(ln)
	stop = func() {
		ctx, cancel := context.WithTimeout(context.Background(), time.Second)
		defer cancel()
		srv.Shutdown(ctx)
	}
	return stop, "http://localhost:" + port + "/notify", nil
}

// selfCheck — пустой POST на собственный адрес: если ответа 204 нет, служба тоже не сможет уведомить.
func selfCheck(url string) bool {
	c := &http.Client{Timeout: time.Second}
	resp, err := c.Post(url, "application/json", nil)
	if err != nil {
		return false
	}
	resp.Body.Close()
	return resp.StatusCode == http.StatusNoContent
}

// waitNote ждёт уведомление о загрузке id; чужие и опоздавшие уведомления пропускаются.
func waitNote(inbox <-chan string, id string, enabled bool, timeout time.Duration) (string, bool) {
	if !enabled {
		return "", false
	}
	deadline := time.After(timeout)
	for {
		select {
		case note := <-inbox:
			var n struct {
				UploadID string `json:"uploadId"`
			}
			if json.Unmarshal([]byte(note), &n) == nil && n.UploadID == id {
				return note, true
			}
		case <-deadline:
			return "", false
		}
	}
}

// poll опрашивает getLastFileInfo, пока загрузка id в статусе PROCESSING (не дольше 30 с).
func poll(c *Client, id string) (*soap.FileInfo, error) {
	for start := time.Now(); ; time.Sleep(300 * time.Millisecond) {
		fi, err := c.GetLastFileInfo()
		if err != nil {
			return nil, err
		}
		if fi == nil {
			return nil, fmt.Errorf("служба не знает о загрузках пользователя")
		}
		if fi.UploadID != id || fi.Status != "PROCESSING" || time.Since(start) > 30*time.Second {
			return fi, nil
		}
	}
}

// fileSource возвращает пути из аргументов, а без них спрашивает пользователя.
func fileSource(files []string) func() (string, bool) {
	if len(files) > 0 {
		i := 0
		return func() (string, bool) {
			if i == len(files) {
				return "", false
			}
			i++
			return files[i-1], true
		}
	}
	in := bufio.NewScanner(os.Stdin)
	return func() (string, bool) {
		fmt.Print("Путь к файлу (пусто - завершить): ")
		if !in.Scan() {
			return "", false
		}
		p := strings.TrimSpace(in.Text())
		return p, p != ""
	}
}
