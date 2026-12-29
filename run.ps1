# Запуск из PowerShell:  powershell -ExecutionPolicy Bypass -File .\run.ps1
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = '1'
$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$ready = Join-Path $PSScriptRoot '.venv\ready.txt'

$wanted = Get-Content -LiteralPath 'requirements.txt' -Raw
if (-not (Test-Path -LiteralPath $ready) -or (Get-Content -LiteralPath $ready -Raw) -ne $wanted) {
    Write-Host 'Готовлю библиотеки. В первый раз это займёт 1-2 минуты...'
    if (-not (Test-Path -LiteralPath $python)) {
        if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 -m venv .venv }
        elseif (Get-Command python -ErrorAction SilentlyContinue) { & python -m venv .venv }
        else {
            Write-Host 'Не найден Python. Установка:  winget install --id Python.Python.3.11 --exact'
            exit 1
        }
    }
    & $python -m pip install --disable-pip-version-check -r requirements.txt
    if ($LASTEXITCODE -ne 0) { Write-Host 'Библиотеки не установились, текст ошибки выше.'; exit 1 }
    Copy-Item -LiteralPath 'requirements.txt' -Destination $ready -Force
}
& $python main.py @args
exit $LASTEXITCODE
