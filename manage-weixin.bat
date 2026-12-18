@echo off
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
title Helper - Weixin users
".venv\Scripts\python.exe" -m app.weixin --manage
pause
