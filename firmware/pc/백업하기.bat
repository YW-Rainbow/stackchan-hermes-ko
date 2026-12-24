@echo off
rem StackChan: read the whole 16MiB flash into the backup folder. Nothing is written to the device.
setlocal
pushd "%~dp0"
if errorlevel 1 (
  echo [ERROR] Cannot open the folder of this file.
  pause
  exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "scripts\stackchan.ps1" -Action backup
set "RC=%ERRORLEVEL%"
popd
echo.
if "%RC%"=="0" (echo Done.) else if "%RC%"=="2" (echo Cancelled.) else (echo [ERROR] Stopped with code %RC%. Read the message above.)
pause
exit /b %RC%
