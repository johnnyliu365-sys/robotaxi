# Robotaxi Docker Deployment

Status: staging-ready baseline.

Purpose:

- Run `Reciever.py` in a reproducible Linux container.
- Run `Reciever_Read.py` as an optional local map/trajectory viewer.
- Keep secrets, SQLite databases, logs, and training data outside the image.

## Services

| Service | Port | Purpose |
| --- | --- | --- |
| `robotaxi-api` | `5000` | Main backend API, app auth, geocode, order ingestion, runtime state. |
| `robotaxi-map` | `5001` | Read-only map and trajectory viewer. |
| `onboarding-bot` | none | Telegram onboarding bot, opt-in with Docker Compose profile `bot`. |

## Files

| File | Purpose |
| --- | --- |
| `Dockerfile` | Builds the Python backend image. |
| `docker-compose.yml` | Runs API, map viewer, and optional onboarding bot. |
| `docker-compose.b-machine.yml` | Runs Robotaxi API, map viewer, dispatch webhook, and both B-machine Cloudflare tunnels. |
| `.dockerignore` | Prevents DB, logs, APKs, training data, and secrets from entering the image. |
| `requirements-backend.txt` | Minimal Python dependencies for backend runtime. |
| `docker-data/robotaxi_monitor.db` | Runtime SQLite DB mounted into containers. Not committed. |
| `docs/B_MACHINE_DOCKER_COMPOSE.md` | B-machine full-stack Docker instructions. |

## Local Staging Commands

Run from project root:

```bat
cd /d C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication
```

Create runtime data folder:

```bat
mkdir docker-data
```

For a fresh empty staging DB, do nothing else. `Reciever.py` will create `/data/robotaxi_monitor.db`.

To test with a copied DB:

```bat
copy robotaxi_monitor.db docker-data\robotaxi_monitor.db
```

Build:

```bat
docker compose build
```

Start API and map viewer:

```bat
docker compose up -d robotaxi-api robotaxi-map
```

Check status:

```bat
docker compose ps
```

View logs:

```bat
docker compose logs -f robotaxi-api
```

Stop:

```bat
docker compose down
```

Start onboarding bot only when no other copy of the same Telegram bot is running:

```bat
docker compose --profile bot up -d onboarding-bot
```

## Health Probe

Container healthcheck uses:

```text
GET /healthz
```

This endpoint only reports process/runtime-context availability. It does not expose token, order, location, or admin data.

Use a real token/device pair:

```powershell
$headers = @{
  "X-Auth-Code" = "TEST999"
  "X-Device-Uid" = "9d5f467c17a2e498"
}
Invoke-RestMethod "http://127.0.0.1:5000/client_config" -Headers $headers
```

## Cloudflare Tunnel

Do not put Cloudflare credentials into the Docker image.

For basic staging, run `cloudflared` outside Docker first, pointing to:

```text
http://127.0.0.1:5000
```

For B-machine full-stack Docker, use `docker-compose.b-machine.yml`, which adds two `cloudflared` containers with host-mounted credentials:

```text
dev-api.rtx-helper.uk -> robotaxi-api:5000
dispatch.rtx-helper.uk -> dispatch-bot:8080
```

## Production Notes

- `.env`, `.env.onboarding.local`, and `robotaxi_monitor.db` are mounted runtime inputs, not image content.
- `local_osm_assets.db` is not included because it is large. Restore it separately if local OSM lookup is needed.
- Do not use this to replace A-machine production until staging has passed `/client_config`, `/api/geocode`, notification ingestion, report forwarding, and runtime assignment replay checks.
