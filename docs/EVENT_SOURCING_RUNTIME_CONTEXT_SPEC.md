# Event Sourcing Runtime Context Spec

Status: draft for outsourcing
Owner: Robotaxi
Date: 2026-06-04

## Purpose

Build a backend-side library for dynamic order flow:

- Merge duplicate order notifications.
- Keep active order pool by group.
- Remove or mark dispatched orders.
- Preserve every LINE message as an immutable event.
- Provide state transitions that can be audited and replayed.

This library is not an Android parser replacement. It must not change current APP automation behavior directly.

## Core Boundary

APP responsibility:

- Capture notification evidence.
- Parse single-message order candidates.
- Emit events to backend.
- Maintain only short-lived local attempt timing.

Backend library responsibility:

- Store events.
- Resolve group runtime context.
- Update order state machine.
- Evaluate group rule profile.
- Return shadow judge results and dynamic grid actions.

Forbidden in APP:

- Long-lived `GroupRuntimeContext`.
- Group-level `active_orders`.
- Cross-message bid judgement.
- Rule-profile authority.
- Dispatch/removal decisions based on other drivers' messages.

## Concepts

```text
Raw LINE notification
-> Event Parser
-> Event Store
-> Context Resolver
-> Order State Machine
-> Rule Engine
-> Shadow Judge Result / Grid Action
```

Each LINE message is an event. The group runtime context is derived from replaying events, not from ad hoc current text.

## Minimum Data Models

```kotlin
enum class LineEventType {
    ORDER_CANDIDATE,
    ORDER_UPDATE,
    BID,
    DISPATCH_NOTICE,
    REFRESH_ACTIVE_POOL,
    DRIVER_REPORT,
    NOISE,
    UNKNOWN
}

data class RawLineEvent(
    val eventId: String,
    val tenantId: String,
    val boardId: String,
    val groupId: String,
    val groupName: String,
    val senderDisplayName: String,
    val senderId: String?,
    val rawText: String,
    val notificationKey: String?,
    val lineMessageId: String?,
    val ingestSequence: Long?,
    val receivedAtMs: Long,
    val sourceQuality: String
)

data class ParsedLineEvent(
    val raw: RawLineEvent,
    val type: LineEventType,
    val orderFingerprint: String?,
    val pickupText: String?,
    val dropoffText: String?,
    val etaText: String?,
    val bidKeyword: String?,
    val confidence: Double,
    val riskFlags: List<String>
)

enum class OrderLifecycleState {
    ACTIVE,
    UPDATED,
    DUPLICATE_MERGED,
    DISPATCHED,
    EXPIRED,
    REMOVED,
    NEEDS_REVIEW
}

data class OrderState(
    val orderId: String,
    val groupId: String,
    val fingerprint: String,
    val pickupText: String,
    val dropoffText: String?,
    val remarks: String?,
    val state: OrderLifecycleState,
    val firstSeenAtMs: Long,
    val lastUpdatedAtMs: Long,
    val sourceEventIds: List<String>
)

data class BidEvent(
    val eventId: String,
    val orderId: String?,
    val driverId: String?,
    val driverDisplayName: String,
    val keyword: String?,
    val etaMinutes: Int?,
    val receivedAtMs: Long
)

data class GroupRuntimeContext(
    val tenantId: String,
    val boardId: String,
    val groupId: String,
    val groupRole: String,
    val ruleProfileId: String,
    val activeOrders: Map<String, OrderState>,
    val activeBids: List<BidEvent>,
    val lastRefreshAtMs: Long?
)
```

## Required Library API

```kotlin
interface EventStore {
    fun append(event: RawLineEvent): String
    fun loadGroupEvents(groupId: String, sinceMs: Long? = null): List<RawLineEvent>
}

interface LineEventParser {
    fun parse(raw: RawLineEvent): ParsedLineEvent
}

interface ContextResolver {
    fun apply(ctx: GroupRuntimeContext, event: ParsedLineEvent): GroupRuntimeContext
}

interface OrderStateMachine {
    fun transition(ctx: GroupRuntimeContext, event: ParsedLineEvent): StateTransitionResult
}

interface RuleEngine {
    fun evaluate(ctx: GroupRuntimeContext, event: ParsedLineEvent): List<GridAction>
}

data class StateTransitionResult(
    val context: GroupRuntimeContext,
    val updatedOrders: List<OrderState>,
    val auditReason: String
)

sealed class GridAction {
    data class UpsertOrder(val order: OrderState) : GridAction()
    data class MergeDuplicate(val keptOrderId: String, val mergedEventId: String, val reason: String) : GridAction()
    data class MarkDispatched(val orderId: String, val confidence: Double, val reason: String) : GridAction()
    data class RemoveOrder(val orderId: String, val confidence: Double, val reason: String) : GridAction()
    data class NeedsReview(val eventId: String, val reason: String) : GridAction()
}
```

