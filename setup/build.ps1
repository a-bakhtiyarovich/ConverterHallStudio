# Собрать установщик:  powershell -ExecutionPolicy Bypass -File setup\build.ps1
# Нужен Inno Setup 6: установленный в Windows или распакованный в .tools\inno
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $root
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PYTHONUTF8 = '1'
$python = Join-Path $root '.venv\Scripts\python.exe'
$inno = @("$root\.tools\inno\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") |
    Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (-not $inno) { Write-Host 'Не найден Inno Setup:  winget install --id JRSoftware.InnoSetup --exact'; exit 1 }

function Step($title, [scriptblock]$work) {
    Write-Host $title
    $ErrorActionPreference = 'Continue'  # иначе PowerShell 5 примет предупреждение за ошибку
    & $work
    if ($LASTEXITCODE -ne 0) { Write-Host 'Не получилось, текст ошибки выше.'; exit 1 }
}
$version = & $python -c 'import paths; print(paths.VERSION)'
# у каждой версии своя папка: прежняя может быть открыта, и Windows не даст её заменить
Step 'Библиотеки' { & $python -m pip install --disable-pip-version-check -q -r requirements.txt -r setup\requirements.txt }
Step 'Программа' { & $python -m PyInstaller setup\hall_studio.spec --noconfirm --distpath "build\$version" --workpath build\work --log-level ERROR }
Step 'Лицензии' { & $python setup\licenses.py build\licenses.txt }
Step 'Установщик' { & $inno /Qp "/DVersion=$version" setup\installer.iss }
Get-Item "build\CarrozzeriaHallStudio-Setup-$version.exe" | ForEach-Object { '{0}, {1:N1} МБ' -f $_.FullName, ($_.Length / 1MB) }
