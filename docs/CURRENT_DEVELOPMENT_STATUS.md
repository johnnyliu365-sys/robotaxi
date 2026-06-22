# Robotaxi Current Development Status

Last updated: 2026-06-01 Asia/Taipei

## Current Stage

Project stage: Alpha / pre-MVP closed testing.

The system is no longer just a concept prototype. It already has a working Android APP, A-machine Reciever data center, B-machine logic/watchdog workflow, Telegram onboarding/reporting support, parser test set, and live report feedback loop.

Current priority is not adding more features. The priority is stabilizing the Android APP enough for driver testing and later small-scale paid testing.

## Main Product Goal

Target users:

- Automated fleet operators.
- Logistics companies preparing to transition toward dispatch automation.
- Local driver fleets and dispatch groups.

The Android APP is only one data collection and execution probe. It is currently the hardest part because it depends on LINE UI, Android accessibility, notification behavior, and phone-specific restrictions.

## Top-Level Engineering Constitution

Highest priority:

- Wrong-send rate is more important than parser success rate.
- Missing a job is acceptable during Alpha testing. Sending the wrong text, wrong mention, wrong ETA, or wrong car card is not acceptable.
- When evidence is incomplete or system state is uncertain, the correct behavior is safe hold, jump-only, or manual review.
- The system must not invent missing facts from timing, habit, group pattern, or prior cases.
- The system must not take screen control, switch pages, or interrupt the driver's active operation just to recover missing data.

Short principle:

`寧可不送，也不可錯送。`

## Current Highest-Risk Area

Highest-risk area: Android APP automation.

Key reasons:

- LINE mention has no official API. The APP must operate through Accessibility UI behavior.
- LINE suggestion menu rendering is inconsistent across phones and LINE versions.
- Phone brands and Android versions differ, especially battery/background/accessibility restrictions.
- A parser failure usually means missing a job, but an APP automation failure can cause wrong posting or group-rule violation.

## Latest APP Automation Policy

### Normal Non-MW Order

If automatic mention succeeds:

1. Jump into LINE group.
2. Trigger `@`.
3. Click the dispatcher mention candidate.
4. Paste `roadName + ETA`.
5. Send message.
6. Send the group-bound car card.

### Non-MW Mention Failure

If automatic mention fails:

1. Do not paste plain-text `@dispatcher`.
2. Paste only `roadName + ETA`.
3. Do not send.
4. Do not send car card.
5. Driver manually marks dispatcher and sends.

Purpose: avoid fake mention text such as `@dispatcher roadName ETA` being sent without a real LINE mention.

### MW Group Exception

MW group rule remains unchanged:

- Do not mention dispatcher.
- Normal successful order may paste `roadName + ETA`.
- Parser-risk / mention-only flows must not accidentally apply non-MW mention behavior.

### Parser-Failed Pickup Orders

If pickup cannot be parsed:

1. Grid displays original text.
2. Road field shows unresolved pickup state.
3. Click jumps into LINE.
4. It only attempts mention if group requires mention.
5. It does not paste `roadName + ETA`.
6. It does not send.

Purpose: prevent destination from being mistaken as pickup roadName.

## Recent Completed Changes

### APP

- Added `activeMentionOnly` state for parser-risk jump-only flow.
- Added `activeMentionVerified` state so pure text fallback is not treated as real mention.
- Changed mention failure fallback:
  - Before: fallback could paste `@dispatcher roadName ETA`.
  - Now: fallback pastes only `roadName + ETA` and holds without sending.
- Parser-failed pickup orders now show original content and jump-only behavior.
- Parser-failed pickup cannot inject destination into `roadName`.
- Added duplicate-order reduction for same pickup / incomplete integrated split cases.
  - Duplicate comparison now uses the parsed pickup text rather than a later prefetched coordinate, so local geocode enrichment cannot break exact pickup consolidation.
- Added report consolidation for dispatcher condensed lists:
  - A pickup-only entry is not counted as a parser failure when a prior complete entry in the same group has an exactly equal pickup within 120 seconds and only one matching destination exists.
  - The condensed entry is retained as `CONSOLIDATED_DUPLICATE` trace data instead of becoming an `AUTO_REPORT`.
  - Truncated notifications, unmatched pickup-only entries, or conflicting complete destinations remain held for review.
