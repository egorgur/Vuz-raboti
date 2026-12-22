package main

import (
	"bytes"
	"fmt"
	"io"
	"mime"
	"mime/multipart"
	"net/http"
	"os"
	"sort"
	"strings"

	"ris/pr3/soap"
)

// Client вызывает операции службы. Запросы всегда идут как MTOM, учётные данные — в HTTP Basic.
type Client struct {
	endpoint, login, password string
	http                      *http.Client
	dump                      bool // печатать заголовки и части сообщений (двоичные данные не выводятся)
}

type fileAttachment struct {
	cid, contentType string
	r                io.Reader
}

// call отправляет конверт с операцией op и возвращает разобранный ответ.
func (c *Client) call(body string, att *fileAttachment, out any) (*soap.Message, error) {
	var buf bytes.Buffer
	mw := soap.NewMTOMWriter(&buf)
	err := mw.WriteRoot(soap.Envelope(body))
	if err == nil && att != nil {
		err = mw.WriteAttachment(att.cid, att.contentType, att.r)
	}
	if err == nil {
		err = mw.Close()
	}
	if err != nil {
		return nil, err
	}
	req, err := http.NewRequest(http.MethodPost, c.endpoint, &buf)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Content-Type", mw.ContentType())
	req.Header.Set("Accept", "text/xml, multipart/related")
	req.Header.Set("SOAPAction", `""`)
	req.SetBasicAuth(c.login, c.password)
	if c.dump {
		dump(fmt.Sprintf("HTTP request - POST %s", c.endpoint), req.Header, buf.Bytes())
	}

	resp, err := c.http.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, 64<<20))
	if err != nil {
		return nil, err
	}
	if c.dump {
		dump(fmt.Sprintf("HTTP response - %d", resp.StatusCode), resp.Header, raw)
	}
	msg, err := soap.ReadMessage(resp.Header.Get("Content-Type"), bytes.NewReader(raw), 64<<20)
	if err != nil {
		return nil, fmt.Errorf("HTTP %d: %v", resp.StatusCode, err)
	}
	if err := soap.DecodeBody(msg.Root, out); err != nil {
		return nil, err
	}
	return msg, nil
}

// GetUptime — операция getUptime.
func (c *Client) GetUptime() (*soap.UptimeInfo, error) {
	var r struct {
		Resp struct {
			Uptime *soap.UptimeInfo `xml:"uptime"`
		} `xml:"getUptimeResponse"`
	}
	if _, err := c.call(soap.Op("getUptime", ""), nil, &r); err != nil {
		return nil, err
	}
	if r.Resp.Uptime == nil {
		return nil, fmt.Errorf("в ответе нет uptime")
	}
	return r.Resp.Uptime, nil
}

// UploadFile — операция uploadFile: файл уходит вложением MTOM, в конверте остаётся xop:Include.
func (c *Client) UploadFile(path, name, callback string) (string, error) {
	f, err := os.Open(path)
	if err != nil {
		return "", err
	}
	defer f.Close()
	const cid = "file@ris.sfu.ru"
	body := soap.Op("uploadFile", soap.Elem("fileName", name)+"<content>"+soap.Include(cid)+"</content>"+
		soap.Elem("callbackUrl", callback))
	var r struct {
		UploadID string `xml:"uploadFileResponse>uploadId"`
	}
	if _, err := c.call(body, &fileAttachment{cid, "application/octet-stream", f}, &r); err != nil {
		return "", err
	}
	return r.UploadID, nil
}

// GetLastFileInfo — операция getLastFileInfo; nil, если пользователь ещё ничего не присылал.
func (c *Client) GetLastFileInfo() (*soap.FileInfo, error) {
	var r struct {
		Resp struct {
			Info *soap.FileInfo `xml:"fileInfo"`
		} `xml:"getLastFileInfoResponse"`
	}
	_, err := c.call(soap.Op("getLastFileInfo", ""), nil, &r)
	return r.Resp.Info, err
}

// ListFilesCsv — операция listFilesCsv: CSV и его Content-Type из части MTOM.
func (c *Client) ListFilesCsv() ([]byte, string, error) {
	var r struct {
		CSV soap.Binary `xml:"listFilesCsvResponse>csv"`
	}
	msg, err := c.call(soap.Op("listFilesCsv", ""), nil, &r)
	if err != nil {
		return nil, "", err
	}
	a, err := r.CSV.Resolve(msg)
	if err != nil {
		return nil, "", err
	}
	return a.Data, a.ContentType, nil
}

// dump печатает заголовки HTTP и каждую часть multipart/related; XML выводится целиком,
// двоичные части — только размером.
func dump(title string, h http.Header, body []byte) {
	fmt.Printf("---[%s]---\n", title)
	keys := make([]string, 0, len(h))
	for k := range h {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	for _, k := range keys {
		v := strings.Join(h[k], ", ")
		if k == "Authorization" {
			v = strings.SplitN(v, " ", 2)[0] + " ***"
		}
		fmt.Printf("%s: %s\n", k, v)
	}
	fmt.Println()
	_, params, err := mime.ParseMediaType(h.Get("Content-Type"))
	if b := params["boundary"]; err == nil && b != "" {
		mr := multipart.NewReader(bytes.NewReader(body), b)
		for {
			p, err := mr.NextPart()
			if err != nil {
				break
			}
			data, _ := io.ReadAll(p)
			fmt.Println("--" + b)
			for _, k := range []string{"Content-Id", "Content-Type", "Content-Transfer-Encoding"} {
				fmt.Printf("%s: %s\n", k, p.Header.Get(k))
			}
			fmt.Println()
			if strings.HasPrefix(p.Header.Get("Content-Type"), "application/xop+xml") {
				fmt.Println(string(bytes.TrimPrefix(data, []byte(`<?xml version="1.0" encoding="UTF-8"?>`+"\n"))))
			} else {
				fmt.Printf("...%d байт двоичных данных...\n", len(data))
			}
		}
		fmt.Println("--" + b + "--")
	} else {
		fmt.Println(string(body))
	}
	fmt.Println("--------------------")
}
