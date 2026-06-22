# P0 Release Hardening

Date: 2026-06-08 Asia/Taipei

Scope:

```text
No APK changes.
No parser changes.
No automation flow changes.
Only public gateway defense, A-machine stability checks, token-control smoke test, and backup.
```

## 1. Cloudflare Path Block

Goal:

```text
Even if backend auth has a bug later, the public gateway should not expose internal read/admin endpoints.
```

Cloudflare UI path:

```text
rtx-helper.uk
-> Security
-> WAF
-> Custom rules
-> Create rule
```

Rule name:

```text
Block Robotaxi internal endpoints
```

Expression:

```text
(http.host eq "api.rtx-helper.uk" and http.request.uri.path in {"/get_logs" "/get_batch_data" "/get_demand_data" "/runtime/active_orders" "/get_landmarks" "/get_unresolved_geocodes" "/add_filter" "/add_tag" "/add_landmark" "/delete_landmark"})
```

Action:

```text
Block
```

Do not block these APP endpoints:

```text
/client_config
/register_device
/log
/submit_order
/submit_failed_order
/update_location
/api/geocode
/get_filters
/get_tags
/runtime/order_states
```

After saving the rule, verify:

```powershell
$base = "https://api.rtx-helper.uk"
Invoke-WebRequest "$base/get_logs?limit=1" -UseBasicParsing
```

Expected:

```text
Cloudflare block / 403, or backend 401.
It must not return log data.
```

Then verify APP endpoints still work:

```powershell
$headers = @{
  "X-Auth-Code" = "TEST999"
  "X-Device-Uid" = "9d5f467c17a2e498"
}

Invoke-RestMethod "$base/client_config" -Headers $headers
Invoke-RestMethod "$base/api/geocode?address=%E6%9D%BF%E6%A9%8B%E5%8D%80%E5%9B%9B%E5%B7%9D%E8%B7%AF%E4%B8%80%E6%AE%B533%E8%99%9F" -Headers $headers
Invoke-RestMethod "$base/runtime/order_states?limit=5" -Headers $headers
```

## 2. A-Machine Health Check

Copy this script to A machine if it is not already there:

```text
tools/a_machine_p0_health_check.ps1
```

Run on A machine:

```powershell
powershell -ExecutionPolicy Bypass -NoProfile -File C:\Users\asus\Desktop\robotaxi\a_machine_p0_health_check.ps1
```

Minimum passing checks:

```text
port 5000 listening
cloudflared running
keep_awake running
.env MAPS_API_KEY
local client_config OK
local geocode OK
local get_logs unauth blocked
public client_config OK
public geocode OK
public get_logs unauth blocked
```

## 3. Release Backup

Copy this script to A machine if it is not already there:

```text
tools/a_machine_release_backup.ps1
```

Run on A machine:

```powershell
powershell -ExecutionPolicy Bypass -NoProfile -File C:\Users\asus\Desktop\robotaxi\a_machine_release_backup.ps1
```

Output:

```text
C:\Users\asus\Desktop\robotaxi_backups\release_backup_YYYYMMDD_HHMMSS
C:\Users\asus\Desktop\robotaxi_backups\release_backup_YYYYMMDD_HHMMSS.zip
```

Warning:

```text
The backup contains secrets:
- .env
- bot tokens
- Cloudflare tunnel credentials
- robotaxi_monitor.db

Do not upload publicly.
```

## 4. Token Control Smoke Test

Before handing APK to drivers, verify that the owner can stop automation without rebuilding APK.

Through onboarding bot:

```text
/disable TEST001
/enable TEST001
```

If testing a disposable token:

```text
/revoke TEST00X
```

Expected:

```text
/disable disables automation only.
/enable restores automation.
/revoke disables token/device/upload.
```

Do not run revoke on a token that will be used immediately unless you intend to reissue it.

## 5. Current Release Candidate

APK:

```text
release_candidates/DriverAssistant-v1.0.1-alpha02-r8-release-gateway.apk
```

Backend URL:

```text
https://api.rtx-helper.uk
```

Do not rebuild unless:

```text
backend URL changes
wrong-send risk is fixed
APP unusable flow is fixed
```
