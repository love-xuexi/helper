@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" goto missing
".venv\Scripts\python.exe" -c "import qrcode,win32crypt,httpx" 2>nul
if errorlevel 1 goto missing
if not exist "data\weixin" mkdir "data\weixin"
".venv\Scripts\python.exe" -c "import subprocess as sp,sys; log=open('data/weixin/bridge.log','ab'); p=sp.Popen([sys.executable,'-u','-m','app.weixin',*sys.argv[1:]],stdin=sp.DEVNULL,stdout=log,stderr=log,creationflags=sp.CREATE_NO_WINDOW)" %*
if errorlevel 1 exit /b 1
echo Weixin bridge launched in background. Check data\weixin\bridge.log for login status.
exit /b 0
:missing
echo Run start-windows.bat first to install dependencies.
exit /b 1
