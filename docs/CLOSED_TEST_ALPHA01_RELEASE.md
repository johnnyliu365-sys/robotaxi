# 司機助手封閉測試版 1.0.1-alpha01

## Release Identity

- App name: `司機助手`
- Version name: `1.0.1-alpha01`
- Version code: `2`
- Installable candidate: `release_candidates/DriverAssistant-v1.0.1-alpha01-debug.apk`

## Deployment Order

1. On A machine, back up the current `robotaxi_monitor.db` and the running Python files.
2. Copy the updated `Reciever.py` and `telegram_onboarding_bot.py` to the A-machine running folder. Keep the A-machine `.env` files and database in place.
3. Restart `Reciever.py` once. Startup migration adds:
   - `client_tokens.automation_enabled`
   - `client_tokens.observe_only`
   - `client_devices.app_version`
   - `client_devices.app_version_code`
   - `client_devices.app_build_type`
4. Restart `telegram_onboarding_bot.py`.
5. Only after the A-machine update succeeds, install this APK on pilot phones.
6. Verify each Token appears in `client_devices` with version `1.0.1-alpha01` and code `2`.

If the APK is installed before the new A-machine backend is active, the app intentionally remains unable to auto-send because it cannot obtain a valid automation permission state.

## Owner Controls Through Telegram

These commands are accepted only from the configured owner Telegram ID:

```text
/observe TOKEN
/disable TOKEN
/enable TOKEN
/delete TOKEN
```

- `/observe TOKEN`: orders can still be collected, but automatic operation is held.
- `/disable TOKEN`: emergency automation stop; the app stops initiating automatic operations after its next control refresh.
- `/enable TOKEN`: restore automatic operation.
- `/delete TOKEN`: revoke the Token and its bound device access.

The notification listener refreshes control state every 30 seconds. When the control response becomes stale for more than 120 seconds, automatic sending is disabled locally until a valid response is received again.

## Safety Rules In This Build

- Parser risks `PICKUP_MISSING`, `PICKUP_LOW_CONFIDENCE`, `DROPOFF_LOW_CONFIDENCE`, `NOTIFICATION_TRUNCATED`, `INTEGRATED_SPLIT_RISK`, and `MANUAL_REVIEW_REQUIRED` cannot auto-send.
- `DROPOFF_UNGEOCODED` alone does not block an order, because an explicit administrative district or usable destination text can still be operationally meaningful.
- Mention failure remains a hold-for-manual-send condition.
- A revoked or remotely held Token cannot authorize automatic sending.

## Secret Handling

- The hard-coded debug API key formerly embedded in the Android build has been removed.
- The removed key must be revoked or regenerated in its provider console before distribution.
- Driver Google Maps keys should remain in backend environment configuration or be entered by the tester; they must not be placed in Android source code.

## Required Pilot Check

Before sharing this APK with another tester:

1. Install on the owner's phone.
2. Confirm the app shows `司機助手`.
3. Confirm version `1.0.1-alpha01` is recorded by A machine.
4. Test `/observe TEST999`: tapping an order must not auto-send.
5. Test `/enable TEST999`: a controlled known-safe order can use the normal flow.
6. Test one parser-risk order: it must be displayed for review rather than automatically sent.
