# Robotaxi Project Management

Last updated: 2026-06-26 Asia/Taipei

This is the single active project management and backlog file for the Robotaxi project.

Before starting any work session:

1. Read this file first.
2. Confirm the requested work fits the current active phase.
3. If the work changes priority, update this file in the same turn.
4. Do not create new active todo lists in other documents.
5. If any external tool, IDE assistant, engineer, or parallel project has touched core files since the last trusted checkpoint, perform an integrity check before continuing feature work.

Core files requiring integrity check:

- `app/src/main/java/com/example/myapplication/OrderParser.kt`
- `app/src/test/java/com/example/myapplication/OrderParserTest.kt`
- `app/src/main/java/com/example/myapplication/OrderNotificationService.kt`
- `app/src/main/java/com/example/myapplication/OrderAccessibilityService.kt`
- `app/src/main/java/com/example/myapplication/OrderRepository.kt`
- `Reciever.py`
- `backend_runtime_context/*`
- `docs/PROJECT_MANAGEMENT.md`

Minimum integrity check:

- Search for unexpected new functions, rules, tests, or removed guardrails.
- Run `.\gradlew.bat testDebugUnitTest` after Android core-file changes.
- Run backend Python unit tests after `backend_runtime_context/*` changes.
- When running backend Python tests from Codex, use non-sandbox permission and directly call the known local Python path: `C:\Users\GameBoy\AppData\Local\Programs\Python\Python311\python.exe`. The sandbox may report `Access denied` for `AppData`, which must not be treated as Python missing.
- Confirm `docs/PROJECT_MANAGEMENT.md` was not overwritten or forked.
- Do not proceed with feature work until the affected area is verified or explicitly isolated.

Release identity rule:

- Driver-facing release builds must keep the production package id and release signing key fixed.
- Driver-facing release builds must be Release/R8/minify builds. Do not hand out debug-signed APKs to drivers.
- Debug/test builds must use the dedicated debug/test package id and must be stored separately from driver release artifacts.
- Never change package id, signing config, or backend channel for a driver APK unless the release note explicitly says it is a breaking reinstall build.
- Before any driver APK/AAB is distributed, run the PM-SEC-01 APK safety gate.

Other documents may describe architecture, policies, historical reports, setup guides, or release notes, but active task ownership and priority belong here.

## Project Stage

Current stage: Alpha / pre-MVP closed testing.

Current product focus:

```text
Stabilize the Android APP enough for closed driver testing.
Do not prioritize new features over wrong-send prevention.
```

Highest rule:

```text
Wrong-send rate > parser success rate.
寧可不送，也不可錯送。
```

Current strongest risk:

```text
Android APP automation:
- LINE mention through Accessibility
- notification truncation / collapsed notification behavior
- ETA fallback correctness
- group-specific car card and mention rules
```

## Status Labels

```text
TODO       not started
IN_PROGRESS actively being worked
VERIFY     implemented, needs real-device/log verification
DONE       completed and verified
DEFERRED   intentionally postponed
BLOCKED    cannot proceed without user/external input
```

## Active Work Window

### PM-INFRA-01 Cloud VM Provisioning

Status: DEFERRED

Decision:

```text
Do not spend current implementation time on AWS Lightsail / DigitalOcean provisioning.
Keep A-machine production running for current drivers.
Prepare cloud staging after Docker baseline is verified.
```

Target when resumed:

- Create a staging VM first, not direct production migration.
- Deploy Robotaxi backend through Docker.
- Point `dev-api.rtx-helper.uk` to cloud staging.
- Keep `api.rtx-helper.uk` on A-machine until cloud staging passes auth, geocode, order ingestion, runtime replay, report forwarding, and watchdog/health checks.

### PM-INFRA-02 Docker Baseline

Status: IN_PROGRESS

Purpose:

```text
Containerize the backend enough for reproducible B-machine/cloud staging without touching A-machine production.
```

Scope:

- `Reciever.py` as `robotaxi-api`.
- `Reciever_Read.py` as `robotaxi-map`.
- Optional `telegram_onboarding_bot.py` profile, only when no other copy of the same bot is running.
- SQLite DB and `.env` remain mounted runtime files, not image content.

Acceptance:

- `docker compose build` succeeds.
- `docker compose up -d robotaxi-api robotaxi-map` starts both services.
- `/client_config` succeeds with a real token/device pair.
- `/api/geocode` succeeds when API keys are present.
- Docker image does not contain `.env`, SQLite DB, logs, APK/AAB, training data, model weights, or Cloudflare credentials.

Reference:

- `Dockerfile`
- `docker-compose.yml`
- `.dockerignore`
- `requirements-backend.txt`
- `docs/DOCKER_DEPLOYMENT.md`

### Runtime Log Validation Marker

Status: DONE

Current validation window start:

```text
Asia/Taipei: 2026-06-08 06:38:02
Backend/UTC query start: 2026-06-07 22:38:02
```

Instruction:

```text
When the user next says "抓 log 驗證" or equivalent, use this marker as the start time and the request time as the end time.
Do not tune runtime rules from partial data before that validation pass.
Target validation:
- CLAIM_REPLY_EVIDENCE
- DISPATCH_MENTION_EVIDENCE
- SHADOW_EVIDENCE
- NOTIF_DROPPED / NOTIF_SUPPRESSED
- INGEST_UPDATE_TIMING
- ATTEMPT_RECORD
- runtime_order_states / runtime_audit_entries
```

Validation result:

```text
Report: docs/runtime_validation_2026-06-08_marker_to_1257.md
Window: 2026-06-08 06:38:02-12:57:11 Asia/Taipei
Attempts: 502
Ingest update timing rows: 496
CLAIM_REPLY_EVIDENCE: 92
DISPATCH_MENTION_EVIDENCE: 177
Decision: enough for read-only runtime-state UI connection.
Not enough for automatic order removal/hide.
```

Required boundary:

```text
Runtime state may be displayed.
Runtime state must not yet remove orders, hide orders, block clicks, or change canAutoReply.
```

Post-validation sequence:

```text
1. Add backend read-only runtime state/audit endpoint for UI. DONE 2026-06-08
2. Add APP read-only runtime state labels. DONE 2026-06-08
3. Public HTTPS gateway to remove driver-phone Tailscale dependency.
4. R8 / release hardening.
5. Build and freeze release candidate.
```

Gateway setup note:

```text
2026-06-08: Dedicated Robotaxi Cloudflare Tunnel setup guide added at docs/ROBOTAXI_CLOUDFLARE_TUNNEL.md.
Robotaxi must use a separate tunnel/hostname from dispatch bot.
Gateway hostname is injected into APK through ROBOTAXI_API_BASE_URL at build time.
Do not put A-machine Tailscale/LAN/B-machine pull details into the APK.
2026-06-08: Fixed gateway is live at https://api.rtx-helper.uk through tunnel robotaxi-api-a.
2026-06-08: Gateway release candidate built at release_candidates/DriverAssistant-v1.0.1-alpha02-r8-release-gateway.apk.
2026-06-08: Google Play internal-test preparation started. Play package id is `uk.rtxhelper.driverassistant`; Kotlin namespace remains `com.example.myapplication` to avoid a risky pre-release package refactor.
```

Runtime UI connection boundary:

