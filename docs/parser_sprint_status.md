# Parser Sprint Status

Status: historical sprint record, not the active project task list.

Active parser/report work is tracked in `docs/PROJECT_MANAGEMENT.md`.
Keep this file only as a record of completed parser sprint work until the owner deletes or archives it.

## Goal

Prepare the order parser for the 2026-05-10 closed test by making failures safe and making common dispatch formats testable.

## Completed

- Imported live report/failure cases from A-machine into `docs/parser_cases_pending.json`.
- Kept pending live cases out of unit tests until their `expected` values are reviewed.
- Converted `TRAINING_SAMPLES.md` rules into regression tests.
- Added high-frequency live patterns from pending cases:
  - MW complete order with `上車●` and next-line pickup.
  - MW driver tagged reports such as `@派單MW市區單 ... 上車/目地/時間/日期` are ignored as noise.
  - Fleet code landmark order, such as `K 吉星港式飲茶`.
  - Inline suffixes like `蘆洲復興路244號上車`.
  - Inline destination tag on the same line, such as `松江南京6號出口[D_TAG]淡水`.
  - MG/MD decoration tails are cut before they pollute the order.
  - Generic district destination such as `板橋` for later fare/distance logic.
  - `接到` destination phrasing.
  - Conversational request: `現在在 A，要回 B`.
  - Destination-only message remains a failure and does not become a successful order.
  - Pure decoration text and malformed fleet-code-only messages are guarded against false success.
- Added 2026-05-08 heartbeat batch coverage:
  - Standalone `[P_TAG]` / `[D_TAG]` lines, such as `林森北路131號` to `臥龍街268號`.
  - `[D_TAG]下車：...` destination labels without polluting destination text.
  - Full-width colon tags like `[P_TAG]：新店區安忠路57巷3號`.
  - Fleet-code landmark pickup `G 林森北首席` with generic district destination `桃園` and remarks.
  - LINE sticker notifications such as `D 傳送了貼圖` are ignored as non-orders.
- Added 2026-05-08 live field batch coverage:
  - Fleet-code and pickup time prefixes such as `X 1830松山機場[D_TAG]永和 休旅+100`.
  - Destination remarks are split from the destination when they look like vehicle/fare notes, such as `休旅+100`.
  - Fleet-code inline destination orders such as `S 蘆洲區中興街89號[D_TAG]新莊後港一路`.
  - Pickup suffix with next-line destination, such as `土城延吉街365號上車` followed by `民權東路三段60巷13弄42號`.
  - Reservation labels where the actual address is on the next line after `上車：` / `下車：`.
  - MW official order with `Line名字` noise, same-line `上車●...`, and `目地：...` destination.
  - MW header with only time remains a failed order and does not trigger success.
- Added 2026-05-09 integrated-order safety coverage:
  - Dense integrated lists are split when two pickup-like addresses appear before the first destination cue.
  - Single-line `A 到 B` flow parsing no longer crosses line breaks into the next order.
  - Pickup-only first entries stay pickup-only instead of stealing the destination from the next entry.
  - Standalone `中壢` is accepted as a destination alias for fare/distance logic.
- Added 2026-05-09 report triage tooling:
  - `tools/triage_reports.ps1` reads live report exports and writes `docs/report_triage_latest.md/json`.
  - `tools/correlate_reports_with_logs.ps1` matches failed reports to nearby system logs by timestamp.
  - `tools/render_report_triage_html.ps1` writes `docs/report_triage_dashboard_latest.html` with visual summaries, filters, and parser-to-raw-text comparison for operator review.
  - Current historical correlation found no embedded/strong raw text matches, so existing reports must not be treated as parser ground truth without operator review.
- Added raw-text evidence to future failed reports:
  - `AUTO_REPORT` now includes `原文全文`, `解析片段`, and `內容`.
  - `tools/import_parser_cases.py` now prefers `原文全文` before `解析片段` and `內容`.
  - This lets tomorrow's reports be matched by original notification text and timestamp before parser tests are created.
- Added 2026-05-09 confirmed live fix:
  - School landmark pickups such as `實踐大學` are accepted when paired with a clear destination tag.
  - KTV/community landmark flow such as `好樂迪錦州店到仙境傳說社區` is accepted.
  - Venue pickup such as `大直典華` is accepted when paired with a clear destination tag.
  - Pickup-only request label such as `叫車：110臺北市信義區興雅里松高路11號` is accepted as a pickup-only order.
  - Ride-to destination cue such as `三芝國中門口公車站` + `搭到淡水真理大學` uses the previous pickup line instead of parsing `搭` as pickup.
  - Blank-line destination continuations such as `板橋區華江一路119號` + `到：新店區北新路一段165號` stay in one order instead of becoming a destination-only failure.
  - Tagged dispatch forms with a blank line between `上車` and `下車` stay in one order.
  - Inline `叫車：A 到 B` removes the request label from pickup before validation.
  - Header-only `市區叫車` chunks without digits are filtered so they do not become extra orders.
  - Notification listener collects `EXTRA_TEXT`, `EXTRA_BIG_TEXT`, `EXTRA_TEXT_LINES`, `EXTRA_MESSAGES`, `EXTRA_HISTORIC_MESSAGES`, title, big title, conversation title, subText, summaryText, infoText, and tickerText before choosing the best raw text.
  - Failed AUTO_REPORT packets now include `疑似通知截斷` and a notification-field summary so truncated LINE previews can be diagnosed.
  - Triage classifies MW pickup-only notifications and very short pickup tails as `NOTIFICATION_TRUNCATED / blocked_missing_raw` instead of parser ground truth.
  - Regression test: `parsesSchoolLandmarkPickupWithTaggedDestination`.
  - Regression test: `parsesKtvPickupToCommunityDestination`.
  - Regression test: `parsesMwVenuePickupWithGenericDistrictDestination`.
  - Regression test: `parsesPickupOnlyRideRequestLabel`.
  - Regression test: `parsesPickupLineWithRideToDestinationCue`.
  - Regression test: `keepsBlankLineDestinationCueWithPreviousPickup`.
  - Regression test: `keepsBlankLineTaggedDestinationWithPreviousPickup`.
  - Regression test: `parsesRideRequestLabelWithInlineFlow`.
  - Regression test: `keepsColonPickupWithBlankLineTaggedDestination`.
  - Regression test: `keepsYoyoCityOrderWithBlankLineBetweenPickupAndDestination`.

