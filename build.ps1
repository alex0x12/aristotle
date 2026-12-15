<#
.SYNOPSIS
    Цели сборки и запуска на Windows — те же, что в Makefile, только без make.
.DESCRIPTION
    Быстрый старт:  .\build.cmd build;  .\build.cmd run
    Всё остальное:  .\build.cmd help
    Параметры (у любой цели): -Prefix <каталог> (или PREFIX в окружении) —
    другое место установки; -Philosopher <slug> (или PHILOSOPHER) — пакет
    philosophers/<slug> вместо Аристотеля в корне.
#>
param(
    [Parameter(Position = 0)][string]$Target = 'help',
    [string]$Prefix = $env:PREFIX,
    [string]$Philosopher = $env:PHILOSOPHER
)

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { } # русский текст в консоли

$Root = $PSScriptRoot
$Binary = Join-Path $Root 'aristotle.exe'
$VenvPython = Join-Path $Root 'build\venv\Scripts\python.exe'
$Questions = Join-Path $Root 'eval\questions.yaml'
$DefaultPrefix = Join-Path $env:USERPROFILE '.local'
Set-Location $Root

# --- проверки ----------------------------------------------------------------

# Проверить, что программа есть в PATH; нет — сказать, откуда её взять.
function Need([string]$Program, [string]$Hint) {
    if (-not (Get-Command $Program -ErrorAction SilentlyContinue)) {
        throw "нет программы $Program. $Hint"
    }
}

function NeedGo {
    Need go 'Установите Go 1.27 или новее: https://go.dev/dl/ (например, winget install GoLang.Go)'
}

# Код возврата внешней программы: не ноль — отказ.
function Done([string]$What) {
    if ($LASTEXITCODE -ne 0) { throw "$What (код $LASTEXITCODE)" }
}

function NeedVenv {
    if (-not (Test-Path $VenvPython)) {
        throw "нет build\venv — выполните: .\build.cmd venv"
    }
}

# --- сборка и запуск ---------------------------------------------------------

function Build([string]$Out = $Binary, [string]$LdFlags = '') {
    NeedGo
    if ($LdFlags) { & go build -ldflags $LdFlags -o $Out ./cmd/aristotle }
    else { & go build -o $Out ./cmd/aristotle }
    Done 'сборка'
}

