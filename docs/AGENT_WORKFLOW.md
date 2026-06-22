# Robotaxi Agent Workflow

## Working Directory

All autonomous work should stay inside this workspace copy:

```text
C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication
```

Do not modify the original desktop ZIP or overwrite the main project without explicit approval.

## Current Task Boundary

Goal:

```text
Expand order parsing tests and rules.
```

Allowed to modify:

```text
app/src/main/java/com/example/myapplication/OrderParser.kt
app/src/test/java/com/example/myapplication/OrderParserTest.kt
docs/
tools/agent_notify.py
.env.agent.local.example
```

Do not modify without explicit approval:

```text
app/src/main/java/com/example/myapplication/OrderAccessibilityService.kt
app/src/main/java/com/example/myapplication/TrackingService.kt
Reciever.py database schema
logic_engine.py training data format
the original ZIP file
```

Never run destructive commands:

```text
Remove-Item
git reset
commands that overwrite the original project or ZIP
unknown installers or dependency downloads
```

## Required Verification

Before reporting completion, run:

```powershell
$env:JAVA_HOME='C:\Program Files\Android\Android Studio\jbr'
$env:ANDROID_HOME='C:\Users\GameBoy\AppData\Local\Android\Sdk'
$env:ANDROID_SDK_ROOT=$env:ANDROID_HOME
$env:PATH="$env:JAVA_HOME\bin;$env:ANDROID_HOME\platform-tools;$env:PATH"
.\gradlew.bat testDebugUnitTest
```

## Parser Case Import

The A/B machine architecture should stay one-way:

```text
A machine: Reciever.py and live robotaxi_monitor.db
B machine: logic_engine.py, Codex agent workspace, parser tests
```

Do not run another live `Reciever.py` on B machine unless explicitly requested. Import parser cases from A machine by HTTP GET:

```powershell
python tools/import_parser_cases.py --limit 200
```

The importer reads `A_MACHINE_URL` from `.env` or `.env.agent.local` and calls:

```text
/get_logs?tags=AUTO_REPORT,FAILED_ORDER,MANUAL_REPORT&limit=...
```

Output:

```text
docs/parser_cases_pending.json
```

Workflow:

```text
live robotaxi_monitor.db
  -> import failed/report cases by GET
  -> review docs/parser_cases_pending.json
  -> fill expected pickup/destination/time/remarks
  -> convert confirmed cases into OrderParserTest.kt
  -> fix OrderParser.kt
  -> run .\gradlew.bat testDebugUnitTest
```

Pending cases must not be treated as ground truth until the `expected` block is filled and reviewed.

Optional when preparing a tester APK:

```powershell
.\gradlew.bat assembleDebug
```

## Telegram Permission Notifications

Use Telegram only to notify the user that Codex is waiting for approval. Telegram does not grant Codex permissions.

Setup:

1. Copy `.env.agent.local.example` to `.env.agent.local`.
2. Fill in `TELEGRAM_BOT_TOKEN`.
3. Fill in `TELEGRAM_CHAT_ID`.
4. Test with:

```powershell
python tools/agent_notify.py "Robotaxi Agent test notification."
```

Suggested notification wording:

```text
Robotaxi Agent needs Codex approval:
Command: .\gradlew.bat testDebugUnitTest
Reason: verify parser changes
Risk: low, writes only Gradle build outputs
Please approve through remote desktop.
```

If Telegram sending fails, keep working only when no new approval is required; otherwise stop and report the blocker in Codex.
