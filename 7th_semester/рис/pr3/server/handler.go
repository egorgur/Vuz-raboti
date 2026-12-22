package main

import (
	"bytes"
	"crypto/subtle"
	"encoding/base64"
	"log"
	"net/http"

	"ris/pr3/soap"
)

const maxRequest = 64 << 20 // предел тела запроса; файлы больше 3 МБ отклоняются уже после подсчёта

var users = map[string]string{"alice": "alice-pass", "bob": "bob-pass"}

// Handler — точка доступа службы: GET ?wsdl отдаёт описание, POST принимает сообщения SOAP.
type Handler struct{ store *Store }

// request — содержимое SOAP Body: заполнено ровно одно поле, по нему выбирается операция.
type request struct {
	Upload *struct {
		FileName    string      `xml:"fileName"`
		Content     soap.Binary `xml:"content"`
		CallbackURL string      `xml:"callbackUrl"`
	} `xml:"http://ris.sfu.ru/filestore uploadFile"`
	LastFileInfo *struct{} `xml:"http://ris.sfu.ru/filestore getLastFileInfo"`
	ListFilesCsv *struct{} `xml:"http://ris.sfu.ru/filestore listFilesCsv"`
	GetUptime    *struct{} `xml:"http://ris.sfu.ru/filestore getUptime"`
}

func (h *Handler) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	switch {
	case r.Method == http.MethodGet && r.URL.Query().Has("wsdl"):
		w.Header().Set("Content-Type", "text/xml; charset=utf-8")
		w.Write(soap.WSDL("http://" + r.Host + r.URL.Path))
	case r.Method == http.MethodPost:
		h.soap(w, r)
	default:
		http.Error(w, "Описание службы: "+r.URL.Path+"?wsdl", http.StatusMethodNotAllowed)
	}
}

func (h *Handler) soap(w http.ResponseWriter, r *http.Request) {
	// Доступ проверяется до чтения тела, чтобы не принимать файл от чужого клиента.
	user, ok := authorize(r)
	if !ok {
		log.Printf("Отклонён вызов без верных учётных данных с %s", r.RemoteAddr)
		w.Header().Set("WWW-Authenticate", `Basic realm="filestore"`)
		fault(w, "Client", "Unauthorized: нужна HTTP Basic аутентификация")
		return
	}
	msg, err := soap.ReadMessage(r.Header.Get("Content-Type"), http.MaxBytesReader(w, r.Body, maxRequest),
		soap.MaxFileSize)
	if err != nil {
		fault(w, "Client", "Некорректное сообщение: "+err.Error())
		return
	}
	var req request
	if err := soap.DecodeBody(msg.Root, &req); err != nil {
		fault(w, "Client", err.Error())
		return
	}

	switch {
	case req.Upload != nil:
		if req.Upload.FileName == "" {
			fault(w, "Client", "Не указано имя файла")
			return
		}
		a, err := req.Upload.Content.Resolve(msg)
		if err != nil {
			fault(w, "Client", err.Error())
			return
		}
		id := h.store.Accept(user, req.Upload.FileName, a, req.Upload.CallbackURL)
		reply(w, msg.MTOM, soap.Op("uploadFileResponse", soap.Elem("uploadId", id)), nil)

	case req.LastFileInfo != nil:
		body := ""
		if info, ok := h.store.Last(user); ok {
			body = soap.Marshal(info)
		}
		reply(w, msg.MTOM, soap.Op("getLastFileInfoResponse", body), nil)

	case req.ListFilesCsv != nil:
		csv := h.store.CSV()
		if msg.MTOM { // ответ MTOM: CSV уходит отдельной частью text/csv
			const cid = "csv@ris.sfu.ru"
			reply(w, true, soap.Op("listFilesCsvResponse", "<csv>"+soap.Include(cid)+"</csv>"),
				&attachment{cid, "text/csv; charset=utf-8", csv})
		} else {
			reply(w, false, soap.Op("listFilesCsvResponse",
				soap.Elem("csv", base64.StdEncoding.EncodeToString(csv))), nil)
		}

	case req.GetUptime != nil:
		reply(w, msg.MTOM, soap.Op("getUptimeResponse", soap.Marshal(h.store.Uptime())), nil)

	default:
		fault(w, "Client", "Неизвестная операция")
	}
}

// authorize проверяет HTTP Basic; пароль сравнивается за постоянное время.
func authorize(r *http.Request) (string, bool) {
	login, pass, ok := r.BasicAuth()
	if !ok {
		return "", false
	}
	want, known := users[login]
	if !known || subtle.ConstantTimeCompare([]byte(pass), []byte(want)) != 1 {
		return "", false
	}
	return login, true
}

type attachment struct {
	cid, contentType string
	data             []byte
}

// reply отвечает в том же виде, в каком пришёл запрос: MTOM на MTOM, text/xml на text/xml.
func reply(w http.ResponseWriter, mtom bool, body string, att *attachment) {
	env := soap.Envelope(body)
	if !mtom {
		w.Header().Set("Content-Type", "text/xml; charset=utf-8")
		w.Write(env)
		return
	}
	mw := soap.NewMTOMWriter(w)
	w.Header().Set("Content-Type", mw.ContentType())
	err := mw.WriteRoot(env)
	if err == nil && att != nil {
		err = mw.WriteAttachment(att.cid, att.contentType, bytes.NewReader(att.data))
	}
	if err == nil {
		err = mw.Close()
	}
	if err != nil {
		log.Printf("Ответ не отправлен: %v", err)
	}
}

func fault(w http.ResponseWriter, code, msg string) {
	w.Header().Set("Content-Type", "text/xml; charset=utf-8")
	w.WriteHeader(http.StatusInternalServerError) // SOAP 1.1: Fault передаётся с кодом 500
	w.Write(soap.FaultEnvelope(code, msg))
}
