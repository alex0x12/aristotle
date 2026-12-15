//go:build windows

package web

import (
	"errors"
	"syscall"
)

// wsaECONNREFUSED — код Winsock; в пакете syscall не объявлен.
const wsaECONNREFUSED = syscall.Errno(10061)

// connRefused — соединение отвергнуто: по адресу никто не слушает. Сокеты
// Windows отдают код WSAECONNREFUSED; syscall.ECONNREFUSED там — придуманное
// значение, которое сеть не возвращает.
func connRefused(err error) bool {
	return errors.Is(err, wsaECONNREFUSED) || errors.Is(err, syscall.ECONNREFUSED)
}
