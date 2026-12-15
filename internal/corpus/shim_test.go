package corpus

import (
	"strings"
	"testing"
)

// npmShim — обёртка, какую npm ставит для программы пакета: так выглядит
// qmd.cmd после npm install -g. Каталог обёртки — %dp0%, файл пакета — вторым
// в кавычках в строке запуска.
const npmShim = "@ECHO off\r\nGOTO start\r\n:find_dp0\r\nSET dp0=%~dp0\r\nEXIT /b\r\n" +
	":start\r\nSETLOCAL\r\nCALL :find_dp0\r\n\r\n" +
	"IF EXIST \"%dp0%\\node.exe\" (\r\n  SET \"_prog=%dp0%\\node.exe\"\r\n) ELSE (\r\n" +
	"  SET \"_prog=node\"\r\n  SET PATHEXT=%PATHEXT:;.JS;=;%\r\n)\r\n\r\n" +
	"endLocal & goto #_undefined_# 2>NUL || title %COMSPEC% & \"%_prog%\"  " +
	"\"%dp0%\\node_modules\\@tobilu\\qmd\\bin\\qmd\" %*\r\n"

func TestShimTarget(t *testing.T) {
	for name, tc := range map[string]struct{ dir, text, want string }{
		"npm": {"C:/Users/тест/AppData/Roaming/npm", npmShim,
			"C:/Users/тест/AppData/Roaming/npm/node_modules/@tobilu/qmd/bin/qmd"},
		"npm в каталоге проекта": {"C:/proj/node_modules/.bin",
			strings.ReplaceAll(npmShim, `%dp0%\node_modules\`, `%dp0%\..\`),
			"C:/proj/node_modules/@tobilu/qmd/bin/qmd"},
		"yarn с абсолютными путями": {"C:/Users/u/AppData/Local/Yarn/bin",
			"\"C:/Program Files/nodejs/node.exe\" \"C:/Users/u/config/global/node_modules/@tobilu/qmd/bin/qmd\" %*",
			"C:/Users/u/config/global/node_modules/@tobilu/qmd/bin/qmd"},
		"yarn с %~dp0 перед абсолютным путём": {"C:/Users/u/AppData/Local/Yarn/bin",
			"\"%~dp0C:\\pkgs\\@tobilu\\qmd\\bin\\qmd\" %*",
			"C:/pkgs/@tobilu/qmd/bin/qmd"},
	} {
		t.Run(name, func(t *testing.T) {
			got, ok := shimTarget(tc.dir, tc.text)
			if !ok || got != tc.want {
				t.Fatalf("shimTarget = %q, %v, ожидалось %q", got, ok, tc.want)
			}
		})
	}
}

func TestShimTargetUnknownFormat(t *testing.T) {
	for name, text := range map[string]string{
		"нет %*":               "@echo off\r\necho hi\r\n",
		"файл без кавычек":     "node qmd %*",
		"только интерпретатор": `"C:\nodejs\node.exe" %*`,
	} {
		t.Run(name, func(t *testing.T) {
			if got, ok := shimTarget("C:/bin", text); ok {
				t.Fatalf("shimTarget = %q по незнакомому сценарию", got)
			}
		})
	}
}

// Аргумент проходит через cmd.exe невредимым, только если в нём нет знаков,
// которые она разбирает сама.
func TestShellSafe(t *testing.T) {
	for _, args := range [][]string{
		{"plain"}, {"two words"}, {"Nicomachean Ethics II.1, II.6"},
	} {
		if !shellSafe(args) {
			t.Errorf("shellSafe(%q) = false", args)
		}
	}
	for _, arg := range []string{"good&evil", "a%b", "a^b", `say "hello"`, "f(x)", "a|b", "a<b", "a!b", "a\nb"} {
		if shellSafe([]string{"query", arg}) {
			t.Errorf("shellSafe(%q) = true", arg)
		}
	}
}