```text
Initial implementation was read-only display only.
Backend endpoint: /runtime/order_states
APP polling: every 15 seconds while client identity is ready.
Displayed on order card: Runtime: STATE / latest_reason
No click blocking.
No canAutoReply change.
No automation behavior change.
2026-06-08 correction:
- Runtime backend order_id is not the same as APP grid order.id.
- /runtime/order_states must return app_order_id/app_order_ids derived from SHADOW_EVIDENCE source events.
- APP must index runtime state by both runtime order_id and app order id so UI labels attach to the visible grid card.
- Runtime pool grouping must use notification source identity, not per-order raw fragment text, so integrated-order fragments from the same notification can form one pool.
- CLAIM_REPLY_EVIDENCE supports short bid formats such as `@Angel江南10分` and `@小雯雯 財府15`.
- DISPATCH_MENTION_EVIDENCE includes local `user_tag` and `mentions_user_tag`.
- Dispatcher mention after another driver's claim keeps the order in `ASSIGNED_OR_UNAVAILABLE`.
- Dispatcher mention of the local user after a local user click / `CLAIM_ATTEMPTED` promotes the order to `IN_TRIP_CHECK` and creates a `runtime_trip_sessions` row.
- `IN_TRIP_CHECK` is read-only UI evidence in this stage. It must not hide, remove, block, or auto-send.
2026-06-10/11 correction:
- Runtime invalidated states are now consumed by APP grid removal:
  `EXPIRED`, `DISAPPEARED`, `ASSIGNED_OR_UNAVAILABLE`.
- `IN_TRIP_CHECK` remains visible/read-only and must not be removed automatically.
- `/runtime/order_states` is a read endpoint. It must not perform synchronous full pool sweep by default.
- Pool reconciliation and TTL expiry run during runtime log ingestion; forced sweep is diagnostic only.
- If `/runtime/order_states` times out, grid removal cannot be trusted because APP cannot receive runtime states.
```

### 2026-06-08 Paid Closed Test Release Gate

Status: IN_PROGRESS

Deadline:

```text
Before 2026-06-08 paid closed testing.
```

Purpose:

```text
Freeze a usable paid closed-test build with stable backend connectivity and wrong-send guardrails.
Do not add new non-critical APP behavior before this gate is cleared.
```

Must finish before paid closed test:

1. `PUBLIC_BACKEND_GATEWAY`
   - Create a public HTTPS gateway to A-machine Reciever.
   - APP must not require Tailscale/VPN on driver phones.
   - APP must not expose A-machine private/Tailscale/LAN URL or B-machine pull channel.
   - Verify from an external network that `/client_config`, `/api/geocode`, and order/report endpoints can reach A machine through the gateway.
   - 2026-06-08: `docs/ROBOTAXI_CLOUDFLARE_TUNNEL.md` documents the dedicated tunnel setup and APK build parameter.
   - 2026-06-08: Reciever.py protects public-gateway-sensitive data/admin endpoints before exposure.
   - 2026-06-08: `https://api.rtx-helper.uk` verified: `/client_config` success, `/api/geocode` success, unauthenticated `/get_logs` blocked.
   - 2026-06-08: P0 Cloudflare path-block expression documented in `docs/P0_RELEASE_HARDENING_2026-06-08.md`.

2. `A_MACHINE_STARTUP_HEALTH`
   - Reciever.py starts from the intended A-machine folder.
   - `MAPS_API_KEY` is loaded for backend geocode.
   - `DRIVER_MAPS_API_KEY` is loaded if non-TEST999 clients require shared ETA fallback.
   - `address_cache` contains `source` and `type`.
   - Known-address probe succeeds: `/api/geocode?address=板橋區四川路一段33號`.
   - `/client_config` for TEST999 and one driver token returns automation state correctly.
   - 2026-06-08: A-machine health script added at `tools/a_machine_p0_health_check.ps1`.

3. `APK_BACKEND_URL_FREEZE`
   - Build candidate APK with the public HTTPS gateway URL.
   - Confirm the APK no longer depends on Tailscale for backend authorization/config.
   - Confirm app version/build metadata is reported to backend.
   - 2026-06-08: R8 release candidate built with `ROBOTAXI_API_BASE_URL=https://api.rtx-helper.uk`; see `docs/CLOSED_TEST_ALPHA02_GATEWAY_RELEASE.md`.
   - 2026-06-08: Play upload signing key created under local `keystore/`; `keystore.properties` is ignored by git and must be backed up privately.
   - 2026-06-08: Manifest Play hardening removed `ACCESS_BACKGROUND_LOCATION`, `SYSTEM_ALERT_WINDOW`, and `USE_FULL_SCREEN_INTENT`; Android backup and cleartext traffic are disabled.
   - 2026-06-08: Play Console drafts created at `docs/PLAY_CONSOLE_RELEASE_DRAFTS.md`.
   - 2026-06-08: Play internal-test AAB built and signed: `release_candidates/DriverAssistant-v1.0.1-alpha02-play-internal.aab`.
   - 2026-06-08: Upload certificate exported locally: `keystore/driver-assistant-upload-certificate.pem`.

4. `ONBOARDING_TRIAL_AND_REVOCATION`
   - `/approve` must issue a 7-day trial token by default.
   - `/paid TOKEN` must convert a trial token into paid/active use by clearing `expires_at`.
   - `/delete TOKEN` or `/revoke TOKEN` must immediately disable token upload, automation, and the bound device.
   - `/disable TOKEN` is automation-only and must not be treated as full user suspension.
   - Reciever.py must reject expired tokens through the existing `expires_at` check.
   - Owner must be able to stop a non-paying user without rebuilding the APK.

5. `WRONG_SEND_GUARDRAIL_SMOKE_TEST`
   - Backend disable / enable automation works.
   - Mention failure must not send.
   - Parser-risk / unresolved-coordinate cases must preserve information but not wrong-send.
   - MW no-mention rule still works.
   - Double-`@` mention regression is not reintroduced.
   - Car-card noise does not enter grid and does not notify Telegram.

6. `CLOSED_TEST_OPERATION_FREEZE`
   - After APK is handed to paid closed-test users, only fix:
     - wrong-send risk,
     - backend authorization/connectivity failure,
     - APP unusable flow,
     - critical parser regression that blocks normal operation.
   - Claim/dispatch runtime-context analysis may continue in audit mode, but must not block the release unless it exposes a wrong-send or unusable-flow issue.
   - 2026-06-08: Release backup script added at `tools/a_machine_release_backup.ps1`; run before handing APK to users.

Exit criteria:

```text
Gateway reachable.
A-machine health probes pass after restart.
Paid-test APK built against public HTTPS gateway.
7-day trial / paid / revoke token flow verified through onboarding bot.
Wrong-send guardrails smoke-tested on real device.
No private backend URL exposed to users.
```

### 2026-06-09 to 2026-06-14 Closed-Test Execution Plan

Status: PLANNED

Purpose:

```text
Move from release scramble into controlled paid closed-test operation.
Do not add new feature surface unless it fixes wrong-send risk, authorization/connectivity failure, APP unusable flow, or critical parser regression.
```

Daily plan:

```text
2026-06-09 Tue: Release stabilization day.
- Keep the handed-out build stable; do not rebuild unless a P0 issue appears.
- Verify A-machine watchdog, Reciever, cloudflared, keep_awake, health-check script, and report bot after restart.
- Verify TEST999 plus at least one driver token: /client_config, /api/geocode, authorization refresh, /disable, /enable, /revoke.
- Install/assist drivers only with the current release candidate.
- Collect first-day production logs: AUTH failures, tunnel failures, report notifications, manual reports, APP version/device_uid.

2026-06-10 Wed: First real-user observation and P0/P1 fix window.
- Triage user reports and manual reports from 6/9.
- Fix only wrong-send risk, authorization/connectivity failure, APP unusable flow, or critical parser regression.
- Confirm no car-card noise / copied-order report spam is reaching Telegram.
- Confirm unresolved-coordinate orders remain visible and do not become unnecessary hold.
- If code changes are required, run unit tests and produce one controlled patch build only.

2026-06-11 Thu: Dynamic order flow audit, backend-first.
- Analyze CLAIM_REPLY_EVIDENCE, DISPATCH_MENTION_EVIDENCE, SHADOW_EVIDENCE, runtime_order_states, and runtime_audit_entries.
- Measure false-positive risk for ASSIGNED_OR_UNAVAILABLE and IN_TRIP_CHECK.
- Keep runtime state read-only in APP unless evidence shows it is safe enough to hide/remove orders.
- Improve backend correlation rules only if evidence is clear; avoid APP automation changes.

2026-06-12 Fri: Parser/report quality and decision-boundary cleanup.
- Produce hold/report distribution: total orders, manual reports, parser risk, truncated notification, mention failure, coordinate missing.
- Fix high-frequency clear parser cases only when raw text is complete and repeatable.
- Do not treat coordinate missing as automation denial by itself.
- Update user-facing guide/onboarding text only if real users are confused during install or authorization.

2026-06-13 Sat: Operations hardening and recovery drill.
- Run A-machine health check, release backup, and restore-readiness review.
- Confirm Cloudflare public gateway, unauthenticated endpoint blocking, and token revocation still work.
- Verify watchdog can recover Reciever/cloudflared after controlled restart.
- Prepare a short owner runbook: start A machine, verify health, approve token, revoke token, check reports.

2026-06-14 Sun: Go/no-go review for next week.
- Review closed-test metrics: wrong-send count, authorization failures, tunnel downtime, parser report rate, manual report categories.
- Decide whether to continue current APK, issue patch APK, or pause expansion.
- Plan next week only from observed distribution data.
- Candidate next-week work: dynamic order removal/hide if false-positive risk is acceptable; Play internal-test distribution; backend gateway hardening; reporting dashboard cleanup.
```

