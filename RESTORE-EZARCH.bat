@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set "MODE="
if /I "%~1"=="Demo" set "MODE=Demo"
if /I "%~1"=="Empty" set "MODE=Empty"
if /I "%~1"=="Local" set "MODE=Empty"
if /I "%~1"=="Enterprise" set "MODE=Enterprise"
if defined MODE goto run
if not "%~1"=="" exit /b 2
echo 1. Демонстрация
echo 2. Собственный реестр
echo 3. Корпоративный вход
choice /c 123 /n /m "Выберите режим (1-3): "
if errorlevel 3 (set "MODE=Enterprise") else if errorlevel 2 (set "MODE=Empty") else (set "MODE=Demo")
:run
powershell.exe -NoProfile -File "%~dp0scripts\ezarch.ps1" -Action Restore -Mode %MODE%
if errorlevel 1 (
  echo Не удалось выполнить команду EzArch. Проверьте сообщение выше.
  pause
  exit /b 1
)
pause
