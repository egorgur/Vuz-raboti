package main

import (
	"bytes"
	"encoding/base64"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"ris/pr3/soap"
)

func TestVerdict(t *testing.T) {
	const free, quota = 1 << 30, 1000
	cases := []struct {
		name   string
		size   int64
		data   string
		used   int64
		reason string
	}{
		{"ok.txt", 5, "hello", 0, ""},
		{"big.bin", soap.MaxFileSize + 1, "x", 0, "размер файла превышает 3 МБ"},
		{"empty.txt", 0, "", 0, "файл пустой"},
		{"ЖУРНАЛ.txt", 3, "abc", 0, "имя файла содержит букву Ж"},
		{"отчёт_ж.txt", 3, "abc", 0, "имя файла содержит букву Ж"},
		{"data.json", 9, ` {"a":1} `, 0, "файл содержит только валидный JSON"},
		{"num.json", 2, "42", 0, "файл содержит только валидный JSON"},
		{"almost.json", 12, `{"a":1} text`, 0, ""},
		{"two.json", 14, `{"a":1}{"b":2}`, 0, ""},
		{"full.txt", 10, "0123456789", 995, "нет места для хранения"},
	}
	for _, c := range cases {
		if got := Verdict(c.name, c.size, []byte(c.data), free, c.used, quota); got != c.reason {
			t.Errorf("%s: %q, ожидалось %q", c.name, got, c.reason)
		}
	}
	if got := Verdict("a.txt", 5, []byte("hello"), 4, 0, quota); got != "нет места для хранения" {
		t.Errorf("мало места на диске: %q", got)
	}
}

// Клиент без MTOM: файл в base64 внутри конверта, ответы приходят как text/xml.
func TestHandlerPlainSOAP(t *testing.T) {
	store, err := NewStore(t.TempDir(), 1<<20, 1)
	if err != nil {
		t.Fatal(err)
	}
	srv := httptest.NewServer(&Handler{store})
	defer srv.Close()

	post := func(user, pass, body string) (*http.Response, []byte) {
		req, _ := http.NewRequest(http.MethodPost, srv.URL, strings.NewReader(string(soap.Envelope(body))))
		req.Header.Set("Content-Type", "text/xml; charset=utf-8")
		req.SetBasicAuth(user, pass)
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		b, _ := io.ReadAll(resp.Body)
		return resp, b
	}

	resp, b := post("alice", "wrong", soap.Op("getUptime", ""))
	var f *soap.Fault
	if resp.StatusCode != 500 || !errors.As(soap.DecodeBody(b, nil), &f) {
		t.Fatalf("без пароля ожидался Fault: %d %s", resp.StatusCode, b)
	}

	upload := soap.Op("uploadFile", soap.Elem("fileName", "n.txt")+
		soap.Elem("content", base64.StdEncoding.EncodeToString([]byte("plain text")))+soap.Elem("callbackUrl", ""))
	resp, b = post("bob", "bob-pass", upload)
	var up struct {
		ID string `xml:"uploadFileResponse>uploadId"`
	}
	if err := soap.DecodeBody(b, &up); err != nil || up.ID != "U1" {
		t.Fatalf("uploadFile: %v %s", err, b)
	}

	var last struct {
		Info *soap.FileInfo `xml:"getLastFileInfoResponse>fileInfo"`
	}
	for i := 0; i < 50; i++ {
		_, b = post("bob", "bob-pass", soap.Op("getLastFileInfo", ""))
		if err := soap.DecodeBody(b, &last); err != nil {
			t.Fatal(err)
		}
		if last.Info != nil && last.Info.Status != "PROCESSING" {
			break
		}
		time.Sleep(20 * time.Millisecond)
	}
	if last.Info == nil || last.Info.Status != "ACCEPTED" || last.Info.Size != 10 {
		t.Fatalf("getLastFileInfo: %+v", last.Info)
	}

	_, b = post("alice", "alice-pass", soap.Op("getLastFileInfo", ""))
	last.Info = nil
	if err := soap.DecodeBody(b, &last); err != nil || last.Info != nil {
		t.Fatalf("у alice загрузок нет: %+v %v", last.Info, err)
	}

	_, b = post("alice", "alice-pass", soap.Op("listFilesCsv", ""))
	var csv struct {
		CSV soap.Binary `xml:"listFilesCsvResponse>csv"`
	}
	if err := soap.DecodeBody(b, &csv); err != nil {
		t.Fatal(err)
	}
	a, err := csv.CSV.Resolve(&soap.Message{})
	if err != nil || !bytes.Contains(a.Data, []byte("U1;bob;n.txt;10;ACCEPTED;;")) {
		t.Fatalf("CSV: %s %v", a.Data, err)
	}
}