Non-goals for this window:

```text
- Do not optimize automation speed unless it directly fixes an unusable flow.
- Do not add full dispatch-bot state machine logic into Robotaxi.
- Do not expand runtime state from read-only to order removal/hide without false-positive evidence review.
- Do not rebuild APK repeatedly for low-priority parser edge cases.
```

### 2026-06-08 Next Sequence After Claim / Dispatch Detection Verification

Status: TODO

Trigger:

```text
After the 2026-06-07 overnight claim / dispatch evidence run and the next-day other-driver claim behavior are reviewed.
```

Execution order:

1. `CLAIM_DETECTION_AUDIT`
   - Verify whether `CLAIM_REPLY_EVIDENCE` can correctly classify driver claim replies such as `林森10`, `林森準`, exact `準/5/10/15/20`, and `@dispatcher + keyword/ETA`.
   - Verify whether claim replies can be linked to exactly one active order through group, sender, timestamp, bid keyword, and recent-order context.
   - Classify failures as `NO_RECENT_ORDER`, `MULTIPLE_RECENT_ORDERS`, `KEYWORD_NOT_MATCHED`, `MISSING_GROUP_OR_SENDER`, or `CANCEL_CHANGE_REMINDER`.
   - Do not remove runtime orders from the grid until false-positive risk is reviewed.

2. `DISPATCH_MENTION_CORRELATION`
   - Verify whether whitelisted dispatcher `@driver` messages can be correlated to prior same-group claim evidence.
   - `@driver` is not dispatch by itself. It becomes dispatch only when a prior claim/bid by that driver links to exactly one active order and no cancel/change/reminder cue exists.
   - Output candidate states: `DISPATCH_CANDIDATE`, `AMBIGUOUS_MENTION`, `MENTION_NO_RECENT_BID`, `NOT_DISPATCH_CANCEL_CHANGE_REMINDER`.

3. `CLAIM_SPEED_BASELINE`
   - 2026-06-08 decision: full automation speed-limit optimization is deferred to the later full-version stage because near-term payoff is lower than dynamic order state reliability.
   - Today's own claim actions may be used as the system/user baseline:
     - notification-to-grid
     - grid-to-click
     - click-to-LINE
     - mention-complete
     - prefill/send or hold timing
   - Tomorrow's other-driver claim evidence can be compared against this baseline.
   - Keep only the minimum timing evidence needed to debug dynamic order flow. Speed comparison is secondary; claim/dispatch detection reliability is primary.

4. `HOLD_REASON_DISTRIBUTION`
   - Produce a table for the latest usable period:
     - total orders
     - auto-eligible
     - jump-only / prefill-hold
     - parser hold
     - notification truncated
     - mention failure
     - ETA failure
     - coordinate missing / geocode quality warning
   - No boundary discussion without distribution data.

5. `TOP_3_BLOCKER_FIX`
   - Fix only the top three measured blockers.
   - Do not add new parser rules or automation behavior unless the measured blocker justifies it.
   - Coordinate missing must remain evidence quality, not an automatic automation denial.

6. `DYNAMIC_ORDER_FLOW_VERIFY`
   - Use backend runtime context to validate duplicate merge, pickup-only consolidation, repeated-pool shrink, and dispatch-candidate correlation.
   - `@driver` removes an order only after same-group claim/bid evidence links it to exactly one active order and no cancel/change/reminder cue exists.
   - Keep dispatch removal audit-only until false-positive risk is reviewed.

7. `RELEASE_CONNECTIVITY_PREP`
   - Prepare public HTTPS backend facade before paid closed test.
   - Release APK must not contain A-machine Tailscale / LAN / B-machine channel details.
   - B machine remains one-way pull only.
   - After every A-machine restart, verify backend geocode readiness before judging APP/parser behavior: `MAPS_API_KEY` is loaded for Reciever.py backend geocode, `DRIVER_MAPS_API_KEY` is loaded if non-TEST999 clients need shared ETA fallback, `address_cache` has `source` and `type`, and `/api/geocode?address=板橋區四川路一段33號` returns valid lat/lng.

8. `CLOSED_TEST_FREEZE`
   - Build a controlled test APK only after the above verification.
   - Freeze risky APP automation behavior during paid closed testing unless a critical wrong-send or unusable-flow bug appears.

Primary KPI order:

```text
1. Wrong-send rate
2. Notification-to-click / grid-to-click decision latency
3. False hold rate
4. Automation assist rate
5. Parser coverage
```

Working principle:

```text
Data first.
Boundary second.
Optimization third.
```

### 2026-06-02 Must Finish

#### PM-20260602-01 Shadow Mode / Observe Only

Status: VERIFY

Purpose:

```text
Validate notification capture, parser, ETA, source quality, and decision logic without live posting risk.
```

Required behavior:

- Capture notifications.
- Parse orders.
- Calculate decisions.
- Write audit evidence.
- Do not jump to LINE.
- Do not paste text.
- Do not mention.
- Do not send message.
- Do not send car card.

Acceptance checks:

- A monitored group order can be captured and recorded while no LINE action is performed.
- A parser-risk order is recorded with risk flags and no automation.
- A normal order still produces enough evidence to predict what would have happened.
- The mode can be enabled without rebuilding parser rules.

Implementation note:

```text
2026-06-01: Shadow evidence is implemented as a non-interfering monitoring/audit layer.
It does not change user click, LINE jump, paste, mention, send, or car-card behavior.
APP sends SHADOW_EVIDENCE for parsed notifications; failure/manual events are also eligible for owner Telegram notification through Reciever.py.
Needs real-device verification with monitored group traffic.
```

#### PM-20260602-02 Complete Audit Trail

Status: IN_PROGRESS

Purpose:

```text
Make every order attempt traceable so failures can be classified without relying on memory.
```

Minimum evidence record:

- `ingest_sequence` if available, otherwise local received order.
- `received_at`.
- notification package/key/group/sender fields.
- all raw text candidates and selected raw text.
- source quality.
- parsed pickup/dropoff/time/remarks.
- parser confidence and risk flags.
- group/rule decision if available.
- ETA request target and ETA result.
- selected fallback button value.
- mention attempt result.
- final decision.
- final action.
- failure reason.

Classification must distinguish:

- parser failure.
- notification source failure.
- ETA/geocode failure.
- automation failure.
- user/manual hold.

Acceptance checks:

- Manual report triage can point to a specific evidence record.
- Mention failure and ETA failure are not mixed into parser failure.
- The audit record never stores full API keys, tokens, or other secrets.

Implementation note:

