@echo off
cd /d "%~dp0"
powershell -NoProfile -Command "$exe=Join-Path (Get-Location) '.venv\Scripts'; Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -in @((Join-Path $exe 'python.exe'),(Join-Path $exe 'pythonw.exe')) -and $_.CommandLine -match ' -m app\.weixin( |$)' } | ForEach-Object { $proc=$_; Get-CimInstance Win32_Process -Filter ('ParentProcessId='+$proc.ProcessId) | Where-Object { $_.CommandLine -match ' -m app\.weixin( |$)' } | ForEach-Object { Stop-Process -Id $_.ProcessId }; Stop-Process -Id $proc.ProcessId -ErrorAction SilentlyContinue }"
