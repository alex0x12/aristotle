//go:build !windows

package main

import (
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"runtime"
	"strings"
)

// Где лежат файлы пользователя — для справки; сами пути знает
// app.DefaultPaths.
const (
	configHint    = "~/.config/aristotle/config.json"
	keysHint      = "~/.config/aristotle/keys.json"
	keyProtection = "права 0600"
)

// prepareConsole — терминал Unix понимает UTF-8 и ESC-последовательности сам.
func prepareConsole() {}

// openBrowser открывает адрес в браузере по умолчанию.
func openBrowser(url string) {
	name := "xdg-open"
	if runtime.GOOS == "darwin" {
		name = "open"
	}
	startOpener(name, url)
}

// muteEcho выключает эхо терминала f командой stty (зависимость от внешней
// программы вместо зависимости в go.mod). interactive = true, если f —
// терминал; restore возвращает прежние настройки и безопасен к повторному
// вызову.
//
// Нет stty — не отказ: ввод продолжается с предупреждением, что он виден.
func muteEcho(f *os.File, stderr io.Writer) (func(), bool) {
	nop := func() {}
	fi, err := f.Stat()
	if err != nil || fi.Mode()&os.ModeCharDevice == 0 {
		return nop, false
	}
	stty := func(arg ...string) ([]byte, error) {
		cmd := exec.Command("stty", arg...)
		cmd.Stdin = f
		return cmd.Output()
	}
	saved, err := stty("-g") // удаётся только на настоящем терминале (не /dev/null)
	if err != nil {
		if errors.Is(err, exec.ErrNotFound) {
			fmt.Fprintln(stderr, "предупреждение: программы stty нет — вводимый ключ будет виден на экране")
			return nop, true
		}
		return nop, false
	}
	if _, err := stty("-echo"); err != nil {
		fmt.Fprintln(stderr, "предупреждение: эхо терминала выключить не удалось — вводимый ключ будет виден на экране")
		return nop, true
	}
	undo := func() { stty(strings.TrimSpace(string(saved))) }
	return restoreEchoOnSignal(undo, stderr), true
}
