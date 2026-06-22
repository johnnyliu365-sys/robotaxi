# Pilot Test Consent

## APP Flow

The Android app now shows a pilot test consent screen after token/API setup and before the group mapping screen.

Flow:

```text
Token / UID / Google API Key
-> Pilot Test Consent
-> Group Mapping
-> Dispatcher Lock
-> Monitoring Grid
```

The tester must check:

```text
我已閱讀並同意參與本次 Robotaxi 測試
```

before continuing.

## Consent Scope

The screen covers:

- closed pilot test purpose;
- LINE notification order capture;
- parser failure/report data;
- token and phone UID;
- GPS and gyroscope upload only while the app is used;
- minimized app can continue foreground upload;
- swiping the app away stops GPS/sensor upload;
- tester-provided Google Maps API Key for ETA;
- test data used for development, debugging, data cleaning, and dispatch-model validation.

## Local Storage

The app stores:

```text
pilot_consent_accepted
pilot_consent_accepted_at
```

in local shared preferences.

On acceptance, the app also sends a backend log:

```text
tag = PILOT_CONSENT
message = accepted_at=<time>; token=<token>; uid=<device_uid>
```

This is a lightweight audit trail for the closed pilot test. Formal legal wording should still be reviewed by a lawyer before wider distribution.
