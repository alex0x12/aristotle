package web

import (
	"context"
	"net"
	"testing"
	"time"

	"github.com/alex0x12/aristotle/internal/app"
)

// Адрес, по которому только что перестали слушать: соединение с ним
// отвергается — как с опечаткой в адресе API. Берётся настоящая ошибка сокета:
// на Windows её код — WSAECONNREFUSED, а не ECONNREFUSED.
func TestCheckFailTextConnectionRefused(t *testing.T) {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Skipf("петля недоступна: %v", err)
	}
	base := "http://" + ln.Addr().String() + "/v1"
	ln.Close()

	_, err = app.CheckKey(context.Background(), base, "FAKE", nil)
	if err == nil {
		t.Fatal("ожидалась ошибка соединения")
	}
	if got := checkFailText(err, time.Second); got != "соединение отвергнуто: проверьте адрес API" {
		t.Fatalf("текст %q по ошибке %v", got, err)
	}
}
