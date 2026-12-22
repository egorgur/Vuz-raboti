package soap

import (
	"bytes"
	"errors"
	"fmt"
	"io"
	"mime"
	"mime/multipart"
	"net/textproto"
	"strings"
)

const (
	RootID      = "root.message@ris.sfu.ru"
	maxEnvelope = 1 << 20 // XML-часть сообщения не больше 1 МБ
)

// Attachment — двоичная часть сообщения. Data хранит не больше заданного предела,
// Size — фактический размер части.
type Attachment struct {
	ContentType string
	Data        []byte
	Size        int64
}

// Message — разобранное сообщение: XML-конверт и вложения по Content-ID.
type Message struct {
	Root  []byte
	MTOM  bool
	Parts map[string]*Attachment
}

// ReadMessage читает обычный text/xml или MTOM (multipart/related с application/xop+xml).
// Из каждого вложения в память попадает не больше maxStore байт, остаток только подсчитывается.
func ReadMessage(contentType string, body io.Reader, maxStore int64) (*Message, error) {
	mt, params, err := mime.ParseMediaType(contentType)
	if err != nil {
		return nil, fmt.Errorf("Content-Type %q: %v", contentType, err)
	}
	m := &Message{Parts: map[string]*Attachment{}}
	switch mt {
	case "text/xml", "application/soap+xml":
		m.Root, err = readLimited(body, maxEnvelope)
		return m, err
	case "multipart/related":
	default:
		return nil, fmt.Errorf("неподдерживаемый Content-Type %s", mt)
	}
	m.MTOM = true
	start := strings.Trim(params["start"], "<>")
	mr := multipart.NewReader(body, params["boundary"])
	for first := true; ; first = false {
		p, err := mr.NextPart()
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			return nil, fmt.Errorf("часть MIME: %v", err)
		}
		cid := strings.Trim(p.Header.Get("Content-ID"), "<>")
		if (start != "" && cid == start) || (start == "" && first) {
			if m.Root, err = readLimited(p, maxEnvelope); err != nil {
				return nil, err
			}
			continue
		}
		var buf bytes.Buffer
		n, err := io.CopyN(&buf, p, maxStore)
		if err == nil { // предел достигнут: остаток не храним, только считаем
			var rest int64
			rest, err = io.Copy(io.Discard, p)
			n += rest
		}
		if err != nil && !errors.Is(err, io.EOF) {
			return nil, fmt.Errorf("вложение <%s>: %v", cid, err)
		}
		m.Parts[cid] = &Attachment{ContentType: p.Header.Get("Content-Type"), Data: buf.Bytes(), Size: n}
	}
	if m.Root == nil {
		return nil, errors.New("в сообщении MTOM нет корневой части с конвертом")
	}
	return m, nil
}

func readLimited(r io.Reader, limit int64) ([]byte, error) {
	b, err := io.ReadAll(io.LimitReader(r, limit+1))
	if err != nil {
		return nil, err
	}
	if int64(len(b)) > limit {
		return nil, fmt.Errorf("конверт SOAP больше %d байт", limit)
	}
	return b, nil
}

// MTOMWriter пишет сообщение multipart/related: первая часть — конверт (application/xop+xml),
// следующие — двоичные вложения, на которые конверт ссылается через xop:Include.
type MTOMWriter struct{ mw *multipart.Writer }

func NewMTOMWriter(w io.Writer) *MTOMWriter { return &MTOMWriter{multipart.NewWriter(w)} }

// ContentType — значение заголовка HTTP для сообщения; известно до записи частей.
func (m *MTOMWriter) ContentType() string {
	return fmt.Sprintf(`multipart/related; type="application/xop+xml"; start="<%s>"; start-info="text/xml"; boundary="%s"`,
		RootID, m.mw.Boundary())
}

func (m *MTOMWriter) WriteRoot(envelope []byte) error {
	return m.part(RootID, `application/xop+xml; charset=utf-8; type="text/xml"`, bytes.NewReader(envelope))
}

func (m *MTOMWriter) WriteAttachment(cid, contentType string, r io.Reader) error {
	return m.part(cid, contentType, r)
}

func (m *MTOMWriter) part(cid, contentType string, r io.Reader) error {
	h := textproto.MIMEHeader{}
	h.Set("Content-ID", "<"+cid+">")
	h.Set("Content-Type", contentType)
	h.Set("Content-Transfer-Encoding", "binary")
	w, err := m.mw.CreatePart(h)
	if err != nil {
		return err
	}
	_, err = io.Copy(w, r)
	return err
}

func (m *MTOMWriter) Close() error { return m.mw.Close() }
