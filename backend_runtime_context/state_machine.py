from __future__ import annotations

from .models import (
    AuditEntry,
    GridAction,
    GroupRuntimeContext,
    LineEventType,
    OrderLifecycleState,
    OrderState,
    ParsedLineEvent,
    StateTransitionResult,
)
from .normalization import make_order_fingerprint, make_order_id, normalize_order_match_text, normalize_text

DUPLICATE_WINDOW_MS = 60_000
IMMEDIATE_ORDER_ACTIVE_TTL_MS = 20 * 60_000
SAME_PICKUP_REPOST_LOOKBACK_MS = IMMEDIATE_ORDER_ACTIVE_TTL_MS
HIGH_CONFIDENCE_REMOVAL_THRESHOLD = 0.95
ACTIVE_POOL_STATES = {
    OrderLifecycleState.ACTIVE,
    OrderLifecycleState.CLAIM_ATTEMPTED,
}


class RuleEngine:
    def evaluate(self, ctx: GroupRuntimeContext, event: ParsedLineEvent) -> tuple[GridAction, ...]:
        if event.type is LineEventType.ORDER_CANDIDATE:
            return self._order_candidate_actions(ctx, event)
        if event.type is LineEventType.DISPATCH_NOTICE:
            return (
                GridAction(
                    action_type="NEEDS_REVIEW",
                    event_id=event.raw.event_id,
                    confidence=0.5,
                    reason="dispatch_notice_observed_without_rule_profile_removal",
                ),
            )
        return ()

    def _order_candidate_actions(
        self,
        ctx: GroupRuntimeContext,
        event: ParsedLineEvent,
    ) -> tuple[GridAction, ...]:
        fragment_action = stitch_cross_message_fragment(ctx, event)
        if fragment_action:
            return (fragment_action,)

        if not event.pickup_text or not event.order_fingerprint:
            return (
                GridAction(
                    action_type="NEEDS_REVIEW",
                    event_id=event.raw.event_id,
                    confidence=event.confidence,
                    reason="order_candidate_missing_pickup_or_fingerprint",
                ),
            )

        exact = next(
            (
                order
                for order in ctx.active_orders.values()
                if order.fingerprint == event.order_fingerprint
            ),
            None,
        )
        if exact:
            return (
                GridAction(
                    action_type="MERGE_DUPLICATE",
                    kept_order_id=exact.order_id,
                    merged_event_id=event.raw.event_id,
                    confidence=1.0,
                    reason="exact_fingerprint_match",
                ),
            )

        complete_match = find_complete_absorbs_pickup_only(ctx, event)
        if complete_match:
            upgraded = OrderState(
                **{
                    **complete_match.__dict__,
                    "fingerprint": event.order_fingerprint,
                    "dropoff_text": event.dropoff_text,
                    "remarks": event.raw.payload.get("remarks") or complete_match.remarks,
                    "last_updated_at_ms": event.raw.received_at_ms,
                    "source_event_ids": tuple(dict.fromkeys((*complete_match.source_event_ids, event.raw.event_id))),
                }
            )
            return (
                GridAction(
                    action_type="UPSERT_ORDER",
                    order=upgraded,
                    confidence=1.0,
                    reason="complete_order_absorbs_existing_pickup_only",
                ),
            )

        pickup_only_match = find_pickup_only_match(ctx, event)
        if pickup_only_match:
            return (
                GridAction(
                    action_type="MERGE_DUPLICATE",
                    kept_order_id=pickup_only_match.order_id,
                    merged_event_id=event.raw.event_id,
                    confidence=1.0,
                    reason="pickup_only_matches_complete_order",
                ),
            )

        same_pickup_repost = find_same_pickup_repost_update(ctx, event)
        if same_pickup_repost:
            merged_dropoff = choose_more_specific_text(same_pickup_repost.dropoff_text, event.dropoff_text)
            upgraded = OrderState(
                **{
                    **same_pickup_repost.__dict__,
                    "fingerprint": make_order_fingerprint(
                        event.raw.tenant_id,
                        same_pickup_repost.group_id,
                        same_pickup_repost.pickup_text,
                        merged_dropoff,
                    ),
                    "dropoff_text": merged_dropoff,
                    "remarks": event.raw.payload.get("remarks") or same_pickup_repost.remarks,
                    "last_updated_at_ms": event.raw.received_at_ms,
                    "source_event_ids": tuple(dict.fromkeys((*same_pickup_repost.source_event_ids, event.raw.event_id))),
                }
            )
            return (
                GridAction(
                    action_type="UPSERT_ORDER",
                    order=upgraded,
                    confidence=0.9,
                    reason="same_pickup_repost_order_update",
                ),
            )

        order = OrderState(
            order_id=make_order_id(
                event.raw.tenant_id,
                event.raw.group_id,
                event.order_fingerprint,
                event.raw.received_at_ms,
                event.raw.event_id,
            ),
            group_id=event.raw.group_id,
            group_name=event.raw.group_name,
            fingerprint=event.order_fingerprint,
            pickup_text=event.pickup_text,
            dropoff_text=event.dropoff_text or None,
            remarks=event.raw.payload.get("remarks") or None,
            state=OrderLifecycleState.ACTIVE,
            first_seen_at_ms=event.raw.received_at_ms,
            last_updated_at_ms=event.raw.received_at_ms,
            source_event_ids=(event.raw.event_id,),
        )
        return (
            GridAction(
                action_type="UPSERT_ORDER",
                order=order,
                confidence=event.confidence,
                reason="new_order_candidate",
            ),
        )


