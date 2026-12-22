package soap

import (
	"bytes"
	"errors"
	"strings"
	"testing"
)

func TestMTOMRoundTrip(t *testing.T) {
	var buf bytes.Buffer
	w := NewMTOMWriter(&buf)
	env := Envelope(Op("uploadFile", Elem("fileName", "a&b.txt")+"<content>"+Include("f@x")+"</content>"))
	payload := bytes.Repeat([]byte{0, 1, 2, 0xff}, 10) // 40 байт двоичных данных
	if err := w.WriteRoot(env); err != nil {
		t.Fatal(err)
	}
	if err := w.WriteAttachment("f@x", "application/octet-stream", bytes.NewReader(payload)); err != nil {
		t.Fatal(err)
	}
	w.Close()

	m, err := ReadMessage(w.ContentType(), &buf, 16) // хранить не больше 16 байт
	if err != nil {
		t.Fatal(err)
	}
	if !m.MTOM || !bytes.Equal(m.Root, env) {
		t.Fatalf("корневая часть искажена: %s", m.Root)
	}
	var req struct {
		Upload struct {
			FileName string `xml:"fileName"`
			Content  Binary `xml:"content"`
		} `xml:"http://ris.sfu.ru/filestore uploadFile"`
	}
	if err := DecodeBody(m.Root, &req); err != nil {
		t.Fatal(err)
	}
	if req.Upload.FileName != "a&b.txt" {
		t.Fatalf("имя файла: %q", req.Upload.FileName)
	}
	a, err := req.Upload.Content.Resolve(m)
	if err != nil {
		t.Fatal(err)
	}
	if a.Size != 40 || !bytes.Equal(a.Data, payload[:16]) {
		t.Fatalf("размер %d, сохранено %d байт", a.Size, len(a.Data))
	}
}

func TestBase64AndFault(t *testing.T) {
	m, err := ReadMessage("text/xml; charset=utf-8", strings.NewReader(string(
		Envelope(Op("x", "<content>aGVs\n bG8=</content>")))), 100)
	if err != nil || m.MTOM {
		t.Fatal(m, err)
	}
	var r struct {
		X struct {
			Content Binary `xml:"content"`
		} `xml:"x"`
	}
	if err := DecodeBody(m.Root, &r); err != nil {
		t.Fatal(err)
	}
	if a, err := r.X.Content.Resolve(m); err != nil || string(a.Data) != "hello" {
		t.Fatal(a, err)
	}

	var f *Fault
	err = DecodeBody(FaultEnvelope("Client", "Unauthorized <x>"), &r)
	if !errors.As(err, &f) || f.String != "Unauthorized <x>" || f.Code != "S:Client" {
		t.Fatalf("Fault не распознан: %v", err)
	}
	if _, err := (Binary{Include: &struct {
		Href string `xml:"href,attr"`
	}{"cid:none"}}).Resolve(m); err == nil {
		t.Fatal("ссылка на несуществующее вложение должна давать ошибку")
	}
}

func TestWSDL(t *testing.T) {
	info, err := ParseWSDL(WSDL("http://h:1/filestore"))
	if err != nil {
		t.Fatal(err)
	}
	if info.Address != "http://h:1/filestore" || info.Service != "FileStoreService" || len(info.Operations) != 4 {
		t.Fatalf("%+v", info)
	}
}
