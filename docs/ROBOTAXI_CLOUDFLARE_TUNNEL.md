# Robotaxi Cloudflare Tunnel Setup

Last updated: 2026-06-08 Asia/Taipei

Purpose:

```text
Expose A-machine Reciever.py through a dedicated public HTTPS hostname for driver APKs.
Do not reuse the dispatch bot tunnel.
Do not expose B-machine pull channels to the APP.
```

## Target Architecture

```text
Driver APP
  -> https://robotaxi-api.<your-domain>
  -> Cloudflare Tunnel
  -> A-machine cloudflared
  -> http://127.0.0.1:5000
  -> Reciever.py

B-machine logic_engine.py
  -> Tailscale / internal one-way pull
  -> A-machine Reciever.py
```

Rules:

- Use a separate tunnel name, for example `robotaxi-api-a`.
- Use a separate public hostname, for example `robotaxi-api.<your-domain>`.
- Do not point Robotaxi APP traffic to the dispatch bot tunnel.
- Do not put B-machine Tailscale or pull-channel details into the APK.
- APP release builds must use HTTPS and must not contain `100.x.x.x` Tailscale URLs.

## A-Machine Prerequisites

Run these checks on A machine:

```cmd
cd /d C:\Users\asus\Desktop\robotaxi
python Reciever.py
```

In another terminal:

```powershell
Invoke-RestMethod http://127.0.0.1:5000/client_config -Headers @{
  "X-Auth-Code" = "TEST999"
  "X-Device-Uid" = "<TEST999_DEVICE_UID>"
}
```

Also verify:

```powershell
Invoke-RestMethod "http://127.0.0.1:5000/api/geocode?address=%E6%9D%BF%E6%A9%8B%E5%8D%80%E5%9B%9B%E5%B7%9D%E8%B7%AF%E4%B8%80%E6%AE%B533%E8%99%9F" -Headers @{
  "X-Auth-Code" = "TEST999"
  "X-Device-Uid" = "<TEST999_DEVICE_UID>"
}
```

Expected result: `status=success` and valid `lat/lng`.

## Recommended Cloudflare Setup

Use Cloudflare Dashboard if possible:

1. Cloudflare Zero Trust Dashboard.
2. Networks -> Tunnels.
3. Create tunnel.
4. Connector type: `cloudflared`.
5. Tunnel name: `robotaxi-api-a`.
6. Install/run the connector on A machine using the command Cloudflare shows.
7. Add Public Hostname:
   - Hostname: `robotaxi-api.<your-domain>`
   - Service type: `HTTP`
   - Service URL: `localhost:5000`
8. Save and confirm tunnel status is healthy.

This is preferred because Cloudflare manages the tunnel config and shows the exact Windows service command.

## CLI Alternative

Only use this if you want a locally managed tunnel on A machine.

```cmd
cloudflared tunnel login
cloudflared tunnel create robotaxi-api-a
cloudflared tunnel route dns robotaxi-api-a robotaxi-api.<your-domain>
```

Create a config file under the A-machine Cloudflare folder, usually:

```text
C:\Users\asus\.cloudflared\robotaxi-api-a.yml
```

Example:

```yaml
tunnel: <TUNNEL_UUID>
credentials-file: C:\Users\asus\.cloudflared\<TUNNEL_UUID>.json

ingress:
  - hostname: robotaxi-api.<your-domain>
    service: http://127.0.0.1:5000
    originRequest:
      connectTimeout: 10s
  - service: http_status:404
```

Validate:

```cmd
cloudflared tunnel ingress validate --config C:\Users\asus\.cloudflared\robotaxi-api-a.yml
```

Run:

```cmd
cloudflared tunnel --config C:\Users\asus\.cloudflared\robotaxi-api-a.yml run robotaxi-api-a
```

For always-on operation, install it as a Windows service using the command shown by Cloudflare or run `cloudflared` from Task Scheduler at login/startup.

