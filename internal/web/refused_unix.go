//go:build !windows

package web

import (
	"errors"
	"syscall"
)

// connRefused — соединение отвергнуто: по адресу никто не слушает.
func connRefused(err error) bool {
	return errors.Is(err, syscall.ECONNREFUSED)
}
