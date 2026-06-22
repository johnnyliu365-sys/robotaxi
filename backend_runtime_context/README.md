# Backend Runtime Context

Python backend implementation of the Robotaxi dynamic order flow context.

Boundary:

- APP captures notification evidence and local attempt timing.
- Backend stores events, maintains active order context, merges safe duplicates, and writes audit records.
- Dispatch / refresh removal is not trusted until a group rule profile explicitly supports it.

Current v1 behavior:

- `SHADOW_EVIDENCE` with pickup becomes `ORDER_CANDIDATE`.
- Exact duplicate fingerprints merge.
- A pickup-only event can merge into a complete order only within 60 seconds and same group/pickup.
- A later complete order can also absorb an earlier pickup-only row within 60 seconds and same group/pickup.
- Dropoff-only fragments that start with `先到`, `再到`, or `中途` can stitch into one recent pickup-only order in the same group.
  - `先到` / `中途` becomes a stop remark.
  - `再到` becomes the final dropoff.
  - If there is no unique pickup-only head in the 60-second window, the fragment goes to review instead of creating a new grid order.
- `REFRESH_ACTIVE_POOL` records `last_refresh_at_ms` but does not clear active orders.
- `DISPATCH_NOTICE` becomes `NEEDS_REVIEW`; it does not remove active orders.
- Runtime order pools are grouped by same group, dispatcher, notification source, and timestamp. Raw fragments are retained as evidence but must not split one notification pool into separate pools.
- Runtime pool reconciliation is throttled to at most once every 30 seconds during ingestion. It compares only pools that have settled for at least 30 seconds, then looks back up to 20 minutes for comparable same-group/same-dispatcher complete pools.
- When the same dispatcher repeatedly posts the same complete pool and a later complete source is a proper subset, disappeared pool items are marked `DISAPPEARED`.
- If a disappeared item was already marked `CLAIM_ATTEMPTED`, it still remains `DISAPPEARED`; disappearance is not enough evidence that the user was assigned.
- `IN_TRIP_CHECK` is reserved for the future in-trip mode and may only be entered after explicit evidence that the user was tagged/assigned in the group.
- Immediate active orders stay in the runtime pool for 20 minutes, then leave `/runtime/active_orders` as `EXPIRED`.
- Same-pickup reposts inside the 60-second window update the existing order when dropoff evidence is compatible, instead of creating duplicate grid rows.
- `ATTEMPT_RECORD event=user_clicked` marks the uniquely matched active order as `CLAIM_ATTEMPTED` using same group and received timestamp.
- If the later pool has only one item, removal requires enough history: an earlier pool with the same previous item set must exist inside the refresh window.
- Runtime tables are separate from existing `captured_orders` so the current APP flow is not blocked by this module.
- `/runtime/order_states` should expose APP order ids derived from source `SHADOW_EVIDENCE` events, because backend runtime `order_id` is not the same identifier as the visible APP grid card id.

Deployment sanity check:

Before copying this folder to the A-machine backend, verify the source folder is internally consistent:

```powershell
Set-Location "C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication"

python -c "from backend_runtime_context.normalization import normalize_order_match_text; from backend_runtime_context.models import OrderLifecycleState; from backend_runtime_context import RuntimeContextService; print(normalize_order_match_text('M 林森北路')); print(OrderLifecycleState.CLAIM_ATTEMPTED); print(RuntimeContextService)"
```

Expected output must include:

```text
林森北路
OrderLifecycleState.CLAIM_ATTEMPTED
<class 'backend_runtime_context.runtime_service.RuntimeContextService'>
```

If this fails, do not deploy the folder. A partial folder version can disable the runtime pipeline while `/log` still writes to `system_logs`.
