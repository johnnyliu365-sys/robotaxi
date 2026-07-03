# Robotaxi A/B Machine Operations Boundary

This document is the source-of-truth boundary for A-machine and B-machine backend operations.

## A-machine: production backend runtime

A-machine owns production availability for drivers.

Run on A-machine only:

- `Reciever.py`
- `Reciever_Read.py`
- `watch_dog.py`
- `keep_awake.ps1`
- `start_robotaxi_watchdog.cmd`
- `install_robotaxi_watchdog_startup.ps1`
- `docker-compose.a-machine.yml`
- Cloudflare tunnel: `robotaxi-api-a`
- Public API host: `api.rtx-helper.uk`

A-machine must not run:

- `watchdog_agent.py`
- `b_machine_services.py`
- `start_b_machine_services.*`
- B-machine dev tunnel: `robotaxi-dev-b`
- Dispatch webhook tunnel
- Long-running onboarding bot if another bot process is active

## B-machine: development, maintenance, diagnostics

B-machine owns development, replay, diagnostics, ML learning, local maintenance, and dispatch integration.

Run on B-machine only:

- `watchdog_agent.py`
- `b_machine_services.py`
- `start_b_machine_services.cmd`
- `install_b_machine_startup_task.ps1`
- `check_b_machine_services.ps1`
- `docker-compose.b-machine.yml`
- Cloudflare tunnel: `robotaxi-dev-b`
- Dispatch tunnel: `dispatch-bot-saas`
- Dev API host: `dev-api.rtx-helper.uk`

Onboarding bot is manual/profile-only. Do not auto-start it with the normal B-machine service bundle because Telegram long polling allows only one active consumer per bot token.

## Naming rule

- A-machine watchdog is `watch_dog.py`.
- B-machine watchdog is `watchdog_agent.py`.
- Do not rename or substitute these two files.

## Reciever change workflow

1. Modify and test `Reciever.py` and backend files on B-machine project root.
2. Run backend tests and replay checks on B-machine.
3. Run `scripts/build_ops_packages.ps1`.
4. Copy files from `ops_packages/A_MACHINE_BACKEND_RUNTIME` to `C:\Users\asus\Desktop\robotaxi` on A-machine.
5. Restart A-machine with `start_robotaxi_watchdog.cmd`.

Do not copy B-machine-only files to A-machine. In particular, never copy `watchdog_agent.py`, `b_machine_services.py`, or B-machine Cloudflare configs to A-machine.

## Package folders

- `ops_packages/A_MACHINE_BACKEND_RUNTIME`: production backend/runtime deployment bundle for A-machine.
- `ops_packages/B_MACHINE_MAINTENANCE_RUNTIME`: development and maintenance bundle for B-machine.

Generated package folders intentionally exclude:

- `.env`
- `.env.*`
- `robotaxi_monitor.db`
- `*.db`
- logs
- runtime exports
- Cloudflare credential JSON files
- keystores
- APK/AAB release artifacts