```text
2026-06-01: SHADOW_EVIDENCE records notification candidates, selected raw text, parser output, confidence, risks, matched rules, can-auto decision, and final capture decision.
Manual reports now include order id, source flags, parser failure, ETA target, and backend automation state.
Reciever.py pushes key failure/report tags to owner Telegram with API-key/token redaction.
2026-06-08: Report/failure log notifications are routed through a dedicated internal report bot using `ROBOTAXI_REPORT_BOT_TOKEN` and `ROBOTAXI_REPORT_CHAT_ID`; onboarding bot remains reserved for onboarding/admin owner messages such as device binding.
Telegram owner notifications are formatted as readable Chinese report cards. Pickup-only condensed orders are not treated as high-risk reports; if a matching complete order appears within 1 minute, the grid keeps the complete order and emits CONSOLIDATED_DUPLICATE.
Pickup coordinate prefetch may use Google only after local/cache/landmark lookup misses, and successful Google hits are written only to address_cache, not to OSM/local assets/admin indexes or permanent landmark aliases.
Parser evidence now treats inline venue/restaurant POI before a destination marker as pickup text; unresolved pickup coordinates belong to backend geocode/manual coordinate repair, not pickup-missing parser failure.
Frontend coordinate absence must not become an automation hold by itself: APP classifies raw pickup text, backend enriches coordinates, and the click/automation layer sends ETA using either backend coordinates or the parsed pickup text.
Generic city/district dropoff text such as 桃園 is accepted as dropoff evidence and must not by itself trigger notification-truncated/manual-review blocking.
Street-plus-store pickup text such as 錦州街麥當勞 is allowed to use text ETA even when local pickup coordinates have not been resolved yet; backend geocode prefetch still attempts Google/cache repair in parallel.
Pickup-only orders are not parser-risk orders by default; missing dropoff is evidence, not an automation-policy blocker.
Short raw flow pickup text such as `陶雞到萬華` is kept as grid evidence without pickup geocode prefetch; `帶上樓900匯款` is displayed as the remark `帶上樓900` and must not be promoted to pickup/dropoff.
Car-card noise has no operational value: APP discards it before dispatcher whitelist checks, it must not enter the grid, must not create `NOTIF_DROPPED`, and must not notify Telegram. Reciever.py keeps a fallback suppression for old APK logs that still mislabel car cards as dispatcher whitelist misses.
2026-06-03: Pre-admission noise filtering now also drops decorated driver-card snippets such as group banner text plus `駕駛:` and `編號:` even when the card has no 車型/車號/車色 fields. Real MW orders with Line名字, 時間, 上車, and 目地 fields remain allowed.
2026-06-03: Parser/decision boundary correction: user-visible pickup text such as venue/store/POI names is preserved in the grid even when coordinates are unresolved. Coordinate/geocode absence is evidence quality for backend enrichment, not a frontend automation hold by itself.
2026-06-03: A single explicit pickup label plus a single explicit destination label must not be promoted to `INTEGRATED_SPLIT_RISK`; complete reservation orders such as airport pickup/dropoff formats must remain eligible for automation unless a concrete wrong-send risk exists.
2026-06-03: `MANUAL_REVIEW_REQUIRED` is treated as a derived audit flag, not a standalone automation blocker. Automation policy blocks concrete risks such as missing/low-confidence pickup, source truncation, and true integrated split risk.
2026-06-03: Reservation wording such as `我要預約叫車` followed by `7:00到地址` is parsed as pickup-arrival evidence: the timed address is pickup, not dropoff. This prevents the old `到` flow rule from turning pickup-only reservation requests into fake destination-only orders.
2026-06-03: Standalone integrated-order template tails such as `客上：未指定請導航最短 / 客下：請主動私回金` are classified as template noise and dropped before parser admission. Real orders with a pickup/dropoff before the integrated tail remain protected by the existing hard-tail cut.
2026-06-04: MW driver arrival reports that copy the original `MW市區單` and add an `@dispatcher` mention at the beginning or end are dropped before dispatcher whitelist checks. Normal MW dispatcher orders still enter the grid, including cases where the passenger Line name itself contains `@`.
2026-06-07: The MW copied-order driver-report filter also covers flattened pickup-only notification snippets such as `@昕 MW市區單 ... Line名字 ... 時間 ... 上車...`. Because Android/LINE may truncate before destination fields, the pre-admission noise rule must not require `目地/目的/下車` to identify this driver report pattern. Normal MW pickup-only orders without an external boundary mention remain allowed.
2026-06-07: Non-whitelist MW pickup-only copied-order snippets without visible `@dispatcher` are treated as suspected truncated driver reports, not dispatcher whitelist misses. They emit DB-only `NOTIF_SUPPRESSED reason=mw_copied_order_suspected_truncated_driver_report` and do not enter the grid or owner Telegram. Complete MW orders with destination cues still keep the whitelist-miss path so dispatcher rename mistakes remain visible.
2026-06-04: Line-break layout is now used only as auxiliary parser evidence. A no-paragraph, no-time, exactly-two-address notification may be treated as a single plain order with pickup/dropoff/remarks, while integrated-order split rules remain protected by existing dense-order tests.
2026-06-04: Backend outsourcing spec added at `docs/EVENT_SOURCING_RUNTIME_CONTEXT_SPEC.md`. GroupRuntimeContext, Event Store, State Machine, Rule Engine, duplicate merge, and dispatched-order removal belong backend-side; APP only captures events and local attempt timing.
2026-06-06: Python backend runtime context landed under `backend_runtime_context/` and is connected to Reciever.py as a non-blocking side path. Runtime events are stored separately in `runtime_events`, dynamic active orders in `runtime_order_states`, and state changes in `runtime_audit_entries`. `REFRESH_ACTIVE_POOL` and dispatch notices are audit-only until a group rule profile explicitly supports removal; they must not silently clear active orders.
2026-06-06: Runtime context now supports safe active-pool consolidation. A later complete order can absorb an earlier pickup-only row within the 60-second same-group/pickup window. Repeated pool subset refresh is tracked backend-side: when the same dispatcher repeatedly posts the same order pool and a later complete-source pool is a proper subset, disappeared items are marked `DISAPPEARED`. If the disappeared item was already `CLAIM_ATTEMPTED`, it still remains `DISAPPEARED`; disappearance alone is not proof that the user was assigned. If the later pool has only one item, removal requires enough prior history, preventing a single new short post from clearing a larger pool by accident.
2026-06-07: Dynamic order flow is now the Monday target, not a deferred research task. Backend runtime keeps a lightweight Active Order Pool: exact duplicate merge, pickup-only/complete consolidation, same-pickup compatible repost update, immediate-order TTL expiration, and repeated-pool subset disappearance. It intentionally does not import dispatch bot's full driver userId, bid ranking, car-card, full timeline, or Shadow Judge lifecycle.
2026-06-07: `ATTEMPT_RECORD event=user_clicked` now maps to `CLAIM_ATTEMPTED` only when same-group received timestamp matches exactly one active runtime order inside the narrow match window. No-match or multi-match cases only write audit entries and must not remove orders. `IN_TRIP_CHECK` is a separate future state for the in-trip mode and requires explicit evidence that the user was tagged/assigned in the group.
2026-06-06: Dispatch-removal boundary clarified for all groups, including MW. `@driver` is only a driver mention by default. It can mean dispatch only after a same-group driver bid/claim and only if context correlation maps it to one active order. Cancellation, time-change, itinerary-change, and reminder wording override dispatch and must not remove orders.
2026-06-07: Runtime context adds cross-message fragment stitching for split orders. A pickup-only head such as `17:30 + P_TAG` can absorb same-group 60-second fragments starting with `先到`, `再到`, or `中途`. `先到` / `中途` is stored as stop remark; `再到` fills final dropoff. Orphan fragments or ambiguous multi-head matches go to review and must not create independent grid orders.
2026-06-07: Added one-shot dispatch candidate analyzer at `tools/analyze_dispatch_candidates.py`. It replays `system_logs` from SQLite and classifies `DISPATCH_CANDIDATE`, `NOT_DISPATCH_CANCEL_CHANGE_REMINDER`, `AMBIGUOUS_MENTION`, and insufficient-context mentions without mutating DB state. This is for validating dispatch-removal rules before enabling real `DISPATCHED` state changes.
2026-06-08: Backend runtime now correlates `DISPATCH_MENTION_EVIDENCE` with prior same-group `CLAIM_REPLY_EVIDENCE`. A dispatcher `@driver` changes a runtime order to `ASSIGNED_OR_UNAVAILABLE` only when it matches exactly one prior unique claim within the 5-minute window and no cancel/change/reminder cue is present. APP `ORD_...` ids are mapped back to runtime order ids through the original `SHADOW_EVIDENCE` event payload. APP UI consumption is read-only and must not remove/hide/block orders yet.
2026-06-08: Claim/dispatch correlation uses a lightweight pending-claim table, not raw contextual log scanning. `runtime_claim_evidence` stores unique driver claim evidence as `PENDING`; a later valid dispatcher `@driver` consumes it as `CONSUMED` and marks the linked order `ASSIGNED_OR_UNAVAILABLE`. Cancel/change/reminder `@driver` messages do not consume the pending claim and do not remove the order. `runtime_trip_sessions` is now used only when the local user has a prior `CLAIM_ATTEMPTED` record and the dispatcher mention evidence explicitly says `mentions_user_tag=true`.
2026-06-08: Runtime claim evidence is deduplicated before insertion. The same group + driver + APP order id + normalized reply text within a 1-second notification-window records only one pending claim; later duplicates write `runtime_claim_evidence_duplicate_suppressed` audit only. Replay reports now include pending-claim samples and no-recent-claim dispatch samples so dispatch-boundary tuning is driven by observed distribution rather than manual DB inspection.
2026-06-10: Runtime active order TTL changed to 20 minutes. Purpose: keep active orders available long enough for dynamic add/disappear/assigned monitoring under real dispatch delay. This does not relax dispatch safety: `ASSIGNED_OR_UNAVAILABLE` still requires prior same-group claim evidence and no cancel/change/reminder cue. `runtime_trip_sessions` remains the future basis for linking local-user successful claims with driver GPS/order coordinates.
2026-06-10: Runtime pool reconciliation is throttled to at most once every 30 seconds during ingestion. It compares only pools that have settled for at least 30 seconds, then uses a 20-minute rolling lookback window against comparable same-group/same-dispatcher complete pools. This is the dynamic-order-flow definition: an order is treated as disappeared only when it existed in a prior comparable pool, is absent from a later comparable pool, and does not reappear in that pool sequence. This is separate from assignment: `@driver` still does not imply dispatch without prior claim evidence.
2026-06-10: APP grid now consumes backend runtime invalidation states. `EXPIRED`, `DISAPPEARED`, and `ASSIGNED_OR_UNAVAILABLE` remove matching APP order cards from the grid during runtime state refresh. The currently executing accessibility order is not removed mid-flow. `CLAIM_ATTEMPTED` and `IN_TRIP_CHECK` remain visible/readable states and are not treated as invalid removal states.
2026-06-10: Dynamic order flow has two layers. Primary real-time state comes from dispatch events: order appears, driver claim evidence is recorded, dispatcher assignment evidence is matched, then the order can move to `ASSIGNED_OR_UNAVAILABLE` or local-user `IN_TRIP_CHECK` when the evidence is unique and safe. Timestamp/order-pool comparison is the fallback and cleanup layer: `/runtime/order_states` polling triggers time sweep so off-peak periods can still finalize old pools, expire stale orders, and remove disappeared orders even if no new order arrives. Pool comparison must not replace dispatch evidence for assignment; it only handles disappeared/expired/repost cleanup when direct assignment evidence is missing, truncated, or not relevant.
2026-06-10: Dispatch-only fallback added for missing claim notifications. If Android/LINE never emits the driver's short claim reply, a whitelisted dispatcher `@driver` message may still mark an order `ASSIGNED_OR_UNAVAILABLE` only when the notice has an explicit order-type cue such as `派代駕`, no cancel/change/reminder cue exists, and that cue uniquely matches one active same-group/same-dispatcher order within the dispatch window. Plain `@driver 派` without prior claim evidence still does not remove an order.
2026-06-11: Same-pickup repost/merge lookback aligned with the 20-minute active-order TTL for exact normalized pickup matches. This covers the real case where a complete order appears first and a pickup-only decorated repost appears several minutes later. Merge remains conservative: same group, same normalized pickup key, and either pickup-only vs complete evidence or compatible dropoff evidence. This affects de-duplication and active-pool cleanup only; it does not relax dispatch assignment rules.
2026-06-11: LINE foreground visible-message evidence added as a passive side channel. When LINE is already open and Android does not emit notification objects for visible chat bubbles, the Accessibility service records visible order/claim/dispatcher-mention evidence as `FOREGROUND_MESSAGE_EVIDENCE`. Backend runtime accepts `FOREGROUND_ORDER`, `FOREGROUND_CLAIM_REPLY`, and `FOREGROUND_DISPATCH_MENTION` through the same active-order / pending-claim / dispatch-correlation pipeline. This is observability and runtime-state evidence only; it must not click, scroll, send, or relax wrong-send safety gates.
Remaining work: link only the fields needed for dynamic order verification. Full ETA/mention/final action speed optimization is deferred.
```

