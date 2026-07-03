# APK Red Team Hardening - 2026-06-30

## Output

- APK: `release_candidates/Release(R8)/DriverAssistant-v1.0.1-alpha03-vc4-release-r8-redteam-hardened-20260630.apk`
- Package: `com.rtxhelper.robotaxi.test`
- Release cert SHA-256: `aaf7099b9d47d1d5d70ef5810f4b0a3a9a89af1699bebd102fb20e21276acf4a`

## Changes

- Release app grid no longer displays runtime state badges or `Runtime:` debug text.
- Release R8 strips local `android.util.Log` calls to reduce diagnostic string residue.
- Harden script strips APK build/version metadata entries before zipalign/signing.
- Backend audit packet keys were intentionally preserved because runtime parsing depends on them.

## Verification

- `assembleRelease`: passed
- `apksigner verify --print-certs`: passed
- `aapt2 dump packagename`: `com.rtxhelper.robotaxi.test`
- `aapt2 dump permissions`: expected driver permissions only
- Red-team blocker string scan: `BLOCKER_HITS: 0`

## Remaining Expected Static Signals

These cannot be removed without breaking compatibility or changing the installed app identity:

- Package name contains `robotaxi`.
- Signing certificate DN contains `Robotaxi`.
- Some generic strings such as `Token` come from user-facing UI or bundled libraries.
- Backend audit protocol field names remain visible where the app must submit evidence to the server.
