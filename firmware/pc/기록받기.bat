@echo off
rem StackChan: save the serial log into the logs folder on this PC. Press Q to stop.
setlocal
pushd "%~dp0"
if errorlevel 1 (
  echo [ERROR] Cannot open the folder of this file.
  pause
  exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "scripts\stackchan.ps1" -Action log
set "RC=%ERRORLEVEL%"
popd
echo.
if "%RC%"=="0" (echo Done.) else if "%RC%"=="2" (echo Cancelled.) else (echo [ERROR] Stopped with code %RC%. Read the message above.)
pause
exit /b %RC%
