// Package soap — общая часть службы и клиента: типы контракта, конверт SOAP 1.1,
// SOAP Fault и двоичные поля, которые передаются по MTOM (xop:Include) или в base64.
package soap

import (
	"bytes"
	"encoding/base64"
	"encoding/xml"
	"fmt"
	"net/url"
	"strings"
)

const (
	NS    = "http://ris.sfu.ru/filestore"               // пространство имён контракта
	EnvNS = "http://schemas.xmlsoap.org/soap/envelope/" // SOAP 1.1
	XopNS = "http://www.w3.org/2004/08/xop/include"

	MaxFileSize = 3 << 20 // 3 МБ
)

// FileInfo — сведения о присланном файле. Дочерние элементы неквалифицированные,
// как в схеме WSDL (elementFormDefault по умолчанию unqualified).
type FileInfo struct {
	XMLName    xml.Name `xml:"fileInfo"`
	UploadID   string   `xml:"uploadId"`
	Owner      string   `xml:"owner"`
	FileName   string   `xml:"fileName"`
	Size       int64    `xml:"size"`
	Status     string   `xml:"status"` // PROCESSING, ACCEPTED или REJECTED
	Reason     string   `xml:"reason,omitempty"`
	ReceivedAt string   `xml:"receivedAt"`
}

func (f FileInfo) String() string {
	s := fmt.Sprintf("%s %s (%d байт) от %s: %s", f.UploadID, f.FileName, f.Size, f.Owner, f.Status)
	if f.Reason != "" {
		s += " - " + f.Reason
	}
	return s
}

// UptimeInfo — время запуска и аптайм службы.
type UptimeInfo struct {
	XMLName       xml.Name `xml:"uptime"`
	StartedAt     string   `xml:"startedAt"`
	UptimeSeconds int64    `xml:"uptimeSeconds"`
	Status        string   `xml:"status"`
}

// Fault — SOAP 1.1 Fault; реализует error.
type Fault struct {
	Code   string `xml:"faultcode"`
	String string `xml:"faultstring"`
}

func (f *Fault) Error() string { return "SOAP Fault " + f.Code + ": " + f.String }

// Envelope оборачивает содержимое Body в конверт SOAP 1.1.
func Envelope(body string) []byte {
	return []byte(xml.Header + `<S:Envelope xmlns:S="` + EnvNS + `"><S:Body>` + body + `</S:Body></S:Envelope>`)
}

// FaultEnvelope — конверт с SOAP Fault; code: Client или Server.
func FaultEnvelope(code, msg string) []byte {
	return Envelope(`<S:Fault><faultcode>S:` + code + `</faultcode><faultstring>` + Escape(msg) +
		`</faultstring></S:Fault>`)
}

// Op — элемент-обёртка операции (document/literal wrapped) в пространстве имён контракта.
func Op(name, children string) string {
	return `<ns2:` + name + ` xmlns:ns2="` + NS + `">` + children + `</ns2:` + name + `>`
}

// Elem — неквалифицированный элемент с текстом.
func Elem(name, value string) string { return "<" + name + ">" + Escape(value) + "</" + name + ">" }

// Marshal — элемент из структуры (FileInfo, UptimeInfo).
func Marshal(v any) string {
	b, err := xml.Marshal(v)
	if err != nil {
		panic(err) // типы фиксированы, ошибка означает ошибку в программе
	}
	return string(b)
}

func Escape(s string) string {
	var b strings.Builder
	xml.EscapeText(&b, []byte(s))
	return b.String()
}

// Include — ссылка XOP на вложение MTOM с заданным Content-ID.
func Include(cid string) string {
	return `<xop:Include xmlns:xop="` + XopNS + `" href="cid:` + url.PathEscape(cid) + `"/>`
}

// Binary — поле xsd:base64Binary: либо ссылка xop:Include на вложение, либо base64 в тексте.
type Binary struct {
	Include *struct {
		Href string `xml:"href,attr"`
	} `xml:"http://www.w3.org/2004/08/xop/include Include"`
	Text string `xml:",chardata"`
}

// Resolve возвращает данные поля: из вложения MTOM или из base64-текста.
func (b Binary) Resolve(m *Message) (*Attachment, error) {
	if b.Include != nil {
		cid, err := url.PathUnescape(strings.TrimPrefix(b.Include.Href, "cid:"))
		if err != nil {
			return nil, fmt.Errorf("неверная ссылка xop:Include %q", b.Include.Href)
		}
		a, ok := m.Parts[cid]
		if !ok {
			return nil, fmt.Errorf("нет вложения с Content-ID <%s>", cid)
		}
		return a, nil
	}
	data, err := base64.StdEncoding.DecodeString(strings.Join(strings.Fields(b.Text), ""))
	if err != nil {
		return nil, fmt.Errorf("поле base64Binary: %v", err)
	}
	return &Attachment{Data: data, Size: int64(len(data))}, nil
}

// DecodeBody разбирает конверт: Fault возвращается как ошибка, иначе дочерние элементы
// SOAP Body раскладываются по полям v (поле на операцию или на элемент-обёртку ответа).
// Разбор идёт от самого элемента Body, поэтому префиксы, объявленные на Envelope, сохраняются.
func DecodeBody(root []byte, v any) error {
	var f struct {
		Fault *Fault `xml:"http://schemas.xmlsoap.org/soap/envelope/ Fault"`
	}
	if err := decodeBody(root, &f); err != nil {
		return err
	}
	if f.Fault != nil {
		return f.Fault
	}
	if v == nil {
		return nil
	}
	return decodeBody(root, v)
}

func decodeBody(root []byte, v any) error {
	d := xml.NewDecoder(bytes.NewReader(root))
	for {
		tok, err := d.Token()
		if err != nil {
			return fmt.Errorf("в сообщении нет SOAP Body: %w", err)
		}
		if se, ok := tok.(xml.StartElement); ok && se.Name.Space == EnvNS && se.Name.Local == "Body" {
			if err := d.DecodeElement(v, &se); err != nil {
				return fmt.Errorf("SOAP Body не разобран: %w", err)
			}
			return nil
		}
	}
}