def find_pickup_only_match(ctx: GroupRuntimeContext, event: ParsedLineEvent) -> OrderState | None:
    if not event.pickup_text or event.dropoff_text:
        return None
    event_pickup = normalize_order_match_text(event.pickup_text)
    for order in ctx.active_orders.values():
        if order.group_id != event.raw.group_id:
            continue
        if normalize_order_match_text(order.pickup_text) != event_pickup:
            continue
        if not order.dropoff_text:
            continue
        if abs(order.first_seen_at_ms - event.raw.received_at_ms) > SAME_PICKUP_REPOST_LOOKBACK_MS:
            continue
        return order
    return None


def find_complete_absorbs_pickup_only(ctx: GroupRuntimeContext, event: ParsedLineEvent) -> OrderState | None:
    if not event.pickup_text or not event.dropoff_text:
        return None
    event_pickup = normalize_order_match_text(event.pickup_text)
    for order in ctx.active_orders.values():
        if order.group_id != event.raw.group_id:
            continue
        if normalize_order_match_text(order.pickup_text) != event_pickup:
            continue
        if order.dropoff_text:
            continue
        if abs(order.first_seen_at_ms - event.raw.received_at_ms) > SAME_PICKUP_REPOST_LOOKBACK_MS:
            continue
        return order
    return None


def find_same_pickup_repost_update(ctx: GroupRuntimeContext, event: ParsedLineEvent) -> OrderState | None:
    if not event.pickup_text or not event.dropoff_text:
        return None
    event_pickup = normalize_order_match_text(event.pickup_text)
    event_dropoff = normalize_order_match_text(event.dropoff_text)
    if not event_pickup or not event_dropoff:
        return None
    candidates = sorted(
        ctx.active_orders.values(),
        key=lambda item: item.last_updated_at_ms,
        reverse=True,
    )
    for order in candidates:
        if order.group_id != event.raw.group_id:
            continue
        if order.state not in ACTIVE_POOL_STATES:
            continue
        if normalize_order_match_text(order.pickup_text) != event_pickup:
            continue
        if not order.dropoff_text:
            continue
        if abs(order.first_seen_at_ms - event.raw.received_at_ms) > SAME_PICKUP_REPOST_LOOKBACK_MS:
            continue
        if not compatible_dropoff_text(order.dropoff_text, event_dropoff):
            continue
        return order
    return None


def compatible_dropoff_text(existing: str | None, incoming: str | None) -> bool:
    existing_key = normalize_order_match_text(existing or "")
    incoming_key = normalize_order_match_text(incoming or "")
    if not existing_key or not incoming_key:
        return False
    return existing_key == incoming_key or existing_key in incoming_key or incoming_key in existing_key


def choose_more_specific_text(existing: str | None, incoming: str | None) -> str | None:
    if not existing:
        return incoming
    if not incoming:
        return existing
    return incoming if len(normalize_order_match_text(incoming)) > len(normalize_order_match_text(existing)) else existing


