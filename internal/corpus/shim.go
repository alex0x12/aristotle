package corpus

import (
	"path"
	"strings"
)

// Разбор пакетных сценариев, которыми npm, pnpm и yarn на Windows заменяют
// программы пакетов (qmd.cmd). Нужен только command_windows.go, но написан
// без тега сборки и с путями Windows (всегда со слэшами), чтобы тестировать
// его на любой системе.

// shimTarget — файл пакета, который запускает обёртка из каталога dir.
// Строка запуска — та, где стоит «%*»: в ней после интерпретатора («%_prog%»
// или node.exe) в кавычках назван файл пакета, например
// «%dp0%\..\@tobilu\qmd\bin\qmd». %dp0% и %~dp0 — каталог обёртки. Не
// разобралось — («», false). Путь возвращается со слэшами.
func shimTarget(dir, text string) (string, bool) {
	line := ""
	for l := range strings.SplitSeq(text, "\n") {
		if strings.Contains(l, "%*") {
			line = l // последняя такая строка: команды бывают и до запуска
		}
	}
	for _, q := range quotedArgs(line) {
		q = strings.ReplaceAll(q, `\`, "/")
		if interp(q, dir) || !strings.Contains(q, "/") {
			continue
		}
		return path.Clean(expandDp0(q, dir)), true
	}
	return "", false
}

// interp — аргумент называет интерпретатор (его обёртка ищет сама), а не файл
// пакета.
func interp(q, dir string) bool {
	switch strings.ToLower(path.Base(expandDp0(q, dir))) {
	case "%_prog%", "%comspec%", "%dp0%", "node", "node.exe", "bun", "bun.exe":
		return true
	}
	return false
}

// expandDp0 заменяет %dp0% и %~dp0 на каталог обёртки dir. Yarn приписывает к
// %~dp0 готовый абсолютный путь — тогда остаётся он.
func expandDp0(s, dir string) string {
	low := strings.ToLower(s)
	for _, prefix := range []string{"%~dp0", "%dp0%"} {
		if rest, ok := strings.CutPrefix(low, prefix); ok {
			rest = s[len(prefix):]
			if len(rest) >= 2 && rest[1] == ':' { // «C:…» — путь уже полный
				return rest
			}
			return path.Join(dir, rest)
		}
	}
	return s
}

// quotedArgs — аргументы в кавычках по порядку в строке.
func quotedArgs(line string) []string {
	var out []string
	for {
		_, rest, ok := strings.Cut(line, `"`)
		if !ok {
			return out
		}
		arg, tail, ok := strings.Cut(rest, `"`)
		if !ok {
			return out
		}
		if arg != "" {
			out = append(out, arg)
		}
		line = tail
	}
}

// shellUnsafe — знаки, которые cmd.exe разбирает в командной строке сам:
// «&», «|», «<», «>» делят её на команды, «^» и «%» подменяют текст, кавычки
// и скобки меняют границы аргументов. Аргумент без них оболочка передаёт
// как есть.
const shellUnsafe = "&|<>^%!\"()\r\n"

func shellSafe(args []string) bool {
	for _, a := range args {
		if strings.ContainsAny(a, shellUnsafe) {
			return false
		}
	}
	return true
}