### 2026-06-02 Optional If Budget Remains

#### PM-20260602-03 `ingest_sequence` / Duplicate Handling Foundation

Status: VERIFY

Purpose:

```text
Reduce repeated grid entries and integrated-order split artifacts by preserving event order.
```

Required behavior:

- Add monotonically increasing local sequence numbers when notifications are captured.
- Preserve notification updates instead of overwriting by notification key.
- Classify repeats:
  - `EXACT_DUPLICATE`
  - `NOTIFICATION_UPDATE`
  - `PARTIAL_DUPLICATE`
- If a pickup-only item exactly matches a recent complete order pickup, treat it as a consolidation candidate, not a new high-risk order.

Acceptance checks:

- Dense / integrated orders no longer create obvious duplicate grid rows when a complete version already exists.
- Notification updates do not erase earlier raw evidence.
- Duplicate classification is visible in audit output.

Implementation note:

```text
2026-06-02: APP assigns monotonic `ingest_sequence` to LINE notification snapshots and carries it into CapturedOrder / SHADOW_EVIDENCE.
Peak precision mode now keeps a list of snapshots per notification key instead of replacing older snapshots with the newest/best one.
When one LINE notification key carries multiple distinct raw texts inside the 280ms window, the APP logs `DUPLICATE_CLASSIFICATION classification=NOTIFICATION_UPDATE` and processes each unique raw text in sequence order.
Exact duplicate ids and semantic repeat drops now log `DUPLICATE_CLASSIFICATION` as `EXACT_DUPLICATE` or `PARTIAL_DUPLICATE`.
Existing pickup-only/complete-order consolidation remains active within the 1-minute matching window and emits `CONSOLIDATED_DUPLICATE`.
2026-06-06: Backend runtime pool state adds the next consolidation layer. Pool item identity is based on normalized pickup text so a complete order and later condensed pickup-only representation can refer to the same operational order. Repeated-pool subset disappearance is intentionally conservative and writes `order_disappeared_from_pool` audit entries for disappeared items.
2026-06-07: `/runtime/active_orders` returns only currently actionable pool states (`ACTIVE`, `CLAIM_ATTEMPTED`). `EXPIRED`, `DISAPPEARED`, and future `IN_TRIP_CHECK` records are retained in audit/state tables but removed from the active API response.
2026-06-06: MW runtime scenarios are covered by backend unit tests: complete MW order absorbs later condensed pickup-only row; repeated same-dispatcher pool shrinking removes disappeared orders; different dispatcher and suspected-truncated subset sources do not remove orders.
Needs real-device verification under high-rate LINE traffic.
```

#### PM-20260602-04 Group Competition Audit

Status: VERIFY

Purpose:

```text
Measure whether other drivers can really claim orders within ~1 second and compare claim speed without recording full group chatter.
This is a temporary verification instrument and can be removed after speed optimization is validated.
```

Required behavior:

- Only monitored LINE groups are considered.
- Only notifications within 10 seconds after a captured order are considered.
- Suspected claim replies are logged separately as `COMPETITION_AUDIT`.
- Match patterns are intentionally narrow:
  - `準`
  - `5`
  - `10`
  - `15`
  - `20`
  - `@dispatcher + road / ETA text`