def stitch_cross_message_fragment(ctx: GroupRuntimeContext, event: ParsedLineEvent) -> GridAction | None:
    if event.pickup_text or not event.dropoff_text:
        return None
    fragment_kind, fragment_text = classify_cross_message_fragment(event)
    if fragment_kind is None or not fragment_text:
        return None
    head = find_recent_pickup_only_head(ctx, event)
    if head is None:
        return GridAction(
            action_type="NEEDS_REVIEW",
            event_id=event.raw.event_id,
            confidence=0.5,
            reason="cross_message_fragment_without_unique_head",
        )

    if fragment_kind == "STOP":
        merged = OrderState(
            **{
                **head.__dict__,
                "remarks": append_remark(head.remarks, f"中途: {fragment_text}"),
                "last_updated_at_ms": event.raw.received_at_ms,
                "source_event_ids": tuple(dict.fromkeys((*head.source_event_ids, event.raw.event_id))),
            }
        )
        reason = "cross_message_fragment_appended_stop"
    else:
        merged = OrderState(
            **{
                **head.__dict__,
                "fingerprint": make_order_fingerprint(
                    event.raw.tenant_id,
                    head.group_id,
                    head.pickup_text,
                    fragment_text,
                ),
                "dropoff_text": fragment_text,
                "last_updated_at_ms": event.raw.received_at_ms,
                "source_event_ids": tuple(dict.fromkeys((*head.source_event_ids, event.raw.event_id))),
            }
        )
        reason = "cross_message_fragment_filled_dropoff"

    return GridAction(
        action_type="UPSERT_ORDER",
        order=merged,
        confidence=0.95,
        reason=reason,
    )


def classify_cross_message_fragment(event: ParsedLineEvent) -> tuple[str | None, str]:
    text = (event.raw.raw_text or event.dropoff_text or "").strip()
    target = (event.dropoff_text or text).strip()
    compact = normalize_text(text)
    if not compact:
        return None, ""
    if compact.startswith("先到") or "載第二位旅客" in compact or "載第二位" in compact:
        return "STOP", strip_fragment_prefix(target)
    if compact.startswith("中途"):
        return "STOP", strip_fragment_prefix(target)
    if compact.startswith("再到"):
        return "DROPOFF", strip_fragment_prefix(target)
    return None, ""


def strip_fragment_prefix(text: str) -> str:
    cleaned = text.strip()
    for prefix in ("先到", "再到", "中途：", "中途:", "中途"):
        if cleaned.startswith(prefix):
            return cleaned[len(prefix):].strip()
    return cleaned


def find_recent_pickup_only_head(ctx: GroupRuntimeContext, event: ParsedLineEvent) -> OrderState | None:
    candidates = [
        order
        for order in ctx.active_orders.values()
        if order.group_id == event.raw.group_id
        and not order.dropoff_text
        and abs(order.first_seen_at_ms - event.raw.received_at_ms) <= DUPLICATE_WINDOW_MS
    ]
    if len(candidates) != 1:
        return None
    return candidates[0]


def append_remark(existing: str | None, new_item: str) -> str:
    if not existing:
        return new_item
    if new_item in existing:
        return existing
    return f"{existing} / {new_item}"


class OrderStateMachine:
    def __init__(self, rule_engine: RuleEngine | None = None) -> None:
        self.rule_engine = rule_engine or RuleEngine()

    def transition(
        self,
        ctx: GroupRuntimeContext,
        event: ParsedLineEvent,
    ) -> StateTransitionResult:
        current = ctx
        audits: list[AuditEntry] = []
        updated: list[OrderState] = []
        current, expired_orders, expiry_audits = expire_stale_active_orders(current, event)
        updated.extend(expired_orders)
        audits.extend(expiry_audits)

        if event.type is LineEventType.REFRESH_ACTIVE_POOL:
            current = GroupRuntimeContext(
                tenant_id=current.tenant_id,
                board_id=current.board_id,
                group_id=current.group_id,
                group_role=current.group_role,
                rule_profile_id=current.rule_profile_id,
                active_orders=dict(current.active_orders),
                active_bids=current.active_bids,
                last_refresh_at_ms=event.raw.received_at_ms,
            )
            audits.append(
                AuditEntry(
                    source_event_id=event.raw.event_id,
                    order_id=None,
                    previous_state=None,
                    next_state=None,
                    reason=f"REFRESH_ACTIVE_POOL observed; preserved {len(current.active_orders)} active orders pending rule-profile rebuild",
                    confidence=1.0,
                    rule_profile_id=current.rule_profile_id,
                    timestamp_ms=event.raw.received_at_ms,
                )
            )

        actions = self.rule_engine.evaluate(current, event)
        for action in actions:
            current, action_updates, action_audits = apply_action(current, event, action)
            updated.extend(action_updates)
            audits.extend(action_audits)

        return StateTransitionResult(
            context=current,
            updated_orders=tuple(updated),
            audit_entries=tuple(audits),
            actions=actions,
        )


