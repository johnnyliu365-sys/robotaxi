# B Machine Docker Compose

Purpose: run the B-machine backend stack with one Compose file.

This stack contains:

- `robotaxi-api`: Robotaxi backend on `127.0.0.1:5000`.
- `robotaxi-map`: trajectory/map viewer on `127.0.0.1:5001`.
- `dispatch-bot`: Dispatch LINE webhook on `127.0.0.1:8080`.
- `cloudflared-robotaxi-dev`: `dev-api.rtx-helper.uk` tunnel to `robotaxi-api`.
- `cloudflared-dispatch`: `dispatch.rtx-helper.uk` tunnel to `dispatch-bot`.
- `onboarding-bot`: optional Telegram onboarding bot with profile `bot`.

## Current Limitation

Docker Desktop must start cleanly first. If Docker shows a WSL error, fix Windows WSL/Docker before running this stack.

## Required Host Files

Cloudflare credentials stay on the host and are mounted read-only:

```text
C:\Users\GameBoy\.cloudflared\aa63ecdc-f5ac-4778-ae02-130a9ed3f9ff.json
C:\Users\GameBoy\.cloudflared\3e48249b-4dcd-4c5f-b74f-54ef0abe2e9a.json
```

Runtime DB is mounted here:

```text
C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication\docker-data\robotaxi_monitor.db
```

## Commands

Run from Robotaxi project root:

```bat
cd /d C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication
```

Prepare runtime DB folder:

```bat
mkdir docker-data
copy robotaxi_monitor.db docker-data\robotaxi_monitor.db
```

Build images:

```bat
docker compose -f docker-compose.b-machine.yml build
```

Start API, map, dispatch webhook, and both tunnels:

```bat
docker compose -f docker-compose.b-machine.yml up -d robotaxi-api robotaxi-map dispatch-bot cloudflared-robotaxi-dev cloudflared-dispatch
```

Equivalent shortcut:

```bat
start_b_machine_docker.cmd
```

Start onboarding bot only when no other copy of the same Telegram bot is running:

```bat
docker compose -f docker-compose.b-machine.yml --profile bot up -d onboarding-bot
```

Check:

```bat
docker compose -f docker-compose.b-machine.yml ps
docker compose -f docker-compose.b-machine.yml logs -f robotaxi-api
```

Stop:

```bat
docker compose -f docker-compose.b-machine.yml down
```

Equivalent shortcut:

```bat
stop_b_machine_docker.cmd
```

## Public Endpoints

```text
https://dev-api.rtx-helper.uk/client_config
https://dispatch.rtx-helper.uk/health
```

## Notes

- Do not commit `docker-data`, database files, `.env`, or Cloudflare credential JSON files.
- This Compose file is B-machine-specific because it mounts `C:\Users\GameBoy\.cloudflared`.
- Production cloud deployment should replace the Windows host credential path with a server secret mount.
