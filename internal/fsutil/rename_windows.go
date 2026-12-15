//go:build windows

package fsutil

import (
	"errors"
	"os"
	"syscall"
	"time"
)

// Коды «файл занят другим процессом» и «отказано в доступе»: их отдаёт
// MoveFileEx, когда файл назначения открыт. В пакете syscall они не объявлены.
const (
	errorSharingViolation = syscall.Errno(32)
	errorAccessDenied     = syscall.Errno(5)
)

// renameLimit — сколько в сумме ждать освобождения занятого файла.
const renameLimit = 2 * time.Second

// rename заменяет newpath поверх oldpath. На Windows это MoveFileEx с
// заменой, и он отказывает, пока файл назначения открыт: config.json читается
// при каждом опросе состояния, и сохранение настроек, пришедшееся на чтение,
// не должно падать. То же бывает, когда новый файл на миг удерживает
// антивирус или индексатор. Поэтому отказ «занят» повторяется до renameLimit;
// остальные ошибки возвращаются сразу.
func rename(oldpath, newpath string) error {
	start := time.Now()
	for delay := 10 * time.Millisecond; ; delay *= 2 {
		err := os.Rename(oldpath, newpath)
		if err == nil || !busy(err) || time.Since(start)+delay > renameLimit {
			return err
		}
		time.Sleep(delay)
	}
}

// busy — файл назначения занят. Тот же код возвращается и при настоящем
// отказе в правах; отличить одно от другого нельзя, поэтому ожидание и
// ограничено renameLimit.
func busy(err error) bool {
	var errno syscall.Errno
	if !errors.As(err, &errno) {
		return false
	}
	return errno == errorSharingViolation || errno == errorAccessDenied
}
