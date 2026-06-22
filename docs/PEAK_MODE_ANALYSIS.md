# Peak Precision Mode Analysis

Generated: 2026-05-17

## Data Source

- Source file: `docs/demand_data_latest_raw.json`
- Source file timestamp: 2026-05-13 09:26:10 local file time
- Total records in source: 10,616
- Calibration window: 16:30-20:30

This source contains orders already persisted into backend demand data. It is useful for calibrating volume thresholds, but it is not the final commercial denominator. A future `ORDER_CANDIDATE` metric should be added for exact notification-level load analysis.

## 16:30-20:30 Summary

- Window total: 2,189 records
- Active days in sample: 10
- Average per day in window: 218.9
- Average per minute across all days: 0.912
- Average per 10 seconds across all days: 0.152

Mature high-volume days:

| Date | Count | Per Minute |
|---|---:|---:|
| 2026-05-08 | 416 | 1.733 |
| 2026-05-09 | 459 | 1.913 |
| 2026-05-10 | 472 | 1.967 |
| 2026-05-11 | 356 | 1.483 |
| 2026-05-12 | 209 | 0.871 |

Top burst minutes:

| Minute | Count |
|---|---:|
| 2026-05-10 19:14 | 16 |
| 2026-05-08 17:34 | 11 |
| 2026-05-11 18:05 | 11 |
| 2026-05-12 17:35 | 11 |
| 2026-05-10 17:51 | 10 |

Top 10-second bursts:

| Bucket | Count |
|---|---:|
| 2026-05-08 17:34:30 | 9 |
| 2026-05-10 19:14:20 | 9 |
| 2026-05-11 18:05:00 | 8 |
| 2026-05-08 18:22:10 | 6 |
| 2026-05-10 18:24:30 | 6 |

## Implemented Standard

Peak precision mode is enabled when any condition is true:

- The monitored notification stream reaches 20 or more notifications in 10 seconds.
- The monitored notification stream reaches 60 or more notifications in 60 seconds.
- The monitored notification stream reaches 100 or more notifications in 5 minutes. This enters sustained peak precision mode for 60 seconds and is refreshed while traffic remains high.
- The notification already looks incomplete, such as containing `...` or having pickup cue without destination cue.

There is intentionally no fixed time-window trigger. If 16:30-20:30 traffic is low, the app stays in normal fast mode.

When enabled, the notification service uses a 280ms coalescing window per LINE notification key:

- It snapshots notification fields immediately.
- It keeps the most complete snapshot seen within the window.
- It parses after the short delay.

This trades a small amount of speed for better raw-text completeness during high-volume periods.

## Notification Callback Rule

`onNotificationPosted` is kept intentionally thin:

- Check package name is LINE.
- Copy notification text fields into an in-memory snapshot.
- Record lightweight traffic counters.
- Post the snapshot to the background worker.

The callback does not:

- run parser,
- calculate ETA,
- call geocode/API,
- write files,
- format debug reports,
- perform group/dispatcher filtering.

Those steps run on the worker thread after the raw notification fields have already been captured.

## Safety Rule

Auto-reply still requires:

- successful parser result,
- non-empty destination,
- not likely truncated.

Pickup-only or suspiciously truncated notifications can enter the grid, but do not auto-reply.
