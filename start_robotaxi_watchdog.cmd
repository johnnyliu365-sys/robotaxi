@echo off
setlocal

cd /d "%~dp0"

echo ============================================================
echo Robotaxi WatchDog launcher
echo Working directory: %CD%
echo This window must stay open.
echo ============================================================

python watch_dog.py

echo.
echo WatchDog exited. Check the messages above before closing.
pause