- Logs include millisecond timestamps and `delta_sec_0_1` for 0.1-second precision review.
- `COMPETITION_AUDIT` must not enter the grid and must not notify Telegram.
- LINE media/system notices and identity-only collapsed summaries are discarded before dispatcher whitelist checks and do not create logs.

Implementation note:

```text
2026-06-02: APP keeps a rolling 10-second recent-order window per monitored group.
If a suspected claim reply appears in that window, it emits `COMPETITION_AUDIT classification=SUSPECTED_CLAIM_REPLY` with order/reply timestamps, delta_ms, delta_sec_0_1, reply sender, group, pickup/dropoff, and ingest_sequence links.
Reciever.py suppresses Telegram owner notification for `COMPETITION_AUDIT`.
2026-06-07: Added overnight dispatch-correlation evidence logs. Non-whitelist driver-like replies now emit `CLAIM_REPLY_EVIDENCE` with claim kind, sender, reply timestamp, nearby recent orders, and whether exactly one recent order matched. Whitelisted dispatcher messages containing `@` now emit `DISPATCH_MENTION_EVIDENCE`. These logs are DB-only, do not enter the grid, do not notify Telegram, and do not change parser/automation behavior. `tools/analyze_dispatch_candidates.py` consumes these tags as structured bid/mention evidence for next-morning dispatch-removal analysis.
2026-06-07: Borrowed the dispatch-bot bid parser boundary without importing its LINE User ID dependency. Robotaxi now classifies claim evidence with `bid_keyword`, `bid_eta`, and optional `bid_report_eta`; examples include `林森10`, `林森準`, `@dispatcher 林森10`, and exact `準/5/10/15/20`. If multiple recent orders exist, the bid keyword is used only to narrow evidence correlation, not to remove orders directly. Order text, car-card text, cancellation/change/reminder text, and full address-like messages are excluded from bid evidence.
Needs real-device verification under live group traffic.
```

#### PM-20260602-05 Release Backend Connectivity Boundary

Status: IN_PROGRESS

Purpose:

```text
Remove phone-side Tailscale/VPN dependency before release while keeping A/B machine topology private.
```

Required architecture:

- Driver APP must connect through a public HTTPS API facade only.
- APP must not contain A-machine Tailscale IP, LAN IP, or B-machine pull channel details.
- A machine remains the backend data center behind the public API facade.
- B machine keeps one-way pull from A machine and is never exposed to the APP.
- Release APK must not be built with a `100.x` private/Tailscale backend URL.

Implementation note:

```text
2026-06-02: Android backend base URL was moved from hardcoded Kotlin constants to the Gradle/build-time `ROBOTAXI_API_BASE_URL` value.
If the value is missing, APP reports `AUTH_API_BASE_URL_MISSING`.
If a release build is accidentally configured with a `100.x` private/Tailscale URL, APP reports `AUTH_RELEASE_PRIVATE_BACKEND_BLOCKED` and refuses backend use.
Debug builds may still be pointed to the private A-machine URL for local testing through a build parameter, but release builds must use the public HTTPS facade.
Remaining release prerequisite: create the public HTTPS facade, e.g. Cloudflare Tunnel / reverse proxy / VPS gateway, and build release APK with that public URL.
2026-06-07: A-machine coordinate enrichment failure was traced to missing runtime environment variables and an old `address_cache` schema. Reciever.py backend geocode requires `MAPS_API_KEY`; `DRIVER_MAPS_API_KEY` is the shared key returned to non-TEST999 clients when configured. Release/startup checks must include the env vars, `address_cache.source/type`, and a known-address geocode probe before using coordinate-missing rates as product evidence.
```

#### PM-20260602-06 LINE Mention Automation Guardrail

Status: DONE

Purpose:

```text
Preserve the real LINE mention token and prevent duplicate `@@dispatcher` text during driver reply automation.
```

Verified technical rule:

- Normal non-MW groups must trigger LINE's mention candidate list with a single `@`.
- After locating the dispatcher candidate, do not paste or type `@dispatcher` as plain text.
- Do not repair mention output by rewriting the whole input field after the mention token exists.
- Do not clear the input after a duplicated mention unless the flow is explicitly being held for manual review.
- If candidate lookup, candidate click, or post-click mention verification fails, the APP may clear the input and retry the same real-mention flow once.
- Mention retry must still use only `@` plus LINE's native candidate click. It must not fall back to plain-text `@dispatcher`.
- After the retry budget is exhausted, the APP must hold / jump-only and must not auto-send.
- The verified working approach is:
  - type only `@` to open LINE's candidate list.
  - find the configured dispatcher candidate.
  - clear only the trigger `@` immediately before candidate click.
  - click the candidate so LINE inserts exactly one real mention token.
  - paste only `space + pickup/road text`, then append ETA.
- MW groups remain no-mention groups and must not enter this mention flow.

Regression risk:

```text
Changing this back to full-text `@dispatcher`, clipboard mention text, or post-selection input rewriting can recreate duplicate `@@` or destroy the real LINE mention token.
```

### 2026-06-04 Must Finish

#### PM-20260604-01 Attempt Record V1 / ETA Critical Path Verification

Status: VERIFY

Purpose:

```text
Verify whether synchronous ETA calculation is slowing driver action in the click -> prefill critical path.
```

Working hypothesis:

```text
Google ETA itself is not the problem.
The risk is placing location lookup + Google ETA wait inside the post-click critical path.
If this wait is longer than competing driver replies, ETA becomes a decision speed bump instead of decision support.
```

Attempt Record V1 minimum fields:

- `attempt_id`
- `received_at`
- `grid_shown_at`
- `user_clicked_at`
- `eta_ready_at`
- `send_result`
- `hold_reason`

Required derived metrics:

- `notification_to_click_ms`
- `grid_to_click_ms`
- `click_to_eta_ready_ms`
- `competition_delta_ms` when `COMPETITION_AUDIT` exists for the same order window.

Attached ingest-layer observation:

```text
Verify whether the fixed 280ms peak notification buffer closes before LINE / Android delivers a fuller notification update.
This is an ingest timing hypothesis only. It must not change parser rules, hold rules, or automation strategy before data exists.
```

Minimum ingest timing log:

- `notification_key`
- `first_ingest_sequence`
- `update_ingest_sequence`
- `delta_ms`
- `first_completeness_score`
- `update_completeness_score`
- `recovered=true/false`
- `decision_changed=true/false` if cheaply available, otherwise calculate in the aggregation script by comparing first-pass and updated decisions.

Verification questions:

- Is `click_to_eta_ready_ms` frequently greater than competing reply `delta_ms`?
- Is the real bottleneck ETA wait, user decision time, LINE jump, mention, or Accessibility prefill?
- Did the driver manually override / send before ETA was ready?
- Do useful notification updates often arrive after the current 280ms buffer window?
- When updates arrive late, do they actually recover missing pickup/dropoff evidence or only repeat noise?
- When an update recovers text, does it actually change the final decision such as `GRID_SHOWN`, `JUMP_ONLY`, `PREFILL_HOLD`, or `AUTO_SEND`?

Rules:

- Do not expand Attempt Record V1 unless the new field can reject or confirm a concrete hypothesis.
- Do not optimize ETA accuracy before measuring whether ETA blocks the critical path.
- Do not move more logic into Hold only because ETA or coordinates are incomplete.
- Do not change the 280ms peak buffer before update-arrival distribution exists.
- A longer buffer is only acceptable if recovery gain is larger than the added grid display delay.
- The final goal is to find the shortest practical delay that minimizes notification truncation while preserving grid speed.
- If data supports it, the buffer may become traffic-rate aware instead of one fixed number.
- Dynamic buffer hypothesis:
  - Low order volume usually means higher competition; keep delay short.
  - High order volume usually means lower per-order competition and higher truncation/update pressure; allow longer delay only when recovery data justifies it.
  - Required buffer delay is inversely related to observed competition speed and directly related to order/update volume.
  - Order volume may be used as an early proxy, but `COMPETITION_AUDIT` reply timing must be used to calibrate real competition pressure.