## Core Logic

### 1. Order Fingerprint

Create a stable fingerprint from normalized group + pickup + dropoff:

```text
group_id + normalized_pickup + normalized_dropoff
```

Pickup-only events may match a complete order only when:

- same group;
- same normalized pickup;
- event timestamp within 60 seconds;
- complete order has dropoff;
- pickup-only event has no contradictory dropoff.

Then emit:

```text
MergeDuplicate(keptOrderId, mergedEventId, reason="pickup_only_matches_complete_order")
```

### 2. Two-Address Plain Order

The backend should preserve the APP parser decision:

```text
line1 address
line2 address
optional remark
```

as one order only when the event has no paragraph break, no time line, no explicit multi-order cues, and exactly two address lines.

This rule must not override integrated-order split results.

### 2.1 Cross-message Fragments

Some real orders arrive as separate LINE notifications:

```text
17:30
[P_TAG]：南京東路三段303巷8-1號

先到重慶昌吉街口載第二位旅客

再到桃園市中壢區仁美里榮民南路466-1號
```

Backend behavior:

- The first pickup-only event becomes the head order.
- A same-group fragment inside 60 seconds starting with `先到` or `中途` is appended as stop remark.
- A same-group fragment inside 60 seconds starting with `再到` fills the final dropoff.
- The fragment must match exactly one pickup-only head. If there is no head or multiple possible heads, output review and do not create an independent grid order.

This is runtime context stitching, not single-message parser inference.

### 3. Dispatch / Removal

High-confidence removal examples:

- dispatcher message explicitly says selected driver / 派出 / 得標 with recognizable order reference;
- a dispatcher message that only mentions `@driver` may count as dispatch only when it follows a same-group driver bid/claim in the active competition window and the bid can be uniquely correlated to one active order;
- group refresh command clearly rebuilds active pool;
- specific rule profile declares "以上派出 以下重整" as `REFRESH_ACTIVE_POOL`.

Low-confidence cases must not remove:

- unrelated chat;
- copied old order with `@dispatcher`;
- driver arrival report;
- incomplete message without order reference.
- `@driver` messages without a recent matching bid/order context.
- `@driver` messages that contain cancellation, time-change, itinerary-change, or reminder wording.

Boundary:

```text
@driver is a DRIVER_MENTION_NOTICE by default.
It becomes DISPATCH_NOTICE only after context correlation:
same group + dispatcher-owned message + recent matching bid + unique active order.
Cancellation/change/reminder wording overrides dispatch and must not remove the order.
```

Low-confidence output:

```text
NeedsReview(reason="possible_dispatch_notice_low_confidence")
```

### 4. Refresh

Do not treat refresh text as a normal order.

Example:

```text
以上派出 以下重整
```

becomes:

```text
REFRESH_ACTIVE_POOL
```

Then the context resolver rebuilds active orders according to the group rule profile.

### 5. Audit

Every state change must include:

- source event id;
- previous state;
- next state;
- reason;
- confidence;
- rule profile id;
- timestamp.

No silent deletion is allowed.

## Tests Required From Contractor

1. Duplicate merge:

```text
Order A: 板橋文化路63號 -> 台北
Order B within 60s: 板橋文化路63號
```

Expected:

```text
one active order, B merged into A
```

2. Plain two-address order:

```text
新莊區民安路272號
林口區四維路176號
走壽山路
```

Expected:

```text
pickup=新莊區民安路272號
dropoff=林口區四維路176號
remarks=走壽山路
```

3. Integrated-order protection:

```text
1840 忠孝東路六段225巷四弄
八德長興二路16號
⬇️中壢
```

Expected:

```text
do not merge first line with 中壢
preserve split behavior
```

4. Driver report noise:

```text
MW市區單 ... 上車 ... 目地 ... @dispatcher
```

Expected:

```text
DRIVER_REPORT or NOISE
no grid insert
no dispatcher whitelist report
```

5. Refresh:

```text
以上派出 以下重整
```

Expected:

```text
REFRESH_ACTIVE_POOL
active order pool updated by rule profile
```

## Acceptance Criteria

- Library must be deterministic and replayable.
- Same event stream must always produce same final `GroupRuntimeContext`.
- No state mutation outside `ContextResolver` / `OrderStateMachine`.
- Parser must output events/evidence, not final business conclusions.
- All delete/remove actions require confidence and audit reason.
- Unit tests must cover duplicate, refresh, driver report, two-address plain order, and integrated-order protection.
