@echo off
setlocal
cd /d "%~dp0"
set "MODE=Demo"
if /I "%~1"=="Empty" set "MODE=Empty"
if /I "%~1"=="Enterprise" set "MODE=Enterprise"
if /I "%~1"=="Demo" goto run
if "%~1"=="" goto run
if /I "%~1"=="Empty" goto run
if /I "%~1"=="Enterprise" goto run
echo Choose Demo, Empty or Enterprise.
exit /b 2
:run
powershell.exe -NoProfile -File "%~dp0scripts\ezarch.ps1" -Action Status -Mode %MODE%
if errorlevel 1 (
  echo EzArch command failed. See the error above.
  pause
  exit /b 1
)
pause