- Single-address pickup-only orders are labeled as missing dropoff / review-only, not parser failure:
  - They still cannot auto-send.
  - They can prefill pickup ETA and hold for manual confirmation.
  - Manual reports for this shape classify as `PICKUP_ONLY_NO_DROPOFF`.
- Pickup text that parses successfully but cannot yet be resolved to a trusted local coordinate is still shown in the grid:
  - The grid keeps the parsed pickup text instead of replacing it with an unresolved-address placeholder.
  - The click flow still jumps into LINE, performs the normal mention path, pastes pickup text, and attempts Google ETA using the pickup text.
  - If ETA fails or times out, the selected fallback button value is used.
  - The message is held for manual confirmation and is not auto-sent. The UI label is `上車座標未解析・ETA需人工確認`.
  - This is a `HOLD` decision, not `JUMP_ONLY`, because the parsed pickup evidence exists but the ETA target is not fully trusted.

### Parser / Report Handling

- Recent parser work focused on:
  - Common POI aliases.
  - Airport aliases.
  - Ride-to wording variants.
  - Self-location flow patterns.
  - Keeping unclear/truncated cases out of hard parser changes.
- Current parser quality target:
  - Parser report rate under 1 percent of daily grid orders.

### Watchdog / Ops

- A-machine `watch_dog.py` heartbeat to B-machine `watchdog_agent.py` every 30 minutes.
- B-machine alerts if A-machine watchdog heartbeat is missing.
- Network recovery and Tailscale restart behavior have been tested.

## Current KPI Targets

Primary targets before broader release:

- Wrong-send rate: 0. This outranks parser success rate.
- Parser report rate: under 1 percent per day.
- Mention failure rate: first target under 3 percent, later under 1 percent.
- APP crash rate: 0 or near 0.
- General notification-to-grid latency: under 1 second.
- Peak notification-to-grid latency: under 2 seconds.
- ETA fallback behavior: must never block the flow.
- KPI/reporting must separate parser failure, notification source failure, ETA/geocode failure, and automation failure.

## Current Priority Order

1. Stabilize APP mention automation.
2. Ensure every failure mode becomes safe hold / manual handoff, not wrong send.
3. Reduce notification truncation impact.
4. Continue parser and integrated-order split cleanup from live reports.
5. Improve POI / landmark / geocode fallback data.
6. Expand driver testing only after APP automation risk is reduced.

## Active Project Management

The active task list and backlog have been centralized in:

`docs/PROJECT_MANAGEMENT.md`

Rule:

- Read `docs/PROJECT_MANAGEMENT.md` before starting each work session.
- Do not add new active todo lists to this status document.
- This file remains a status snapshot and context record, not the source of active task ownership.

## Product Phase Notes

### Parser Evidence Packet Migration

Current phase: Alpha / pre-MVP closed testing.

Short-term implementation:

- Keep the existing `ParsedOrder.pickup` / `destination` fields so the current UI and automation flow keep working.
- Add evidence fields to `ParsedOrder`:
  - `pickupConfidence`
  - `dropoffConfidence`
  - `riskFlags`
  - `dropoffCandidates`
- Treat parser output as an evidence packet, not a final business decision.
- Decision logic must continue to prefer safe hold / manual handoff when confidence or risk is unclear.

Minimum source quality states:

- `SOURCE_COMPLETE`: notification object contains enough evidence for normal parser and decision flow.
- `SOURCE_SUSPECTED_TRUNCATED`: notification text appears incomplete, shortened, or missing expected paired fields.
- `SOURCE_GROUP_SUMMARY`: Android/LINE supplied a group summary rather than a single actionable order message.
- `SOURCE_CORRUPTED`: text is unreadable, malformed, mixed from unrelated notifications, or otherwise unsafe as evidence.

Minimum decision layer shape:

