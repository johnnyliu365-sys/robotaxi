# Watchdog Location Alert Policy

## Reason

GPS and gyroscope upload now represents active app use, not a permanent background heartbeat.

When the tester is at home or the app is not being used, no new location point is expected. In that state, the A-machine watchdog should still guard `Reciever.py` and network recovery, but it should not send a severe location delay alert.

## Modes

`watch_dog.py` reads:

```text
LOCATION_LATENCY_ALERT_MODE
```

Supported values:

```text
active  -> default. Alert only when the app-side TrackingService appears active.
always  -> old behavior. Alert whenever location_logs is stale.
off     -> never alert for stale location.
```

The default is:

```text
LOCATION_LATENCY_ALERT_MODE=active
```

## Active Probe Detection

`active` mode reads the latest `system_logs` row with:

```text
tag = TRACKING_LOG
```

If the latest message says the app task was removed, upload stopped, permission is missing, or the service was destroyed, stale location is treated as expected idle time.

Network recovery and Reciever process monitoring are not affected by this setting.
