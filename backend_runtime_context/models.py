from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class LineEventType(str, Enum):
    ORDER_CANDIDATE = "ORDER_CANDIDATE"
    ORDER_UPDATE = "ORDER_UPDATE"
    BID = "BID"
    DISPATCH_NOTICE = "DISPATCH_NOTICE"
    REFRESH_ACTIVE_POOL = "REFRESH_ACTIVE_POOL"
    DRIVER_REPORT = "DRIVER_REPORT"
    NOISE = "NOISE"
    UNKNOWN = "UNKNOWN"


class OrderLifecycleState(str, Enum):
    ACTIVE = "ACTIVE"
    UPDATED = "UPDATED"
    CLAIM_ATTEMPTED = "CLAIM_ATTEMPTED"
    IN_TRIP_CHECK = "IN_TRIP_CHECK"
    DUPLICATE_MERGED = "DUPLICATE_MERGED"
    ASSIGNED_OR_UNAVAILABLE = "ASSIGNED_OR_UNAVAILABLE"
    DISAPPEARED = "DISAPPEARED"
    DISPATCHED = "DISPATCHED"
    EXPIRED = "EXPIRED"
    REMOVED = "REMOVED"
    NEEDS_REVIEW = "NEEDS_REVIEW"
    RISK_REVIEW = "RISK_REVIEW"


@dataclass(frozen=True)
class RawLineEvent:
    event_id: str
    tenant_id: str
    board_id: str
    group_id: str
    group_name: str
    sender_display_name: str
    raw_text: str
    received_at_ms: int
    source_quality: str = "SOURCE_UNKNOWN"
    sender_id: str | None = None
    notification_key: str | None = None
    line_message_id: str | None = None
    ingest_sequence: int | None = None
    tag: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ParsedLineEvent:
    raw: RawLineEvent
    type: LineEventType
    order_fingerprint: str | None = None
    pickup_text: str | None = None
    dropoff_text: str | None = None
    eta_text: str | None = None
    bid_keyword: str | None = None
    confidence: float = 0.0
    risk_flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class OrderState:
    order_id: str
    group_id: str
    group_name: str
    fingerprint: str
    pickup_text: str
    dropoff_text: str | None
    remarks: str | None
    state: OrderLifecycleState
    first_seen_at_ms: int
    last_updated_at_ms: int
    source_event_ids: tuple[str, ...]


@dataclass(frozen=True)
class BidEvent:
    event_id: str
    order_id: str | None
    driver_id: str | None
    driver_display_name: str
    keyword: str | None
    eta_minutes: int | None
    received_at_ms: int


@dataclass(frozen=True)
class GroupRuntimeContext:
    tenant_id: str
    board_id: str
    group_id: str
    group_role: str
    rule_profile_id: str
    active_orders: dict[str, OrderState] = field(default_factory=dict)
    active_bids: tuple[BidEvent, ...] = ()
    last_refresh_at_ms: int | None = None


@dataclass(frozen=True)
class AuditEntry:
    source_event_id: str
    order_id: str | None
    previous_state: OrderLifecycleState | None
    next_state: OrderLifecycleState | None
    reason: str
    confidence: float
    rule_profile_id: str
    timestamp_ms: int


@dataclass(frozen=True)
class GridAction:
    action_type: str
    order: OrderState | None = None
    order_id: str | None = None
    kept_order_id: str | None = None
    merged_event_id: str | None = None
    event_id: str | None = None
    confidence: float = 0.0
    reason: str = ""


@dataclass(frozen=True)
class StateTransitionResult:
    context: GroupRuntimeContext
    updated_orders: tuple[OrderState, ...]
    audit_entries: tuple[AuditEntry, ...]
    actions: tuple[GridAction, ...]
