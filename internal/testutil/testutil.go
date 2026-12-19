// Package testutil — общее для тестов разных пакетов.
package testutil

import (
	"os"
	"runtime"
)

// Private — доступ только владельцу: у файла права ровно 0600, у каталога —
// 0700 (dir = true). На Windows таких прав нет: Go показывает любому файлу
// 0666, а каталогу 0777, и доступ определяют ACL, которые файл наследует у
// каталога. Там проверяется только, что объект — обычный файл или каталог и
// файл не помечен «только чтение».
func Private(info os.FileInfo, dir bool) bool {
	if runtime.GOOS == "windows" {
		if dir {
			return info.IsDir()
		}
		return info.Mode().IsRegular() && info.Mode().Perm()&0o200 != 0
	}
	want := os.FileMode(0o600)
	if dir {
		want = 0o700
	}
	return info.Mode().Perm() == want
}