## Public Endpoint Smoke Tests

After the tunnel is healthy, test from a network that is not Tailscale:

```powershell
$base = "https://robotaxi-api.<your-domain>"
$headers = @{
  "X-Auth-Code" = "TEST999"
  "X-Device-Uid" = "<TEST999_DEVICE_UID>"
}

Invoke-RestMethod "$base/client_config" -Headers $headers
Invoke-RestMethod "$base/api/geocode?address=%E6%9D%BF%E6%A9%8B%E5%8D%80%E5%9B%9B%E5%B7%9D%E8%B7%AF%E4%B8%80%E6%AE%B533%E8%99%9F" -Headers $headers
Invoke-RestMethod "$base/runtime/order_states?limit=10" -Headers $headers
```

Expected:

- `/client_config` returns `status=success`.
- `/api/geocode` returns valid coordinates.
- `/runtime/order_states` returns `status=success`; count may be zero.

Security smoke tests:

```powershell
Invoke-WebRequest "$base/get_logs?limit=1"
Invoke-WebRequest "$base/get_batch_data"
Invoke-WebRequest "$base/runtime/active_orders"
Invoke-WebRequest "$base/get_demand_data"
```

Expected:

- No unauthenticated order/log/batch data should be returned.
- Developer/B-machine endpoints should require developer headers or `X-B-Token`.

The same checks are available as a script:

```powershell
cd C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication
.\tools\test_robotaxi_gateway.ps1 `
  -BaseUrl "https://robotaxi-api.<your-domain>" `
  -AuthCode "TEST999" `
  -DeviceUid "<TEST999_DEVICE_UID>"
```

## APK Build With Gateway URL

The app reads backend URL from build-time config:

```text
ROBOTAXI_API_BASE_URL
```

Do not commit the hostname as a private secret. Build with an environment variable:

```powershell
cd C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication
$env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr"
$env:ANDROID_HOME = "C:\Users\GameBoy\AppData\Local\Android\Sdk"
$env:ANDROID_SDK_ROOT = $env:ANDROID_HOME
$env:PATH = "$env:JAVA_HOME\bin;$env:ANDROID_HOME\platform-tools;$env:PATH"
$env:ROBOTAXI_API_BASE_URL = "https://robotaxi-api.<your-domain>"
.\gradlew.bat assembleRelease
```

Debug build if needed:

```powershell
$env:ROBOTAXI_API_BASE_URL = "https://robotaxi-api.<your-domain>"
.\gradlew.bat assembleDebug
```

Release safety:

- Release build blocks private `://100.` backend URLs.
- If `ROBOTAXI_API_BASE_URL` is empty, APP will show backend URL missing / auth refresh failure.
- A new APK is required whenever this backend hostname changes.

## A-Machine Startup Checklist

Before giving the APK to drivers:

1. A machine is awake and lid-close behavior does not sleep the machine.
2. `keep_awake.ps1` is running if needed.
3. `Reciever.py` is running from `C:\Users\asus\Desktop\robotaxi`.
4. `MAPS_API_KEY` exists in the Reciever runtime environment.
5. `DRIVER_MAPS_API_KEY` exists if driver tokens use the shared fallback key.
6. `address_cache` has columns `source` and `type`.
7. Cloudflare Tunnel `robotaxi-api-a` is healthy.
8. Public smoke tests pass from a non-Tailscale network.
9. Onboarding bot `/enable`, `/disable`, `/revoke` behavior is verified.

## Boundaries

Do not change these while setting up the gateway:

- Do not move B-machine logic_engine pull traffic to the public hostname unless explicitly approved.
- Do not expose B-machine tokens or paths to the APP.
- Do not reuse the dispatch bot tunnel.
- Do not disable token/UID binding to make the tunnel work.
- Do not treat Cloudflare Tunnel as authentication. It is transport exposure; Reciever.py still owns authorization.
