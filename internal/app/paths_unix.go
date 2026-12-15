//go:build !windows

package app

import (
	"fmt"
	"os"
	"path/filepath"
)

// DefaultPaths — пути в домашнем каталоге по раскладке XDG: настройки и ключ
// в ~/.config/aristotle, журналы бесед в ~/.local/share/aristotle.
func DefaultPaths() (Paths, error) {
	home, err := os.UserHomeDir()
	if err != nil {
		return Paths{}, fmt.Errorf("домашний каталог: %w", err)
	}
	return Paths{
		Config:  filepath.Join(home, ".config", "aristotle", "config.json"),
		Keys:    filepath.Join(home, ".config", "aristotle", "keys.json"),
		History: filepath.Join(home, ".local", "share", "aristotle"),
	}, nil
}