# Бинарнику нужны persona/ и corpus/ этого репозитория: install вписывает в
# него путь сюда (значение -root по умолчанию), и aristotle работает из любого
# каталога. Переместили репозиторий — повторите install и index.
function Install {
    if (-not $Prefix) { $Prefix = $DefaultPrefix }
    $BinDir = Join-Path $Prefix 'bin'
    $Dest = Join-Path $BinDir 'aristotle.exe'
    New-Item -ItemType Directory -Force $BinDir | Out-Null
    Build $Dest "-X 'main.defaultRoot=$Root'"
    Write-Host "установлен: $Dest (репозиторий: $Root)"
    $InPath = @($env:PATH -split ';' | ForEach-Object { $_.TrimEnd('\') }) -contains $BinDir.TrimEnd('\')
    if (-not $InPath) {
        Write-Host "каталог $BinDir нет в PATH; добавить для себя (без прав администратора):"
        Write-Host "  [Environment]::SetEnvironmentVariable('PATH', `"$BinDir;`" + [Environment]::GetEnvironmentVariable('PATH', 'User'), 'User')"
    }
}

# --- проверки кода -----------------------------------------------------------

function Test-Go {
    NeedGo
    & go test ./... -count=1
    Done 'тесты Go'
}

function Test-Py {
    NeedVenv
    Push-Location build
    try { & $VenvPython -m pytest -q; Done 'тесты Python' }
    finally { Pop-Location }
}

function Format-Go {
    NeedGo
    & gofmt -w .
    Done 'gofmt'
}

function Vet {
    NeedGo
    & go vet ./...
    Done 'go vet'
}

# --- корпус ------------------------------------------------------------------

# -Philosopher <slug> — пакет philosophers/<slug> вместо Аристотеля в корне
# (цели corpus, corpus-force, index, recall, eval).
if ($Philosopher) {
    if ($Philosopher -notmatch '^[a-z0-9]+(-[a-z0-9]+)*$') {
        throw "недопустимое имя пакета '$Philosopher': строчная латиница, цифры, дефис"
    }
    $Package = Join-Path $Root "philosophers\$Philosopher"
    $Collection = $Philosopher
    $CorpusDir = Join-Path $Package 'corpus'
    $Questions = Join-Path $Package 'eval\questions.yaml'
    $Context = "Корпус $Philosopher по-английски, один файл на главу, с полями authenticity и group во frontmatter"
    $PhilArgs = @('--philosopher', $Philosopher)
} else {
    $Collection = 'aristotle'
    $CorpusDir = Join-Path $Root 'corpus'
    $Context = 'Полный корпус Аристотеля по-английски, один файл на главу, с полями authenticity и group во frontmatter'
    $PhilArgs = @()
}

# Корпус уже собран и лежит в git. Пересобирать нужно, только если менялся
# build/works.yaml или парсеры. Подробности — в SOURCES.md.
function Corpus([switch]$Force) {
    NeedVenv
    $BuildArgs = @('build\build.py') + $PhilArgs
    if ($Force) { $BuildArgs += '--force' }
    & $VenvPython @BuildArgs
    Done 'сборка корпуса'
}

# Завести коллекцию qmd (если её ещё нет), описать её контекстом и построить
# эмбеддинги — минуты. Кэш моделей и индекс лежат вне репозитория, у qmd.
function Index([string]$Name, [string]$Dir, [string]$What) {
    Need qmd 'Установите: npm install -g @tobilu/qmd (нужен Node.js 22 или новее)'
    if (-not (Test-Path $Dir -PathType Container)) {
        throw "нет каталога корпуса $Dir"
    }
    cmd /c "qmd collection show $Name >nul 2>&1"
    if ($LASTEXITCODE -ne 0) {
        & qmd collection add $Dir --name $Name --mask '**/*.md'
        Done 'qmd collection add'
    }
    & qmd context add "qmd://$Name/" $What
    & qmd embed -c $Name
    Done 'qmd embed'
}

function Recall {
    NeedVenv
    & $VenvPython build\recall.py @PhilArgs
    Done 'recall'
}

# --- скилл для Claude --------------------------------------------------------

# Скилл живёт в репозитории, а Claude ищет его в ~/.claude/skills: ставим
# ссылку (junction — без прав администратора), поэтому правка в репозитории
# действует сразу.
function SkillLink {
    Join-Path $env:USERPROFILE '.claude\skills\philosopher-agent'
}

# Наша ли это ссылка (ведёт в skills/philosopher-agent этого репозитория).
function IsOurLink($Item) {
    $Target = Join-Path $Root 'skills\philosopher-agent'
    [bool]($Item -and $Item.LinkType -and @($Item.Target) -contains $Target)
}

function Install-Skill {
    $Target = Join-Path $Root 'skills\philosopher-agent'
    $Link = SkillLink
    New-Item -ItemType Directory -Force (Split-Path $Link) | Out-Null
    $Item = Get-Item $Link -Force -ErrorAction SilentlyContinue
    if ($Item) {
        if (IsOurLink $Item) { Write-Host "уже стоит: $Link" }
        elseif ($Item.LinkType) { throw "по пути $Link чужая ссылка — не трогаю" }
        else { throw "по пути $Link уже есть каталог, не ссылка — не трогаю" }
        return
    }
    try {
        New-Item -ItemType Junction -Path $Link -Target $Target | Out-Null
        Write-Host "скилл: $Link -> $Target"
    } catch {
        # Файловая система без ссылок (FAT, сетевой диск): остаётся копия.
        Copy-Item $Target $Link -Recurse
        Write-Host "скилл скопирован (каталог не держит ссылки): $Link <- $Target"
    }
}

function Uninstall-Skill {
    $Link = SkillLink
    $Item = Get-Item $Link -Force -ErrorAction SilentlyContinue
    if (IsOurLink $Item) {
        [System.IO.Directory]::Delete($Link) # снимает саму ссылку, не её цель
        Write-Host "удалено: $Link"
    } else {
        Write-Host "не наша ссылка или её нет: $Link"
    }
}

# --- зависимости -------------------------------------------------------------

# deps — проверить, что нужные программы есть, и сказать, чего не хватает.
function Deps {
    $Missing = $false
    foreach ($D in @(
            @{ Name = 'go';   Hint = 'https://go.dev/dl/ — например, winget install GoLang.Go' },
            @{ Name = 'node'; Hint = 'https://nodejs.org/ — нужен 22 или новее: через него работает qmd' },
            @{ Name = 'qmd';  Hint = 'npm install -g @tobilu/qmd' })) {
        if (-not (Get-Command $D.Name -ErrorAction SilentlyContinue)) {
            Write-Host ("нет    {0,-5} {1}" -f $D.Name, $D.Hint)
            $Missing = $true
            continue
        }
        $Version = switch ($D.Name) {
            'go'   { (& go version) -replace '^go version (go)?', '' }
            'node' { & node --version }
            'qmd'  { (& qmd --version) -replace '\s*\([0-9a-f]+\)', '' }
        }
        Write-Host ("есть   {0,-5} {1}" -f $D.Name, $Version)
    }
    if ($Missing) { throw "чего-то не хватает — сборка и поиск без этого не работают" }
}

# --- справка -----------------------------------------------------------------

function Help {
    @'
Цели:
  build             собрать aristotle.exe
  run               собрать и начать беседу
  web               веб-интерфейс на 127.0.0.1:8337
  install           поставить aristotle.exe в <Prefix>\bin (по умолчанию %USERPROFILE%\.local)
  uninstall         убрать установленный aristotle.exe
  deps              проверить, что есть go, node и qmd, и сказать, чего не хватает
  venv              создать build\venv с зависимостями конвейера корпуса
  test              все тесты: Go и Python
  test-go           тесты Go
  test-py           тесты конвейера корпуса (нужен venv)
  check             форматирование, vet и все тесты
  fmt               отформатировать Go-код
  vet               go vet
  eval              полный прогон: recall плюс верность ответов (тратит ключ)
  eval-recall       recall поиска: быстро и без обращений к модели
  corpus            дособрать корпус (-Philosopher <slug> — пакет), не трогая уже скачанное
  corpus-force      пересобрать корпус с нуля
  index             завести коллекцию qmd и построить эмбеддинги (минуты)
  index-ru          то же для русского корпуса corpus-ru
  recall            recall поиска по вопросам, без модели
  install-skill     поставить скилл «философ → чат-агент» ссылкой в %USERPROFILE%\.claude\skills
  uninstall-skill   убрать ссылку на скилл (только свою)
  assets            заново скачать изображения и шрифт (нужны Git Bash, curl, fonttools, woff2_compress)
  clean             удалить бинарник

Параметры (у любой цели): -Prefix <каталог>, -Philosopher <slug> — или те же
PREFIX и PHILOSOPHER в окружении.

Примеры:
  .\build.cmd web
  .\build.cmd index
'@ | Write-Host
}

# --- запуск ------------------------------------------------------------------

try {
    switch ($Target) {
        'help'            { Help }
        'build'           { Build }
        'run'             { Build; & $Binary; Done 'aristotle' }
        'web'             { Build; & $Binary web; Done 'aristotle web' }
        'install'         { Install }
        'uninstall'       {
            if (-not $Prefix) { $Prefix = $DefaultPrefix }
            Remove-Item (Join-Path $Prefix 'bin\aristotle.exe') -ErrorAction SilentlyContinue
        }
        'deps'            { Deps }
        'venv'            {
            if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 -m venv build\venv }
            else {
                Need python 'Установите Python 3.10 или новее: https://www.python.org/downloads/windows/'
                & python -m venv build\venv
            }
            Done 'venv'
            & $VenvPython -m pip install -r build\requirements.txt
            Done 'pip install'
        }
        'test'            { Test-Go; Test-Py }
        'test-go'         { Test-Go }
        'test-py'         { Test-Py }
        'check'           { Format-Go; Vet; Test-Go; Test-Py }
        'fmt'             { Format-Go }
        'vet'             { Vet }
        'eval'            { Build; & $Binary -eval $Questions; Done 'aristotle -eval' }
        'eval-recall'     { Build; & $Binary -eval $Questions -recall-only; Done 'aristotle -eval' }
        'corpus'          { Corpus }
        'corpus-force'    { Corpus -Force }
        'index'           { Index $Collection $CorpusDir $Context }
        'index-ru'        {
            Index 'aristotle-ru' (Join-Path $Root 'corpus-ru') 'Полный русский корпус Аристотеля: переводы четырёхтомника «Философское наследие» (1976–1983) и работы вне его; один файл на главу, у «О частях животных» и «О возникновении животных» — файл на книгу; source: pdf/file, lang: ru'
        }
        'recall'          { Recall }
        'install-skill'   { Install-Skill }
        'uninstall-skill' { Uninstall-Skill }
        'assets'          {
            Need bash 'нужен Git Bash (https://git-scm.com/download/win)'
            & bash build/web-assets.sh
            Done 'web-assets.sh'
        }
        'clean'           { Remove-Item $Binary -ErrorAction SilentlyContinue }
        default           { Write-Host "неизвестная цель: $Target"; Help; exit 2 }
    }
} catch {
    Write-Host "ошибка: $_" -ForegroundColor Red
    exit 1
}
