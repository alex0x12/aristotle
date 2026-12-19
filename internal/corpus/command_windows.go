//go:build windows

package corpus

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
)

// commandContext готовит запуск программы из PATH. Исполняемый файл идёт
// напрямую, как на Unix. Пакетный сценарий (.cmd, .bat — так npm, pnpm и
// yarn ставят программы пакетов) — нет: его запускает cmd.exe, а тот читает
// командную строку по своим правилам, и «&», «%», «^» или перевод строки в
// аргументе выполняются как команда. Запрос поиска пишет модель, и через
// оболочку он не идёт: сценарий разбирается, и интерпретатор (node)
// запускается на файле пакета напрямую.
func commandContext(ctx context.Context, name string, args ...string) (*exec.Cmd, error) {
	path, err := exec.LookPath(name)
	if err != nil {
		return nil, err
	}
	ext := strings.ToLower(filepath.Ext(path))
	if ext != ".cmd" && ext != ".bat" {
		return exec.CommandContext(ctx, path, args...), nil
	}
	if target, ok := batchTarget(path); ok {
		runner, err := batchRunner(filepath.Dir(path))
		if err != nil {
			return nil, err
		}
		return exec.CommandContext(ctx, runner, append([]string{target}, args...)...), nil
	}
	// Обёртка незнакомого формата: остаётся запущенной самой, но только с
	// аргументами, которые cmd.exe не тронет.
	if !shellSafe(args) {
		return nil, fmt.Errorf("%s: обёртка неизвестного формата, аргумент со знаками cmd.exe через неё не передать; переустановите пакет", path)
	}
	return exec.CommandContext(ctx, path, args...), nil
}

// batchTarget — файл пакета, на который ссылается обёртка shim (в виде пути
// Windows); он должен существовать.
func batchTarget(shim string) (string, bool) {
	data, err := os.ReadFile(shim)
	if err != nil {
		return "", false
	}
	target, ok := shimTarget(filepath.ToSlash(filepath.Dir(shim)), string(data))
	if !ok {
		return "", false
	}
	target = filepath.FromSlash(target)
	if _, err := os.Stat(target); err != nil {
		return "", false
	}
	return target, true
}

// batchRunner — интерпретатор обёртки: node.exe рядом с ней (обёртка ищет
// его там первым), иначе node из PATH.
func batchRunner(shimDir string) (string, error) {
	if own := filepath.Join(shimDir, "node.exe"); fileExists(own) {
		return own, nil
	}
	runner, err := exec.LookPath("node")
	if err != nil {
		return "", fmt.Errorf("пакетный сценарий в %s запускает node, а node не найден в PATH", shimDir)
	}
	return runner, nil
}

func fileExists(path string) bool {
	fi, err := os.Stat(path)
	return err == nil && fi.Mode().IsRegular()
}
