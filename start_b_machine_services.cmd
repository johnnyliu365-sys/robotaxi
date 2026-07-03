@echo off
setlocal
cd /d "%~dp0"
"%~dp0.runtime\Python311\python.exe" "%~dp0b_machine_services.py"