## Current Safety Rule

The parser may accept generic district names as destination values because later fare logic will use bird-distance thresholds such as `11.33 km`.

For pickup values, the parser still rejects headers and placeholders such as:

```text
MW市區單
時間：現在
上車
馬偕預約：
到皆標...
```

These should not trigger automation without a real pickup or valid landmark.

## Verification

Current parser tests:

```text
35 parser tests, 36 total unit tests, all passing
```

Run:

```powershell
.\gradlew.bat testDebugUnitTest
```

Latest build:

```powershell
.\gradlew.bat assembleDebug
```

Status: passing.

Latest verification:

```text
2026-05-09:
.\gradlew.bat testDebugUnitTest -> pass
.\gradlew.bat assembleDebug -> pass
2026-05-09 live triage:
.\gradlew.bat testDebugUnitTest -> pass
2026-05-09 live triage landmark batch:
.\gradlew.bat testDebugUnitTest -> pass
2026-05-09 live triage venue batch:
.\gradlew.bat testDebugUnitTest -> pass
2026-05-09 live triage pickup-label batch:
.\gradlew.bat testDebugUnitTest -> pass
2026-05-09 live triage ride-to cue batch:
.\gradlew.bat testDebugUnitTest -> pass
.\gradlew.bat assembleDebug -> pass
2026-05-09 live triage blank-line destination batch:
.\gradlew.bat testDebugUnitTest -> pass
.\gradlew.bat assembleDebug -> pass
2026-05-09 live triage city-call header batch:
.\gradlew.bat testDebugUnitTest -> pass
.\gradlew.bat assembleDebug -> pass
2026-05-09 notification field capture batch:
.\gradlew.bat testDebugUnitTest -> pass
.\gradlew.bat assembleDebug -> pass
2026-05-10 live triage landmark batch:
.\gradlew.bat testDebugUnitTest -> pass
2026-05-13 live triage parser batch:
.\gradlew.bat testDebugUnitTest --rerun-tasks -> pass
2026-05-13 weighted candidate scoring trial:
.\gradlew.bat testDebugUnitTest --rerun-tasks -> pass
.\gradlew.bat assembleDebug -> pass
```

Latest APK:

```text
app/build/outputs/apk/debug/app-debug.apk
```

Size: `12,435,164` bytes.

SHA-256: `96F2B36130D64DD62ED6DBC3DF3DB0238202E6790E56C88762912DF8DC1EF641`

## 2026-05-13 Live Triage

Baseline:

```text
Previous latest report id: 26447
Previous latest report timestamp: 2026-05-12 09:42:15
Current latest report id: 27875
Current latest report timestamp: 2026-05-13 01:21:14
```

New report rate:

```text
New reports: 17
New successful captured orders: 1468
Observed total: 1485
Report rate vs successful captured orders: 1.16%
Report rate vs observed total: 1.14%
```

Parser changes added from clear new cases:

- Parse conversational `我叫車。從A到B` requests as A -> B.
- Treat `ASAP` after a destination address as a remark instead of part of the destination.
- Accept `汐止` landmarks and `家商` school names as selectable location signals.
- Ignore driver car cards even when their reminder text says `請準時上車`.

Replay after importing latest cases:

```text
Total pending replay cases: 437
Success: 280
Failed: 127
Ignored / non-order: 30
Not successful: 157
```

Most remaining new reports are blocked by truncated notification text, such as only `上車●`, only a partial pickup like `上車●南京東`, or destination-only text like `到淡水區鄧公路32巷1號`. These should stay out of parser rules until full raw message text is available.

## 2026-05-13 Candidate Scoring Trial

Added a conservative pre-parser candidate score. This does not replace the deterministic pickup/destination parser; it only decides whether a text block is worth entering parser evaluation.

Current positive signals:

```text
[P_TAG] / [D_TAG]
flow A 到 B
從 A 到 B
road/address structures such as 路/街/大道 + 段/巷/弄/號
city/district + address structures
strong location keywords such as hospitals, stations, schools, venues, and districts
time format
location evidence in the first 3 lines
```

Current negative signals:

```text
driver card fields such as 司機/駕駛/車型/車色/車號/車牌/電話
回金/月費/勿擅自未收款/徵司機/群規
bare pickup placeholders such as 上車●
standalone boarding reminders such as 請準時上車
```

Formal order scaffolds such as `MW市區單 + 時間` are still allowed into parser even when incomplete, so they can remain visible as `missing_pickup` instead of disappearing from diagnostics.

Replay after this trial:

```text
Total pending replay cases: 437
Success: 274
Failed: 116
Ignored / non-order: 47
Not successful: 163
```

The increase in ignored cases is expected for now because the candidate gate is intentionally more conservative. Future tuning should inspect ignored cases before raising or lowering thresholds.

## Remaining Work

- Review `docs/parser_cases_pending.json` in batches of 10 to 20 cases.
- Fill confirmed `expected` values and set `review_status` to `confirmed`.
- Convert confirmed cases into `OrderParserTest.kt`.
- Continue expanding local district/place aliases used for fare estimation.