def expire_stale_active_orders(
    ctx: GroupRuntimeContext,
    event: ParsedLineEvent,
) -> tuple[GroupRuntimeContext, list[OrderState], list[AuditEntry]]:
    active = dict(ctx.active_orders)
    updated: list[OrderState] = []
    audits: list[AuditEntry] = []
    cutoff_ms = event.raw.received_at_ms - IMMEDIATE_ORDER_ACTIVE_TTL_MS
    for order in list(active.values()):
        if order.group_id != event.raw.group_id:
            continue
        if order.state not in ACTIVE_POOL_STATES:
            continue
        if order.first_seen_at_ms > cutoff_ms:
            continue
        active.pop(order.order_id, None)
        expired = OrderState(
            **{
                **order.__dict__,
                "state": OrderLifecycleState.EXPIRED,
                "last_updated_at_ms": event.raw.received_at_ms,
            }
        )
        updated.append(expired)
        audits.append(make_audit(
            event,
            order.order_id,
            order.state,
            OrderLifecycleState.EXPIRED,
            "immediate_order_active_ttl_expired",
            0.95,
            ctx.rule_profile_id,
        ))

    if not updated:
        return ctx, [], []

    return (
        GroupRuntimeContext(
            tenant_id=ctx.tenant_id,
            board_id=ctx.board_id,
            group_id=ctx.group_id,
            group_role=ctx.group_role,
            rule_profile_id=ctx.rule_profile_id,
            active_orders=active,
            active_bids=ctx.active_bids,
            last_refresh_at_ms=ctx.last_refresh_at_ms,
        ),
        updated,
        audits,
    )


def apply_action(
    ctx: GroupRuntimeContext,
    event: ParsedLineEvent,
    action: GridAction,
) -> tuple[GroupRuntimeContext, list[OrderState], list[AuditEntry]]:
    active = dict(ctx.active_orders)
    updated: list[OrderState] = []
    audits: list[AuditEntry] = []

    if action.action_type == "UPSERT_ORDER" and action.order:
        existing = active.get(action.order.order_id)
        active[action.order.order_id] = action.order
        updated.append(action.order)
        audits.append(make_audit(
            event,
            action.order.order_id,
            existing.state if existing else None,
            action.order.state,
            action.reason,
            action.confidence,
            ctx.rule_profile_id,
        ))
    elif action.action_type == "MERGE_DUPLICATE" and action.kept_order_id and action.merged_event_id:
        existing = active.get(action.kept_order_id)
        if existing:
            merged = OrderState(
                **{
                    **existing.__dict__,
                    "last_updated_at_ms": event.raw.received_at_ms,
                    "source_event_ids": tuple(dict.fromkeys((*existing.source_event_ids, action.merged_event_id))),
                }
            )
            active[merged.order_id] = merged
            updated.append(merged)
            audits.append(make_audit(event, merged.order_id, existing.state, merged.state, action.reason, action.confidence, ctx.rule_profile_id))
    elif action.action_type in ("MARK_DISPATCHED", "REMOVE_ORDER") and action.order_id:
        existing = active.get(action.order_id)
        if existing:
            if action.confidence < HIGH_CONFIDENCE_REMOVAL_THRESHOLD:
                reason = f"blocked_low_confidence_{action.action_type.lower()}:{action.reason}"
                audits.append(make_audit(event, action.order_id, existing.state, OrderLifecycleState.NEEDS_REVIEW, reason, action.confidence, ctx.rule_profile_id))
            else:
                active.pop(action.order_id, None)
                next_state = OrderLifecycleState.DISPATCHED if action.action_type == "MARK_DISPATCHED" else OrderLifecycleState.REMOVED
                changed = OrderState(**{**existing.__dict__, "state": next_state, "last_updated_at_ms": event.raw.received_at_ms})
                updated.append(changed)
                audits.append(make_audit(event, action.order_id, existing.state, next_state, action.reason, action.confidence, ctx.rule_profile_id))
    elif action.action_type == "NEEDS_REVIEW":
        audits.append(make_audit(event, action.order_id, None, OrderLifecycleState.NEEDS_REVIEW, action.reason, action.confidence, ctx.rule_profile_id))

    return (
        GroupRuntimeContext(
            tenant_id=ctx.tenant_id,
            board_id=ctx.board_id,
            group_id=ctx.group_id,
            group_role=ctx.group_role,
            rule_profile_id=ctx.rule_profile_id,
            active_orders=active,
            active_bids=ctx.active_bids,
            last_refresh_at_ms=ctx.last_refresh_at_ms,
        ),
        updated,
        audits,
    )


def make_audit(
    event: ParsedLineEvent,
    order_id: str | None,
    previous_state: OrderLifecycleState | None,
    next_state: OrderLifecycleState | None,
    reason: str,
    confidence: float,
    rule_profile_id: str,
) -> AuditEntry:
    return AuditEntry(
        source_event_id=event.raw.event_id,
        order_id=order_id,
        previous_state=previous_state,
        next_state=next_state,
        reason=reason,
        confidence=confidence,
        rule_profile_id=rule_profile_id,
        timestamp_ms=event.raw.received_at_ms,
    )
