//go:build windows

package app

import (
	"fmt"
	"os"
	"path/filepath"
)

// DefaultPaths — всё в %LOCALAPPDATA%\aristotle: настройки и ключ — файлами
// config.json и keys.json в самом каталоге, журналы бесед (и их корзина trash)
// — в подкаталоге history.
//
// Журналы вынесены в подкаталог, чтобы каталог истории не совпадал с каталогом
// ключа: иначе любая будущая «очистка истории», стирающая каталог целиком,
// унесла бы и keys.json. На Unix они и так лежат отдельно.
//
// Local, а не Roaming (%APPDATA%): роуминг-профиль путешествует по машинам
// домена, а ключ API и журналы бесед должны оставаться на этой. Прав 0600 и
// 0700 здесь нет: файл наследует ACL каталога профиля, куда кроме самого
// пользователя пущены только система и администраторы.
func DefaultPaths() (Paths, error) {
	base, err := os.UserCacheDir() // на Windows это %LOCALAPPDATA%
	if err != nil {
		return Paths{}, fmt.Errorf("каталог локальных данных: %w", err)
	}
	dir := filepath.Join(base, "aristotle")
	return Paths{
		Config:  filepath.Join(dir, "config.json"),
		Keys:    filepath.Join(dir, "keys.json"),
		History: filepath.Join(dir, "history"),
	}, nil
}
