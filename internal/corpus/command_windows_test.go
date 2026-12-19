//go:build windows

package corpus

import (
	"context"
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

// echoArgs — «программа пакета»: печатает свои аргументы.
const echoArgs = "process.stdout.write(JSON.stringify(process.argv.slice(2)))"

// fakeInstall — обёртка qmd.cmd в каталоге dir с программой пакета echoArgs.
func fakeInstall(t *testing.T, shimText string) string {
	t.Helper()
	dir := t.TempDir()
	bin := filepath.Join(dir, "node_modules", "@tobilu", "qmd", "bin")
	if err := os.MkdirAll(bin, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(bin, "qmd"), []byte(echoArgs), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "qmd.cmd"), []byte(shimText), 0o644); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PATH", dir+string(os.PathListSeparator)+os.Getenv("PATH"))
	return dir
}

func runFake(t *testing.T, args ...string) ([]string, error) {
	t.Helper()
	cmd, err := commandContext(context.Background(), "qmd", args...)
	if err != nil {
		return nil, err
	}
	out, err := cmd.Output()
	if err != nil {
		return nil, err
	}
	var got []string
	return got, json.Unmarshal(out, &got)
}

// Настоящая обёртка npm и настоящий node: запрос со знаками cmd.exe («&»
// выполняет команду, «%» разворачивает переменную, «^» съедается) должен
// дойти до программы аргументом, а не уйти в оболочку.
func TestCommandContextBatchRunsWithoutShell(t *testing.T) {
	if _, err := exec.LookPath("node"); err != nil {
		t.Skip("node нет в PATH")
	}
	fakeInstall(t, npmShim)
	want := []string{"query", "--", `good&evil %PATH% a^b "q"` + "\r\n"}
	got, err := runFake(t, want...)
	if err != nil {
		t.Fatalf("%v", err)
	}
	if strings.Join(got, "\x00") != strings.Join(want, "\x00") {
		t.Fatalf("аргументы дошли искажёнными: %q, отправлено %q", got, want)
	}
}

// Обёртка незнакомого формата (файл пакета — через переменную) идёт сама — но
// только с аргументами, которые cmd.exe не тронет; иначе отказ до запуска.
func TestCommandContextUnknownBatchRefusesUnsafeArgs(t *testing.T) {
	fakeInstall(t, "@echo off\r\nset T=%~dp0node_modules\\@tobilu\\qmd\\bin\\qmd\r\nnode \"%T%\" %*\r\n")
	got, err := runFake(t, "plain")
	if err != nil || len(got) != 1 || got[0] != "plain" {
		t.Fatalf("безопасный аргумент не прошёл: %q, %v", got, err)
	}
	_, err = runFake(t, "good&evil")
	if err == nil || errors.Is(err, exec.ErrNotFound) {
		t.Fatalf("небезопасный аргумент ушёл в оболочку: %v", err)
	}
}

func TestCommandContextNotFound(t *testing.T) {
	t.Setenv("PATH", t.TempDir())
	if _, err := commandContext(context.Background(), "qmd-no-such-program"); !errors.Is(err, exec.ErrNotFound) {
		t.Fatalf("ожидалась exec.ErrNotFound, получено %v", err)
	}
}
