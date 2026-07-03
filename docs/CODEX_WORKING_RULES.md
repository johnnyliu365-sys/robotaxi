# Codex Working Rules

This document is the standing engineering contract for AI agents working on Robotaxi.
It exists to prevent model drift, accidental production changes, and loss of existing behavior.

## Machine Boundary

- A-machine is production. It serves real drivers through `api.rtx-helper.uk`.
- B-machine is development, diagnostics, replay, model learning, and staging through `dev-api.rtx-helper.uk`.
- `watch_dog.py` belongs to A-machine.
- `watchdog_agent.py` belongs to B-machine.
- Do not substitute, rename, or cross-copy these two watchdog roles.
- Do not run B-machine service bundles on A-machine.
- Do not copy A-machine production DB, `.env`, Cloudflare credentials, or token state into git.

## Default Change Strategy

- Prefer backend rule/model hot updates over APK changes.
- APK changes require explicit intent from the user.
- Debug APK may receive experimental model-first behavior.
- Release APK must remain conservative and must not expose debug diagnostics, admin tokens, or internal architecture hints.
- Parser, model, rule engine, and runtime state machine are layered defenses. Do not delete one layer just because another layer currently performs better.

## Reciever Workflow

Before changing `Reciever.py` or backend runtime files:

1. Identify whether the change affects A-machine users.
2. Make the change on B-machine workspace first.
3. Run backend compile checks and regression tests.
4. Build an A-machine backend package only after tests pass.
5. Report whether A-machine needs a restart.

Never include these in A-machine update packages:

- `.env` or `.env.*`
- `robotaxi_monitor.db`
- `*.db`, `*.db-wal`, `*.db-shm`
- logs
- `runtime_exports`
- Cloudflare credential JSON files
- keystores
- APK/AAB build outputs

## Behavior Preservation

Any change to parsing, order classification, fat-order filtering, nearby filtering, assignment matching, or automation must preserve known behavior through tests.

Minimum regression areas:

- Explicit pickup/dropoff labels.
- Multi-stop dropoff normalization.
- Address continuation lines, such as `深坑北深路` followed by `3段111號`.
- No-order messages, such as `以上全派出`.
- `到`-style natural language orders, such as `龜山樂善三路62號到東區統領`.
- MW template truncation risk.
- Reservation time extraction.
- Fat-order classification boundaries.
- Nearby ETA refresh and stale-state removal.
- Assignment claim/dispatch correlation.

If a regression test does not exist for a newly fixed production bug, add one before declaring the fix complete.

## Git Discipline

- Commit known-good checkpoints after passing tests.
- Do not commit runtime DBs, logs, secrets, APKs, build outputs, or raw training exports.
- Production runtime rules that are required by the backend, such as `data/order_extraction`, must be versioned.
- Training data and model artifacts remain ignored unless the user explicitly requests otherwise.

Recommended checkpoint message format:

```text
backend: stabilize order extraction rules
android: release hardening checkpoint
ops: separate A/B machine service boundaries
```

## Required Reporting

Every completed change should state:

- Files changed.
- Tests or replay checks run.
- Whether `Reciever.py` must restart.
- Whether APK reinstall is required.
- Whether A-machine package was generated.

## Hard Stop Conditions

Stop and ask before:

- Deleting or resetting production data.
- Changing package name or release signing.
- Moving A/B machine responsibilities.
- Replacing parser/state machine/model architecture wholesale.
- Running network, cloud, or tunnel changes that can affect production users.

