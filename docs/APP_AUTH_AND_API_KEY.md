# APP Auth And API Key

## 2026-05-09 Test Build

The Android app no longer embeds the Google Maps API key for ETA.
For the current pilot build, non-`TEST999` tokens may receive a backend-provided shared ETA key from `Reciever.py`.

On the first screen, the tester enters:

```text
測試 Token
Google Maps API Key
```

The app shows the phone `UID`, copied from Android `Settings.Secure.ANDROID_ID`.

The identity setup screen is shown only before a valid token/UID identity has been saved. After that, the app skips this screen on later launches.

Input limits:

```text
Token: A-Z and 0-9 only, 4-32 chars
Phone UID: A-Z, a-z and 0-9 only, 4-128 chars
Google Maps API Key: A-Z, a-z, 0-9, underscore and hyphen only, max 128 chars
```

The backend repeats the token/UID format checks. The app UI is not treated as a security boundary.

## Runtime Behavior

- `TEST999` uses the saved local `Google Maps API Key`.
- Non-`TEST999` pilot tokens first use the backend-provided shared ETA key from `/client_config`.
- If no backend key is available, ETA falls back to the saved local key.
- If no usable key exists, ETA falls back to the manual options and does not call Google.
- All A-machine uploads include:

```json
{
  "auth_code": "<tester token>",
  "device_uid": "<phone UID>"
}
```

The same identity is also sent as request headers:

```text
X-Auth-Code
X-Device-Uid
```

## A-Machine Binding

`Reciever.py` creates `client_devices`:

```text
auth_code -> device_uid
```

The first phone to use a token binds that token. Later requests using the same token from a different UID are rejected.

Relevant endpoint:

```text
POST /register_device
```

The response also includes pilot client config:

```json
{
  "maps_api_key": "<backend shared ETA key or empty>",
  "maps_api_key_source": "driver_shared"
}
```

The same config can be refreshed from:

```text
GET /client_config
```

## Token Registry

`Reciever.py` creates the `client_tokens` table.

This is the backend permission table. The app only sends the token; the A-machine decides whether that token is valid.

Production default:

```text
ROBOTAXI_ENABLE_DEFAULT_CLIENT_TOKENS=0
```

With the production default, no developer or driver token is auto-created on a fresh DB. Tokens must be created through the onboarding/admin flow or an explicit maintenance script.

Development-only seed tokens:

| Token | Role | Purpose |
|---|---|---|
| `TEST999` | `developer` | Owner/developer test phone |
| `TEST001` | `driver` | Pilot driver 001 |
| `TEST002` | `driver` | Pilot driver 002 |
| `TEST003` | `driver` | Pilot driver 003 |

Only enable those seeds in a local throwaway DB:

```text
ROBOTAXI_ENABLE_DEFAULT_CLIENT_TOKENS=1
```

Important rule:

```text
client_tokens controls whether a token may be used.
client_devices controls which phone UID the token is bound to.
```

`TEST999` is for development and debug identification. It should not be used as an admin credential inside the APK.

Model-first debug resolving is not controlled by the APK-reported build type alone. The backend also requires a token with `can_debug=1`, an admin/developer role, and membership in:

```text
ROBOTAXI_MODEL_FIRST_AUTH_CODES=TEST999
```

Suggested fields:

```text
auth_code
role
display_name
is_active
can_upload
can_debug
expires_at
note
```

To disable a tester, set `is_active = 0` in `client_tokens`.

To unbind a phone and allow a token to bind again, remove or update the matching row in `client_devices`.

## Deployment Note

Install the new APK before enabling the new `Reciever.py` in strict mode. The default is strict:

```text
ENFORCE_CLIENT_UID_BINDING=1
```

For a temporary compatibility window with older APKs:

```text
ENFORCE_CLIENT_UID_BINDING=0
```
