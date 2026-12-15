//go:build windows

package main

import (
	"fmt"
	"io"
	"os"
	"syscall"
	"unsafe"
)

// Где лежат файлы пользователя — для справки; сами пути знает
// app.DefaultPaths.
const (
	configHint    = `%LOCALAPPDATA%\aristotle\config.json`
	keysHint      = `%LOCALAPPDATA%\aristotle\keys.json`
	keyProtection = "каталог профиля, доступный только вашему пользователю"
)

// Консоль Windows — через kernel32: ради двух вызовов зависимость в go.mod
// не нужна.
var (
	kernel32           = syscall.NewLazyDLL("kernel32.dll")
	procGetConsoleMode = kernel32.NewProc("GetConsoleMode")
	procSetConsoleMode = kernel32.NewProc("SetConsoleMode")
)

const (
	// enableVirtualTerminalProcessing — обработка ESC-последовательностей в
	// выводе: так принтер красит текст. В классической консоли (cmd.exe,
	// Windows PowerShell) она бывает выключена, и последовательности
	// печатались бы знаками.
	enableVirtualTerminalProcessing = 0x0004
	// enableEchoInput — эхо ввода консоли.
	enableEchoInput = 0x0004
)

// prepareConsole разрешает консоли обрабатывать ESC-последовательности — ради
// цвета принтера. Сам текст настраивать не нужно: Go пишет в консоль в UTF-16
// и читает её так же, и русские сообщения верны при любой кодовой странице.
// Файл, канал или терминал mintty (Git Bash) консолью не являются и не
// трогаются.
func prepareConsole() {
	for _, f := range []*os.File{os.Stdout, os.Stderr} {
		h := f.Fd()
		var mode uint32
		if err := getConsoleMode(h, &mode); err != nil {
			continue
		}
		setConsoleMode(h, mode|enableVirtualTerminalProcessing)
	}
}

// openBrowser открывает адрес в браузере по умолчанию. Через rundll32, а не
// «cmd /c start»: start по-своему разбирает адрес, а cmd.exe — аргументы.
func openBrowser(url string) {
	startOpener("rundll32", "url.dll,FileProtocolHandler", url)
}

// muteEcho выключает эхо консоли f её режимом (SetConsoleMode) на время ввода
// ключа. interactive = true, если f — консоль; restore возвращает прежний
// режим и безопасен к повторному вызову.
//
// Режим сменить не удалось — не отказ: ввод продолжается с предупреждением,
// что он виден. Не консоль (файл, канал; терминал Git Bash держит программу на
// каналах и эхо делает сам) — ввод идёт как есть, без предупреждения.
func muteEcho(f *os.File, stderr io.Writer) (func(), bool) {
	nop := func() {}
	h := f.Fd()
	var mode uint32
	if err := getConsoleMode(h, &mode); err != nil {
		return nop, false
	}
	if err := setConsoleMode(h, mode&^enableEchoInput); err != nil {
		fmt.Fprintln(stderr, "предупреждение: эхо терминала выключить не удалось — вводимый ключ будет виден на экране")
		return nop, true
	}
	undo := func() { setConsoleMode(h, mode) }
	return restoreEchoOnSignal(undo, stderr), true
}

// getConsoleMode — режим консольного ввода или вывода. Ошибка — дескриптор
// консолью не является.
func getConsoleMode(h uintptr, mode *uint32) error {
	r, _, err := procGetConsoleMode.Call(h, uintptr(unsafe.Pointer(mode)), 0)
	if r == 0 {
		return err
	}
	return nil
}

func setConsoleMode(h uintptr, mode uint32) error {
	r, _, err := procSetConsoleMode.Call(h, uintptr(mode), 0)
	if r == 0 {
		return err
	}
	return nil
}
