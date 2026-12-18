@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
title Helper - Weixin ClawBot
if not exist ".venv\Scripts\python.exe" goto missing
".venv\Scripts\python.exe" -c "import qrcode,win32crypt,httpx" 2>nul
if errorlevel 1 goto missing
".venv\Scripts\python.exe" -m app.weixin %*
if errorlevel 1 pause
exit /b
:missing
echo Run start-windows.bat first to install dependencies.
pause