Possible product change if confirmed:

```text
ETA must move to background prefetch at GRID_SHOWN.
On click, if ETA is already ready, use API ETA.
If ETA is not ready after a short grace window, immediately use the selected fallback value.
Late ETA updates become audit evidence only and must not block prefill/send flow.
```

Acceptance checks:

- A 24-hour report shows hold distribution and the timing metrics above.
- The report separates ETA wait from human decision delay.
- Any ETA critical-path change is based on measured distribution, not assumption.
- Ingest update timing distribution shows whether the 280ms buffer is too short, sufficient, or harmful to grid latency.
- Buffer tuning recommendations include recovery rate, decision-changed rate, and added grid delay, not text-length recovery alone.

Implementation note:

```text
2026-06-02: APP now emits minimal ATTEMPT_RECORD logs for grid_shown, user_clicked, eta_ready, and final_action.
Attempt Record V1 intentionally stays small: attempt_id, received_at, grid_shown_at, user_clicked_at, eta_ready_at, send_result, hold_reason, fallback, eta_source, and derived notification_to_click_ms / grid_to_click_ms / click_to_eta_ready_ms.
Order click flow now records remote-hold jumps, jump-only/manual-hold flows, ETA API/fallback readiness, auto-send click result, and prefill-hold result without changing parser, hold policy, ETA policy, or send behavior.
Peak notification batches now emit INGEST_UPDATE_TIMING only when the same notification key has multiple distinct raw updates in the 280ms window.
INGEST_UPDATE_TIMING records first/update ingest sequence, delta_ms, completeness scores, recovered, and decision_changed hint.
tools/analyze_attempt_timing.ps1 aggregates ATTEMPT_RECORD, INGEST_UPDATE_TIMING, and COMPETITION_AUDIT into docs/attempt_timing_latest.md/json.
tools/run_live_report_triage_once.ps1 now runs the timing aggregation after pulling system logs, so every live triage pull also updates the 6/4 distribution report.
2026-06-03: APP now emits AUTOMATION_TIMING for LINE automation segments: line_event_accepted, line_input_found, mention_trigger_inserted, mention_menu_seen, mention_candidate_found, mention_candidate_clicked, mention_completed, road_pasted, eta_wait_started, eta_pasted, and send_clicked.
The timing report now includes notification_to_grid_ms plus automation key stages: click_to_line_input_found_ms, click_to_mention_completed_ms, click_to_road_pasted_ms, click_to_eta_pasted_ms, and click_to_send_clicked_ms.
Purpose: separate phone/LINE jump delay, mention search delay, road paste delay, ETA paste delay, and actual send-click timing before changing any delay constant.
2026-06-03: Mention failure handling now allows one bounded retry of the same real LINE mention flow before holding. The retry is logged as mention_retry_started / mention_retry_failed_hold and preserves the no plain-text @dispatcher rule.
2026-06-07: APP emits LINE_JUMP_DIAGNOSTIC only after line_input_timeout. It records whether the LINE screen has an input field, whether the target group text is visible, whether the screen looks like LINE home/search, node/text counts, and a short UI text excerpt. This is diagnostic-only and must not change jump, mention, paste, send, or hold behavior.
2026-06-07: Temporary automation-chain diagnostics added for optimization evidence: LINE_JUMP_REQUESTED, LINE_JUMP_FALLBACK_LAUNCH, LINE_EVENT_DIAGNOSTIC, MENTION_FAIL_DIAGNOSTIC, and INPUT_STATE_DIAGNOSTIC. These logs exist to locate jump/LINE event/mention/input contamination failures and can be removed after the current automation optimization stage is verified.
2026-06-07: LINE jump-to-mention timing guard added. After LINE input appears, the APP attempts to scroll the conversation to the bottom and waits for a stable screen signature before inserting `@`. This targets failures where LINE is still loading or auto-scrolling group messages and the mention candidate menu disappears before selection.
No buffer tuning has been performed yet; real-device logs are required before changing the 280ms value or moving ETA out of the click critical path.
```

## Next Work After Active Window

### PM-NEXT-01 Automation State Machine / Decision Layer

Status: TODO

Purpose:

```text
Move from scattered booleans toward explicit decisions:
AUTO_SEND / PREFILL_HOLD / JUMP_ONLY / OBSERVE_ONLY / REJECT.
```

Minimum states:

```text
CAPTURED
ADMITTED
PARSED
GRID_SHOWN
USER_SELECTED
ETA_REQUESTING
ETA_READY
ETA_FAILED
AUTOMATION_STARTED
MENTION_PENDING
MENTION_CONFIRMED
PREFILLED
SENT
PREFILL_HOLD
JUMP_ONLY
MANUAL_REVIEW
REJECTED
```

Acceptance checks:

- Parser-risk orders cannot accidentally reach send.
- Mention failure always lands in hold.
- Unresolved-coordinate orders can prefill but not auto-send.

### PM-NEXT-02 Rule Profile Design Review

Status: TODO

Purpose:

```text
Replace group-specific hard-coded behavior with explicit per-group profile settings.
```

Current concern:

```text
Private messages must not be classified as group orders.
```

Minimum rule:

- A notification must match a configured group profile before group rules are applied.
- Dispatcher name alone is not enough to classify a message as a monitored group order.
- Private chats, one-to-one LINE messages, and unknown notification sources must not inherit group mention rules or car card behavior.

Mention rule model:

```text
FORBIDDEN -> never trigger @; MW-style groups belong here.
REQUIRED  -> must select and verify a real LINE mention; failure means hold.
OPTIONAL  -> only if profile explicitly allows no-mention behavior.
```

Status note:

```text
Design only until admission boundary is proven safe.
```

### PM-NEXT-03 APP Automation P0 Safety Fixes

Status: PARTIAL

Purpose:

```text
Reduce wrong-send and app-freeze risks before broader testing.
```

Tasks:

- 2026-06-08 DONE: `/runtime/active_orders` now requires developer/admin client binding before returning active pool data.
- 2026-06-08 DONE: `/get_demand_data` now requires either B-machine `X-B-Token` or developer/admin client binding, preserving B-machine one-way pull while preventing public unauthenticated demand queries.
- 2026-06-08 DONE: `/get_logs` and `/get_batch_data` now require either B-machine `X-B-Token` or developer/admin client binding before returning logs or batch trajectory/order data.
- 2026-06-08 DONE: Admin maintenance endpoints now require developer/admin client binding: `/add_filter`, `/add_tag`, `/add_landmark`, `/delete_landmark`, `/get_landmarks`, and `/get_unresolved_geocodes`.
- 2026-06-08 DONE: `/api/geocode` now requires normal client token/UID binding before using backend local/Google geocode resources.
- 2026-06-08 DONE: TAG/user-mention notifications no longer bypass monitoring state or dispatcher whitelist. TAG path requires an explicit `@/＠ + userTag` mention, passes pre-admission noise first, and drops non-whitelisted senders.
- 2026-06-08 DONE: MW no-mention behavior is now based on configured monitored MW dispatch groups via `OrderRepository.isNoMentionGroup()`, not arbitrary `group.contains("MW")`.
   - 2026-06-08 DONE: If ETA paste produces a leading double-`@`, the flow records `double_at_before_send`, sets `activeHoldForReview`, and cannot auto-send.
   - 2026-06-08 DONE: Accessibility execution now blocks if the active root package is not LINE before writing into any `EditText`.
   - 2026-06-08 DONE: Client authorization false-negative mitigation. APP keeps the last successful `/client_config` authorization valid for 10 minutes instead of 2 minutes, while still refreshing every 30 seconds and triggering a background refresh when automation checks see stale config. Backend `/disable` still takes effect on the next successful refresh; network-isolated clients fail closed after the 10-minute hard TTL.
   - 2026-06-08 DONE: `/client_config` success timestamp is now Compose-observable state and successful config application clears request-in-flight state, preventing the UI from staying on "authorization status pending update" after a valid 200 OK backend response.
   - 2026-06-08 DONE: Reciever Flask gateway process now runs with `threaded=True` and runtime-order/audit indexes, preventing slower `/runtime/order_states` polling from blocking `/client_config` authorization refresh through Cloudflare Tunnel.
   - 2026-06-08 DONE: A-machine watchdog launcher added. `watch_dog.py` now keeps Reciever, Cloudflare Tunnel, and `keep_awake.ps1` alive; `start_robotaxi_watchdog.cmd` starts the guard, and `install_robotaxi_watchdog_startup.ps1` installs a Windows Startup shortcut so only the watchdog needs to be opened after boot/login.
   - 2026-06-08 DONE: `watch_dog.py` now performs `/client_config` health probes, not only process checks. If local `/client_config` fails, restart Reciever; if local succeeds but public `https://api.rtx-helper.uk/client_config` fails, restart cloudflared.
   - 2026-06-09 DONE: If input clear leaves any residual text, the flow records `input_not_empty_after_clear`, sets `activeHoldForReview`, and cannot auto-send.
