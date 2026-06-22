# Closed Test Alpha02 Gateway Release

Date: 2026-06-08 Asia/Taipei

APK:

```text
release_candidates/DriverAssistant-v1.0.1-alpha02-r8-release-gateway.apk
```

Build:

```text
Build type: release
R8/minify: enabled
Version: 1.0.1-alpha02
Version code: 3
ROBOTAXI_API_BASE_URL: https://api.rtx-helper.uk
```

Gateway:

```text
Tunnel name: robotaxi-api-a
Tunnel id: c8d55f8f-00e9-4559-a00d-3c051d9f2a30
Public URL: https://api.rtx-helper.uk
Origin: http://127.0.0.1:5000 on A machine
```

Verified on A machine:

```text
/client_config with TEST999 headers: success
/api/geocode with TEST999 headers: success
/get_logs without headers: blocked with missing auth_code
```

Build verification:

```text
.\gradlew.bat testDebugUnitTest: passed
.\gradlew.bat assembleRelease: passed
BuildConfig.ROBOTAXI_API_BASE_URL = "https://api.rtx-helper.uk"
```

2026-06-08 runtime UI refresh:

```text
Backend runtime tests: passed
Reciever.py/backend runtime py_compile: passed
.\gradlew.bat testDebugUnitTest: passed
.\gradlew.bat assembleRelease: passed
APK updated in place: release_candidates/DriverAssistant-v1.0.1-alpha02-r8-release-gateway.apk
```

Included runtime fixes:

- `/runtime/order_states` now returns `app_order_id` / `app_order_ids` derived from `SHADOW_EVIDENCE`.
- APP indexes runtime state by both backend runtime `order_id` and visible APP grid `order.id`.
- Integrated-order runtime pools group by notification source identity, not per-order raw fragment text.
- Runtime order matching ignores leading one-letter route markers such as `M 羅東...` when comparing pickup/dropoff identity.
- Claim evidence recognizes short driver replies such as `@Angel江南10分` and `@小雯雯 財府15`.
- Dispatch evidence records whether the dispatcher mention targets the local user's configured group name.
- Local user click followed by dispatcher mention of that local user enters `IN_TRIP_CHECK`; another driver's successful claim remains `ASSIGNED_OR_UNAVAILABLE`.
- Runtime trip state is display-only in this release and does not remove or block grid orders.

Operational notes:

- Keep A-machine `Reciever.py` running.
- Keep `cloudflared` tunnel running, or install it as a service / startup task before handing APK to drivers.
- This APK no longer needs driver phones to use Tailscale for backend access.
- B-machine logic_engine.py remains one-way internal pull and is not exposed to the APP.
- If the public hostname changes, rebuild APK with a new `ROBOTAXI_API_BASE_URL`.
