# Requirement Change Log

> This master approval ledger contains only the tickets explicitly approved by
> the project owner on 2026-08-03. It does not import unapproved wayfinder
> proposals or unrelated branch history.

## RCL-2026-08-03-008 — B-machine watchdog control and heartbeat boundary

- **Status:** Approved — implementation authorization is limited to
  `RTX-WATCHDOG-SECURITY-001`.
- **Approval:** Project owner, 2026-08-03 Asia/Taipei.
- **Decision:** Only configured Telegram operator identities may invoke B
  watchdog control commands, and remote heartbeat liveness requires a
  configured matching secret.
- **Specification / ticket:** `SPEC-RTX-WATCHDOG-SECURITY-001` /
  `RTX-WATCHDOG-SECURITY-001`.
- **Exclusions:** Android automation, A-machine watchdog, Logic Engine
  feature/tensor behavior, production deployment, and real credentials.

## RCL-2026-08-03-009 — Map viewer access and container boundary

- **Status:** Approved — implementation authorization is limited to
  `RTX-MAP-ACCESS-001`.
- **Approval:** Project owner, 2026-08-03 Asia/Taipei.
- **Decision:** Map page and API require an authorized map token; Docker map
  listener/publication must preserve an explicit local-only boundary.
- **Specification / ticket:** `SPEC-RTX-MAP-ACCESS-001` /
  `RTX-MAP-ACCESS-001`.
- **Exclusions:** Android automation, watchdogs, Logic Engine feature/tensor
  behavior, production data, and rollout.

## RCL-2026-08-03-011 — Car-card send safety

- **Status:** Approved — implementation authorization is limited to
  `RTX-AUTO-SAFETY-001`.
- **Approval:** Project owner, 2026-08-03 Asia/Taipei.
- **Decision:** Automatic car-card effects require confirmed ETA send plus
  current non-debug, non-held, server-authorized state at every delayed effect.
- **Specification / ticket:** `SPEC-RTX-AUTO-SAFETY-001` /
  `RTX-AUTO-SAFETY-001`.
- **Exclusions:** Parser, coordinate, ETA, mention, and all Logic Engine
  feature/tensor behavior.

## RCL-2026-08-03-012 — Onboarding owner identity boundary

- **Status:** Approved — implementation authorization is limited to
  `RTX-ONBOARDING-AUTH-001`.
- **Approval:** Project owner, 2026-08-03 Asia/Taipei.
- **Decision:** Owner user identity is separate from notification chat routing;
  a chat ID alone grants no inbound administration capability.
- **Specification / ticket:** `SPEC-RTX-ONBOARDING-AUTH-001` /
  `RTX-ONBOARDING-AUTH-001`.
- **Exclusions:** Token format/schema, payment verification, Android,
  watchdogs, Logic Engine, production configuration, and rollout.

## RCL-2026-08-03-013 — Runtime order-state sweep role boundary

- **Status:** Approved — implementation authorization is limited to
  `RTX-RUNTIME-AUTH-001`.
- **Approval:** Project owner, 2026-08-03 Asia/Taipei.
- **Decision:** Only developer/admin clients may invoke global sweep; bound
  drivers retain tenant-scoped reads but receive a non-mutating skipped result.
- **Specification / ticket:** `SPEC-RTX-RUNTIME-AUTH-001` /
  `RTX-RUNTIME-AUTH-001`.
- **Exclusions:** Runtime model/repository algorithms, tenant filtering,
  Android, watchdogs, Logic Engine, production data, and deployment state.
