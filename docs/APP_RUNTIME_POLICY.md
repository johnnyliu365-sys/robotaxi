# APP Runtime Policy

## Sensor And GPS Upload Boundary

The Android app treats GPS and sensor upload as an active app-use probe.

Runtime rule:

```text
First setup -> enter token and save
Open app after setup -> start TrackingService
Minimize app -> keep foreground service alive
Swipe app away from recent tasks -> stop TrackingService
System kills service -> do not request sticky restart
```

This keeps the probe aligned with tester intent:

- GPS and gyroscope upload are active only when the tester has opened the app for work.
- A fresh install does not start upload until the tester saves the token/UID setup once.
- Server uploads are blocked until token/UID setup is saved, so a new tester phone cannot accidentally report as the default token.
- A minimized app can continue collecting data for the current driving session.
- Manually removing the app task is treated as an explicit stop signal.

## Implementation Notes

- `MainActivity` starts `TrackingService` when location permission is granted.
- `TrackingService` runs as a foreground service to reduce background kill risk.
- `TrackingService.onTaskRemoved()` stops location and sensor upload when the tester swipes the app away.
- `TrackingService.onStartCommand()` returns `START_NOT_STICKY`, so Android should not automatically revive it after it is stopped.

Notification listener and accessibility behavior are separate from this rule. This policy only controls GPS and sensor upload.

## Order Display And ETA Hold Boundary

Runtime rule:

```text
Pickup text parsed, coordinate unresolved -> show in grid
Click order -> normal LINE jump and mention flow
ETA target -> try Google ETA with pickup text
ETA failure / timeout -> use selected fallback button value
Send action -> hold, do not auto-send
Driver -> confirms and sends manually
```

This rule covers pickup evidence that is usable as text but not yet trusted as a local coordinate or navigation target.

Required behavior:

- Do not hide a usable pickup string just because local geocoding did not resolve it.
- Do not replace a usable pickup string with an unresolved placeholder unless pickup parsing itself failed.
- The UI must make the risk visible with the label `上車座標未解析・ETA需人工確認`.
- The automation may prepare the normal payload so the driver does not lose speed.
- The automation must not press send while this hold is active. Automatic car-card paste/send is excluded from every outbound path, including unheld paths; see [ETA single-send specification](../doc/specs/eta-single-send.md).
- If Google ETA succeeds, the prepared ETA value may be pasted.
- If Google ETA fails, the selected fallback button value may be pasted.

Safety intent:

- Missing coordinates should reduce automation authority, not remove order visibility.
- ETA uncertainty is handed to the driver for final confirmation.
- The APP must prefer a held prepared message over either hiding the order or sending an untrusted ETA automatically.

## Group Rule Profile And Mention Boundary

Rule Profile is a future structure for replacing scattered group-specific booleans with explicit group behavior.

Minimum profile concept:

```text
group_profile_id
line_group_name
group_match_mode
dispatcher_aliases
mention_rule: REQUIRED / FORBIDDEN / OPTIONAL
automation_mode: ENABLED / OBSERVE_ONLY / JUMP_ONLY / DISABLED
risk_policy
```

Admission boundary:

```text
Notification received
-> extract group/conversation evidence
-> match configured LINE group profile
-> only then run group parser and group automation policy
```

Required behavior:

- A notification must match a configured group profile before any group Rule Profile is applied.
- Private LINE messages must not be treated as group orders.
- Unknown conversation titles, sender-only titles, one-to-one chats, or collapsed notifications without reliable group evidence must not inherit group mention rules.
- Dispatcher name alone is not enough to classify a message as a monitored group order.
- If group evidence is missing or ambiguous, the decision must be `MANUAL_REVIEW`, `JUMP_ONLY`, or reject, depending on source quality and user action.

Mention decision after Rule Profile:

```text
profile.mention_rule == FORBIDDEN
    -> do not trigger @
    -> do not click mention candidates
    -> use no-mention flow only if other safety checks pass

profile.mention_rule == REQUIRED
    -> trigger @
    -> select dispatcher candidate from configured aliases
    -> verify a real mention was selected
    -> if mention is not verified, hold and do not send

profile.mention_rule == OPTIONAL
    -> use group policy and parser risk to decide whether mention is needed
    -> if attempted mention fails, hold unless the profile explicitly allows no-mention sending
```

Safety intent:

- MW-style no-mention groups become `FORBIDDEN` instead of a hard-coded name exception.
- Normal groups that require dispatcher tagging become `REQUIRED`.
- The Accessibility layer must not decide group rules by itself. It should only execute the decision produced from the matched profile and current order risk.
- No matched group profile means no automatic group action.
