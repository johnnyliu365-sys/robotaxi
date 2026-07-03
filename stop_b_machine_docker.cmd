@echo off
setlocal
cd /d "%~dp0"
docker compose -f docker-compose.b-machine.yml down
