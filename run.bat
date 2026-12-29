@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
title Carrozzeria Hall Studio
set "PYTHONUTF8=1"

fc /b requirements.txt ".venv\ready.txt" >nul 2>nul
if errorlevel 1 (
    call :setup
    if errorlevel 1 goto fail
)
call ".venv\Scripts\activate.bat"
".venv\Scripts\python.exe" main.py %*
if errorlevel 1 goto fail
exit /b 0

:setup
echo Готовлю библиотеки. В первый раз это займёт 1-2 минуты...
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
    echo Не найден Python. Установите его командой:
    echo     winget install --id Python.Python.3.11 --exact
    exit /b 1
)
if not exist ".venv\Scripts\python.exe" %PY% -m venv .venv
if errorlevel 1 exit /b 1
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 exit /b 1
copy /y requirements.txt ".venv\ready.txt" >nul
exit /b 0

:fail
echo.
echo Программа не запустилась. Текст ошибки - выше.
pause
exit /b 1