- Verify input box clear before pasting; if clear cannot be verified, hold.
- Reacquire Accessibility root after `ACTION_SET_TEXT`; do not trust stale nodes.
- Limit Accessibility scan node count, depth, and time.
- Peak notification buffer must not overwrite different snapshots sharing the same notification key.
- Order updates from callbacks must be applied on the main thread using stable order IDs, not delayed indices.

Acceptance checks:

- Failed clear never sends.
- Mention candidate scan timeout lands in hold, not ANR.
- Burst notifications preserve separate evidence records.

## Parser And Report Work

### PM-PARSER-01 Live Report Parser Cleanup

Status: ONGOING

Purpose:

```text
Keep daily parser report rate under 1 percent while refusing unsafe inference.
```

Rules:

- Use original raw text first.
- Do not create parser rules from truncated/corrupted notification evidence.
- Do not infer missing pickup/dropoff from time or habit.
- Only clear, repeatable, verified cases become parser tests.
- Coordinate-unresolved pickup can show in grid.
- Coordinate absence by itself must not become an automation hold or parser-risk blocker.
- ETA failure / unknown coordinate should be treated as evidence for backend enrichment and UI warning unless another decision-layer risk exists.

Current target:

```text
Parser report rate < 1 percent per day.
Wrong-send rate = 0.
```

## Security And Commercialization Backlog

### PM-SEC-01 Closed-Test APK Safety

Status: PARTIAL

Imported from `MVP_SECURITY_TODO.md` Phase 5.

Hard rule:

- Production driver APK/AAB identity is stable: fixed package id, fixed release signing key, fixed production backend channel.
- Production driver APK/AAB must be Release/R8/minify. Debug signing is never acceptable for driver distribution.
- Debug/test APKs must use a separate package id and must be stored under the debug artifact folder.
- Release/R8 driver artifacts must be stored under the release artifact folder.
- If package id or signing key changes, treat it as a breaking reinstall release and get explicit owner approval first.
- APK-only reverse engineering must not reveal reusable secrets, admin capability, backend maintenance flow, premium decision logic, assignment/state-machine logic, ML/rule correction logic, or enough implementation detail for an LLM-assisted copycat to reproduce the service from the client package alone.

Tasks:

- Check APK/AAB for hard-coded Telegram bot token, Google API key, admin token, owner chat id, Cloudflare credential, private backend URL, B-machine URL, TEST999 default token, and sensitive endpoints.
- Check token / UID / Google API key storage.
- Confirm logs do not output full token, API key, or sensitive user content.
- Confirm debug build exposure is acceptable for closed testing.
- Keep R8/minify release candidate available for broader closed testing.
- Verify release package id matches the previous production driver package id.
- Verify release certificate fingerprint matches the previous production driver certificate fingerprint.
- Verify versionCode/versionName are intentional.
- Verify backend feature flags, premium state, token state, and API-key selection are server-controlled, not hard-coded in the APK.
- Verify short-lived permission/cache behavior still fails closed after token revoke/disable.
- Verify Token + Device UID binding still blocks copied token reuse.
- Verify abnormal backend behavior can disable or block a token/device without rebuilding the APK.
- If Play distribution is used, evaluate Play Integrity for copied APK / modified client risk before wider release.

### PM-SEC-02 Management API Minimum Defense

Status: TODO

Imported from `MVP_SECURITY_TODO.md` Phase 1.

Tasks:

- Build admin endpoint inventory.
- Protect write endpoints such as `/add_landmark` and token control APIs.
- Add admin token or equivalent authentication.
- Validate landmark input fields.
- Avoid hard delete for critical assets; prefer disable or reversible change.

### PM-SEC-03 Admin Write Audit And Recovery

Status: TODO

Imported from `MVP_SECURITY_TODO.md` Phase 2 and Phase 8.

Tasks:

- Record admin writes with actor, endpoint, timestamp, before/after, and reason.
- Snapshot critical data before bulk maintenance.
- Add DB backup / restore procedure.
- Rehearse recovery for bad landmark, bad token state, DB damage, and service restart.

### PM-SEC-04 Role Permission Matrix

Status: TODO

Imported from `MVP_SECURITY_TODO.md` Phase 3.

Roles:

- `developer`
- `driver`
- `admin_bot`
- `maintenance_agent`

Rules:

- Endpoints must check role, not only token existence.
- Token delete should become disable.
- Token / UID rebinding must not happen silently.

### PM-SEC-05 Security Testing Before Paid MVP

Status: DEFERRED

Imported from `MVP_SECURITY_TODO.md` Phase 4, 6, 7, 9, 10.

Tasks:

- API data pollution tests.
- Dependency / secrets checks.
- A-machine firewall and Tailscale review.
- Alert thresholds for management API, ETA fail, UID binding failure, server errors.
- Controlled AI code review and threat modeling.
- AI red-team only in an isolated test environment.

## Longer-Term Product Backlog

### PM-LATER-01 OD Flow / Dispatch Features

Status: DEFERRED

Imported from `OD_FLOW_ARCHITECTURE.md`.

Reason:

```text
OD flow is valuable for fleet dispatch strategy, but current priority is APP safety and auditability.
```

Future phases:

- replay from existing `captured_orders`.
- side-table write path.
- time-tide route samples.
- zone / cluster flow graph.

### PM-LATER-02 Identity Resolver

Status: DEFERRED

Decision:

```text
Do not implement inside Robotaxi APP now.
```

Reason:

- Notification capture and Accessibility cannot reliably obtain LINE `userId`.
- Internal alias matching is possible, but it does not solve true LINE identity.
- Wait until the separate `dispatch_bot_saas` project accumulates webhook identity data, then evaluate whether its identity mapping can safely inform Robotaxi.

### PM-LATER-03 Layered Emergency Stop

Status: DEFERRED

Reason:

```text
Existing token-level backend disable is enough for the immediate Alpha window.
```

Future layers:

- global disable.
- token disable.
- group disable.
- auto-send disable only.
- observe-only mode only.

### PM-DEV-04 Debug Automation Artifact Policy

Status: ACTIVE

Decision:

```text
Do not produce separate "safe" debug automation APKs unless explicitly requested.
Debug automation testing uses the aggressive variant as the normal test artifact.
Release artifacts remain Release/R8/minified and separate from Debug artifacts.
```

Reason:

- Maintaining both safe and aggressive debug APKs caused unnecessary install/package confusion.
- The aggressive path is now the expected test baseline for owner-side validation.
- Production driver builds must still follow Release/R8 signing and safety gates.

## Document Ownership Rules

Keep:

- `APP_RUNTIME_POLICY.md`: runtime behavior and safety policies.
- `CURRENT_DEVELOPMENT_STATUS.md`: project status snapshot and historical context.
- `REPORT_CLASSIFICATION.md`: report classification rules.
- architecture docs: design reference only.
- release notes: historical release record.

Do not use as active todo:

- `MVP_SECURITY_TODO.md`
- `parser_sprint_status.md`
- old parser replay reports
- report triage outputs
- closed test release notes

If a new active task is discovered, add it to this file instead of creating another todo document.
