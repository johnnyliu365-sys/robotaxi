@echo off
setlocal
cd /d "%~dp0"
docker compose -f docker-compose.b-machine.yml up -d robotaxi-api robotaxi-map dispatch-bot cloudflared-robotaxi-dev cloudflared-dispatch
docker compose -f docker-compose.b-machine.yml ps