- `ParserRiskDecision.AUTO`: evidence is complete enough for the configured group rule and automation path.
- `ParserRiskDecision.HOLD`: evidence is mostly usable but requires no-send hold before the driver confirms.
- `ParserRiskDecision.JUMP_ONLY`: jump into LINE context only; do not paste route/ETA payload.
- `ParserRiskDecision.MANUAL_REVIEW`: keep evidence for review/reporting; do not execute order automation.
- `ParserRiskDecision.REJECT`: ignore as non-order, car card, chatter, or unsafe mixed source.

Short-term rule: even before the full three-layer refactor, UI and automation decisions should converge toward this minimal decision vocabulary instead of adding scattered booleans.

Truncated notification rule:

- Principle: `缺失資訊不可被補完，只能被重新取得。`
- Parser and notification handling may only preserve evidence that was actually captured.
- If notification text is likely truncated, mark it as `NOTIFICATION_TRUNCATED` / `isLikelyTruncated`.
- Preserve the raw notification text and show recognizable fragments in the grid.
- Do not auto reply, do not auto order, and do not paste road name / ETA from truncated evidence.
- Keep the case in manual review.
- Do not send truncated fragments into backend order submit, alias, landmark, or coordinate cache flows.
- Any text from `SOURCE_SUSPECTED_TRUNCATED`, `SOURCE_GROUP_SUMMARY`, or `SOURCE_CORRUPTED` must not be used as parser training evidence, parser-rule justification, alias creation evidence, landmark creation evidence, or cache seed.

Notification observability rule:

- Before treating a suspected truncation as irrecoverable, inspect the full Android `Notification` object evidence.
- `OrderNotificationService` now builds a `NotificationEvidence` dump from `sbn.notification.extras`, including known text fields, message arrays, text lines, and every raw extras key/value.
- `NOTI_DUMP` is written to Logcat when debug mode is enabled or the selected notification text looks incomplete.
- AUTO_REPORT entries include the evidence dump so report triage can tell whether LINE/Android supplied a better field than the one selected for parsing.
- Parser rules should not be expanded to compensate for missing notification fields until this evidence dump proves the field is actually absent.
- Observability must distinguish between missing parser capability and missing source evidence. These are different problems and must not be merged in reports.

User-control boundary:

- The APP may observe notifications and prepare a safe action, but it must not take over the screen just to recover missing text.
- It must not open LINE message bubbles, scroll conversations, OCR the screen, or interrupt the driver unless the driver explicitly clicked a grid item or enabled a future explicit recovery mode.
- Non-invasive notification observation remains the default source of truth during Alpha testing.

Later productization phase:

- Split the order pipeline into three explicit layers:
  - Parser: extracts evidence from raw text.
  - Decision layer: decides auto-send, jump-only, mention-only, manual review, or reject.
  - UI/automation layer: executes only decisions from the decision layer.
- Do this after the current APP automation and parser report rate are stable, because a full split would touch too many moving parts before closed testing is stable.

## Files Recently Touched In This Stabilization Pass

- `app/src/main/java/com/example/myapplication/OrderAccessibilityService.kt`
- `app/src/main/java/com/example/myapplication/MainActivity.kt`
- `app/src/main/java/com/example/myapplication/OrderRepository.kt`
- `app/src/main/java/com/example/myapplication/OrderNotificationService.kt`
- `app/src/main/java/com/example/myapplication/OrderParser.kt`

## Verification Status

Latest verification after parser evidence and truncated-notification changes:

- `.\gradlew.bat testDebugUnitTest` passed.
- `.\gradlew.bat assembleDebug` passed.

Latest APK path:

`C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication\app\build\outputs\apk\debug\app-debug.apk`

## Historical Real-Device Verification Notes

The previous stabilization pass required real-device checks for:

- normal non-MW mention success.
- non-MW mention failure hold behavior.
- MW no-mention flow.
- parser-failed pickup jump-only behavior.
- parsed-pickup / unresolved-coordinate hold behavior.
- mention trace logs and manual reports after real tests.

Active verification tasks must now be tracked in `docs/PROJECT_MANAGEMENT.md`, not in this status snapshot.

## Operating Rule

Do not prioritize new features until APP automation can satisfy:

- No wrong sends.
- Safe fallback for mention failure.
- Parser-risk orders do not hard-send.
- Report rate and automation failure rate are measurable from logs.
