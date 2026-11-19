# Requirement Change Log

> This master approval ledger contains only the tickets explicitly approved by
> the project owner. It does not import unapproved wayfinder proposals or unrelated branch history.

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

## RCL-2026-08-03-010 — Logic Engine required B access-token configuration

- **Status:** Approved — implementation authorization is limited to
  `RTX-LOGIC-CONFIG-001`.
- **Approval:** Project owner, 2026-08-04 Asia/Taipei.
- **Decision:** B access requires explicit configuration; no credential-like
  source fallback is allowed, and missing configuration fails closed before an
  authenticated internal request.
- **Specification / ticket:** `SPEC-RTX-LOGIC-CONFIG-001` /
  `RTX-LOGIC-CONFIG-001`.
- **Exclusions:** Logic Engine coordinates, feature/model behavior, correct
  13-dimensional tensor content, `.npy` output, `v12` artifact name, rollout,
  and real credential rotation.

## RCL-2026-08-03-011 — Car-card send safety

- **Status:** Superseded by `RCL-2026-11-19-016`. The previous implementation authorization is ended.
- **Approval:** Project owner, 2026-08-03 Asia/Taipei.
- **Decision:** Automatic car-card effects require confirmed ETA send plus
  current non-debug, non-held, server-authorized state at every delayed effect.
- **Specification / ticket:** `SPEC-RTX-AUTO-SAFETY-001` /
  `RTX-AUTO-SAFETY-001`.
- **Exclusions:** Parser, coordinate, ETA, mention, and all Logic Engine
  feature/tensor behavior.
- **2026-11-18 testing-procedure clarification:** The project owner approved
  only a behavior-preserving JVM test-seam extraction before defect red for
  this legacy A2 path, under `Workflow.md` §1.5. The product decision and
  AUTO-CARD-001–005 remain unchanged; no real LINE effect is authorized.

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

## RCL-2026-08-03-014 — Backend process-log redaction

- **Status:** Approved — implementation authorization is limited to
  `RTX-LOG-PRIVACY-001`.
- **Approval:** Project owner, 2026-08-04 Asia/Taipei.
- **Decision:** Backend process logs must redact client identity, exact
  location, credentials, and unbounded decoded client text while preserving
  safe operational diagnostics.
- **Specification / ticket:** `SPEC-RTX-LOG-PRIVACY-001` /
  `RTX-LOG-PRIVACY-001`.
- **Exclusions:** Database schema/data/retention, API responses, Android,
  Logic Engine behavior, deployment logging sinks, and real production logs.

## RCL-2026-09-09-015 — B-machine watchdog local-network-only boundary

- **Status:** Specification and replacement ticket approved; project owner
  authorized a local same-lifetime implementation dispatch on 2026-09-09.
- **Decision:** The B-machine watchdog must retain local network detection,
  automatic network recovery, and outbound Telegram alerts. It must no longer
  launch, supervise, restart, or report the status of Logic Engine.
- **Working boundary to approve:** Because the watchdog is local-network-only,
  it also removes Telegram inbound commands, A-machine heartbeat reception,
  and report-queue forwarding. These are no longer needed for local network
  detection, recovery, and outbound alerts.
- **Original record / impact:** Replaces the B-machine scope of
  `RCL-2026-08-03-008`; `RTX-WATCHDOG-SECURITY-001` and
  `SPEC-RTX-WATCHDOG-SECURITY-001` are superseded before implementation.
- **Specification:** `SPEC-RTX-WATCHDOG-NETWORK-001`, approved by the project
  owner on 2026-09-09 Asia/Taipei.
- **Ticket:** `RTX-WATCHDOG-NETWORK-001`, approved for dispatch by the project
  owner on 2026-09-09 Asia/Taipei.
- **Exclusions:** Logic Engine coordinates, city/time/tide behavior, correct
  13-dimensional tensor content, `.npy` output, `v12` artifact name,
  A-machine `watch_dog.py`, deployment, real network configuration, and real
  Telegram credentials.

## RCL-2026-11-19-016 — ETA reply is the only automatic send

- **Status / decision:** Approved and authorized for local implementation dispatch by the project owner on 2026-11-19 Asia/Taipei, GitHub issue #3. Replaces the automatic car-card policy in `RCL-2026-08-03-011`; preserve the historical artifacts without resuming their implementation.
- **New rule:** From ETA reply paste initiation to a successful single send click, offline eligible paths must complete within 200 ms and never perform a car-card paste or second send. Wrong group, unsafe state, unreadable or mismatched content, or deadline expiry must not click Send. Validate P95, P99, maximum and operation success rate offline before device verification.
- **Specification / ticket:** [SPEC-RTX-ETA-REPLY-001](specs/eta-single-send.md) / [RTX-ETA-REPLY-001](tickets/eta-single-send/01-eta-single-send.md). Android outbound reply only; no change to parser, ETA computation, incoming car-card classification, or other runtimes.

## RCL-2026-11-19-017 — Port the A1 notification compatibility fix to master

- **Approval:** Project owner 2026-11-19 Asia/Taipei, 「開始」 after the bounded master-port scope was stated. Local implementation/review only; no push, rollout or live notification.
- **Decision:** Transfer the previously approved API 24–30 envelope-reading behavior from `RTX-INTEGRATED-006` / `27af59c` to the actual A1 listener on master without importing the donor branch's parser, dedup or extractor refactor. Resolve the `NewApi` error blocking ETA single-send review while preserving notification inputs and outputs.
- **Specification / ticket:** [SPEC-RTX-NOTIF-ENVELOPE-001](specs/notification-envelope-compatibility.md) / [RTX-NOTIF-ENVELOPE-001](tickets/notification-envelope-compatibility/01-master-a1-compatibility.md). Verify independently before using it as an ETA candidate dependency.
