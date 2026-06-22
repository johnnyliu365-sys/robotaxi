@echo off
setlocal

set "ROOT=%~dp0"
set "PYTHON=C:\Users\GameBoy\AppData\Local\Programs\Python\Python311\python.exe"
set "PORT=8765"
set "PAGE=http://127.0.0.1:%PORT%/report_triage_dashboard_latest.html"

if not exist "%PYTHON%" set "PYTHON=python"

netstat -ano | findstr "127.0.0.1:%PORT%" | findstr "LISTENING" >nul
if errorlevel 1 (
  start "Robotaxi Report Dashboard" /min "%PYTHON%" -m http.server %PORT% --bind 127.0.0.1 --directory "%ROOT%docs"
  timeout /t 2 /nobreak >nul
)

start "" "%PAGE%"
