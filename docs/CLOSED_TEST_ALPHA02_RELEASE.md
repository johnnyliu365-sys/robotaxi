# Closed Test v1.0.1-alpha02

## Hotfix Scope

- Notifications are ignored until device validation, pilot consent, at least one LINE group, and at least one dispatcher are configured.
- Group filtering is applied again after peak-mode snapshot consolidation, so high notification traffic cannot bypass configured groups.
- Collapsed LINE notifications prefer `subText` as the group identity fallback instead of displaying the dispatcher name as the group.
- Notifications shaped as `time + explicit pickup place` with no actual dropoff are retained in the grid as manual-review risk orders unless they exactly match a unique prior complete order in the same group within 120 seconds.
- Pickup-only entries with a unique complete match are consolidated for reporting and recorded as `CONSOLIDATED_DUPLICATE`; they do not inflate `AUTO_REPORT` counts.
- Consolidation compares the parsed pickup text directly, so background coordinate enrichment does not create an extra grid item for the same pickup.
- Unmatched, ambiguous, or truncated pickup-only risk orders remain marked `DROPOFF_MISSING` and cannot auto reply.
- ETA replies retain the 5-minute ceiling rule; the selected `10/15/20` value is used only after the ETA request explicitly fails or reaches the decision timeout.
- ETA diagnostic geocoding no longer blocks the Distance Matrix result used for the outgoing reply.
- Late ETA responses from an older clicked order cannot overwrite the active order's reply value.
- Once an ETA decision is committed to API or fallback, a late completion cannot overwrite the value being sent.
- `ETA_REPLY_PREPARED`, `ETA_REPLY_SENT`, and `ETA_REPLY_HELD` logs identify the actual outgoing value and decision source.
- Accepted grid orders now prefetch a trusted local pickup coordinate in the background. If A-machine returns a local hit before the driver clicks, Google ETA receives coordinates instead of an ambiguous landmark string.
- Local pickup prefetch never blocks the click/ETA path and never invokes an external provider on a local-only miss.
- If pickup text is parsed but local pickup coordinates are still unresolved, the order remains visible in the grid.
- Parsed-pickup / unresolved-coordinate orders show `上車座標未解析・ETA需人工確認`, run the normal LINE jump and mention preparation path, attempt Google ETA with the pickup text, use the selected fallback value on ETA failure or timeout, and hold without pressing send or sending the car card.

## Deployment

- Deploy the updated `Reciever.py` to the A-machine and restart it first. It adds `local_only=1` geocode handling plus `system_logs` query indexes.
- Then install `release_candidates/DriverAssistant-v1.0.1-alpha02-debug.apk`.
- The APP only accepts local-prefetch coordinates when the A-machine explicitly returns `mode=local_only`; an old receiver cannot silently change ETA targeting.

## Verification

- For a pickup already present in `landmarks_index` or `address_cache`, an accepted grid order should emit `LOCAL_PICKUP_RESOLVED` before it is clicked. ETA remains a Google traffic-aware decision.
- Before configuring group and dispatcher, no LINE orders should enter the grid.
- With one configured group and dispatcher, only matching notifications should enter the grid.
- For collapsed notifications with dispatcher in the title and group in `subText`, the grid must show the group name rather than the dispatcher name.
- `1545 / 三芝馬偕護專舊棟` should appear as a review-only order with no automatic send action.
- For a short trip such as `北新路69巷40號`, an API result of about 3 minutes must send `5`, not the selected fallback `15`.
- `大直美麗華 -> 沙崙路333號` must retain `大直美麗華` as the pickup rather than falling back to the dropoff address.
