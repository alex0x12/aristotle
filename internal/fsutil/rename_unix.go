//go:build !windows

package fsutil

import "os"

// rename заменяет newpath поверх oldpath — атомарно, как умеет файловая
// система Unix: открытый читателем файл заменяется без конфликтов.
func rename(oldpath, newpath string) error {
	return os.Rename(oldpath, newpath)
}
