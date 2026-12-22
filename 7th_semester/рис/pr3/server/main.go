// Служба накопления файлов FileStoreService (SOAP 1.1, WSDL, MTOM).
//
// Запуск: server [-addr localhost:8090] [-path /filestore] [-quota байт] [-storage каталог]
package main

import (
	"flag"
	"log"
	"net/http"
	"time"
)

func main() {
	addr := flag.String("addr", "localhost:8090", "адрес и порт HTTP")
	path := flag.String("path", "/filestore", "путь точки доступа")
	quota := flag.Int64("quota", 50<<20, "квота хранилища в байтах")
	dir := flag.String("storage", "storage", "каталог для принятых файлов")
	flag.Parse()

	store, err := NewStore(*dir, *quota, 2)
	if err != nil {
		log.Fatal(err)
	}
	mux := http.NewServeMux()
	mux.Handle(*path, &Handler{store})
	srv := &http.Server{
		Addr:              *addr,
		Handler:           mux,
		ReadHeaderTimeout: 10 * time.Second,
		ReadTimeout:       2 * time.Minute,
	}
	log.Printf("Служба опубликована: http://%s%s?wsdl, квота %d байт", *addr, *path, *quota)
	log.Fatal(srv.ListenAndServe())
}
