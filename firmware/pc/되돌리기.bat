@echo off
rem StackChan: write the previous firmware (otadata at 0xd000 and app at 0x20000 only).
setlocal
pushd "%~dp0"
if errorlevel 1 (
  echo [ERROR] Cannot open the folder of this file.
  pause
  exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "scripts\stackchan.ps1" -Action flash -Which previous
set "RC=%ERRORLEVEL%"
popd
echo.
if "%RC%"=="0" (echo Done.) else if "%RC%"=="2" (echo Cancelled. Nothing was written.) else (echo [ERROR] Stopped with code %RC%. Read the message above.)
pause
exit /b %RC%
