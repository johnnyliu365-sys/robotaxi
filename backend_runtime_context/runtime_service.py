from __future__ import annotations

import re
import time

from .context_resolver import ContextResolver
from .event_parser import LineEventParser
from .event_store import SQLiteRuntimeRepository
from .message_parser import maybe_int, parse_key_value_message
from .models import GroupRuntimeContext, LineEventType, OrderLifecycleState, OrderState, RawLineEvent
from .normalization import make_event_id, normalize_order_match_text, normalize_text
from .state_machine import IMMEDIATE_ORDER_ACTIVE_TTL_MS, OrderStateMachine

POOL_RECONCILIATION_SETTLE_MS = 30_000
ROLLING_POOL_RECONCILIATION_WINDOW_MS = 20 * 60_000
CLAIM_ATTEMPT_MATCH_WINDOW_MS = 5_000
DISPATCH_MENTION_MATCH_WINDOW_MS = 300_000


class RuntimeContextService:
    def __init__(self, db_path: str) -> None:
        self.repository = SQLiteRuntimeRepository(db_path)
        self.parser = LineEventParser()
        self.state_machine = OrderStateMachine()
        self.resolver = ContextResolver(self.parser, self.state_machine)
        self._last_pool_reconciliation_ms = 0

    def ensure_schema(self) -> None:
        conn = self.repository.connect()
        try:
            conn.commit()
        finally:
            conn.close()

    def record_system_log(self, client: dict, tag: str, message: str) -> dict:
        tag = str(tag or "").upper()
        if tag not in {
            "SHADOW_EVIDENCE",
            "CONSOLIDATED_DUPLICATE",
            "DUPLICATE_CLASSIFICATION",
            "COMPETITION_AUDIT",
            "CLAIM_REPLY_EVIDENCE",
            "DISPATCH_MENTION_EVIDENCE",
            "FOREGROUND_MESSAGE_EVIDENCE",
            "ATTEMPT_RECORD",
            "NOTIF_DROPPED",
        }:
            return {"recorded": False, "reason": "tag_not_runtime_relevant"}

        payload = parse_key_value_message(message)
        event = raw_event_from_log(client, tag, message, payload)
        event = normalize_primary_order_event_from_raw_split(event)

        conn = self.repository.connect()
        event_type = LineEventType.UNKNOWN.value
        actions = ()
        audit_count = 0
        updated_order_count = 0
        claim_audit_count = 0
        claim_evidence_audit_count = 0
        dispatch_audit_count = 0
        pool_written = False
        pool_audit_count = 0
        expiry_audit_count = 0
        processing_error = None
        try:
            self.repository.append_event(conn, event)
            conn.commit()

            try:
                parsed = self.parser.parse(event)
                event_type = parsed.type.value
                claim_audits = self._record_claim_attempt_if_needed(conn, event, payload)
                claim_evidence_audits = self._record_claim_evidence_if_needed(conn, event)
                dispatch_audits = self._record_dispatch_if_needed(conn, event)
                active_orders = self.repository.load_active_orders(conn, event.tenant_id, event.group_id)
                ctx = GroupRuntimeContext(
                    tenant_id=event.tenant_id,
                    board_id=event.board_id,
                    group_id=event.group_id,
                    group_role="runtime",
                    rule_profile_id="default",
                    active_orders=active_orders,
                )
                result = self.state_machine.transition(ctx, parsed)
                actions = tuple(action.action_type for action in result.actions)
                updated_order_count = len(result.updated_orders)
                for order in result.updated_orders:
                    self.repository.save_order(conn, event.tenant_id, event.board_id, order)

                supplemental_audit_count = 0
                for supplemental_event in supplemental_order_events_from_raw(event, parsed.pickup_text, parsed.dropoff_text):
                    self.repository.append_event(conn, supplemental_event)
                    supplemental_parsed = self.parser.parse(supplemental_event)
                    active_orders = self.repository.load_active_orders(
                        conn,
                        supplemental_event.tenant_id,
                        supplemental_event.group_id,
                    )
                    supplemental_ctx = GroupRuntimeContext(
                        tenant_id=supplemental_event.tenant_id,
                        board_id=supplemental_event.board_id,
                        group_id=supplemental_event.group_id,
                        group_role="runtime",
                        rule_profile_id="default",
                        active_orders=active_orders,
                    )
                    supplemental_result = self.state_machine.transition(supplemental_ctx, supplemental_parsed)
                    updated_order_count += len(supplemental_result.updated_orders)
                    supplemental_audit_count += len(supplemental_result.audit_entries)
                    for order in supplemental_result.updated_orders:
                        self.repository.save_order(conn, supplemental_event.tenant_id, supplemental_event.board_id, order)
                    for audit in supplemental_result.audit_entries:
                        self.repository.record_audit(conn, audit)

                pool_order = order_for_pool(parsed.pickup_text, result.updated_orders)
                if parsed.type is LineEventType.ORDER_CANDIDATE and parsed.order_fingerprint and pool_order:
                    raw_block_hash = make_event_id("raw-block", event.raw_text)
                    pool_id = make_event_id(
                        "pool",
                        event.tenant_id,
                        event.board_id,
                        event.group_id,
                        event.sender_display_name,
                        event.notification_key or raw_block_hash,
                        event.received_at_ms,
                    )
                    self.repository.upsert_pool_item(
                        conn,
                        event,
                        pool_order,
                        pool_id,
                        raw_block_hash,
                        normalize_order_match_text(parsed.pickup_text),
                    )
                    pool_written = True

                pool_audits = self._finalize_due_pools(
                    conn,
                    now_ms=event.received_at_ms,
                    tenant_id=event.tenant_id,
                )
                expiry_audits = self.repository.expire_stale_active_orders(
                    conn,
                    now_ms=event.received_at_ms,
                    ttl_ms=IMMEDIATE_ORDER_ACTIVE_TTL_MS,
                    tenant_id=event.tenant_id,
                )
                for audit in result.audit_entries:
                    self.repository.record_audit(conn, audit)
                for audit in claim_audits:
                    self.repository.record_audit(conn, audit)
                for audit in claim_evidence_audits:
                    self.repository.record_audit(conn, audit)
                for audit in dispatch_audits:
                    self.repository.record_audit(conn, audit)
                for audit in pool_audits:
                    self.repository.record_audit(conn, audit)
                for audit in expiry_audits:
                    self.repository.record_audit(conn, audit)
                conn.commit()

                claim_audit_count = len(claim_audits)
                claim_evidence_audit_count = len(claim_evidence_audits)
                dispatch_audit_count = len(dispatch_audits)
                pool_audit_count = len(pool_audits)
                expiry_audit_count = len(expiry_audits)
                audit_count = (
                    len(result.audit_entries)
                    + supplemental_audit_count
                    + claim_audit_count
                    + claim_evidence_audit_count
                    + dispatch_audit_count
                    + pool_audit_count
                    + expiry_audit_count
                )
            except Exception as e:
                conn.rollback()
                processing_error = str(e)
        finally:
            conn.close()

        return {
            "recorded": True,
            "event_id": event.event_id,
            "event_type": event_type,
            "actions": list(actions),
            "audit_count": audit_count,
            "updated_order_count": updated_order_count,
            "claim_audit_count": claim_audit_count,
            "claim_evidence_audit_count": claim_evidence_audit_count,
            "dispatch_audit_count": dispatch_audit_count,
            "pool_written": pool_written,
            "pool_audit_count": pool_audit_count,
            "expiry_audit_count": expiry_audit_count,
            "processing_error": processing_error,
        }

    def finalize_stale_pools(self, now_ms: int | None = None) -> dict:
        conn = self.repository.connect()
        try:
            effective_now_ms = now_ms or int(time.time() * 1000)
            audits = self._finalize_due_pools(
                conn,
                now_ms=effective_now_ms,
                force=True,
            )
            expiry_audits = self.repository.expire_stale_active_orders(
                conn,
                now_ms=effective_now_ms,
                ttl_ms=IMMEDIATE_ORDER_ACTIVE_TTL_MS,
            )
            for audit in audits:
                self.repository.record_audit(conn, audit)
            for audit in expiry_audits:
                self.repository.record_audit(conn, audit)
            conn.commit()
            return {
                "finalized": True,
                "trigger": "time_sweep",
                "now_ms": effective_now_ms,
                "settle_ms": POOL_RECONCILIATION_SETTLE_MS,
                "refresh_window_ms": ROLLING_POOL_RECONCILIATION_WINDOW_MS,
                "audit_count": len(audits) + len(expiry_audits),
                "pool_audit_count": len(audits),
                "expiry_audit_count": len(expiry_audits),
            }
        finally:
            conn.close()

    def _finalize_due_pools(self, conn, now_ms: int, force: bool = False, tenant_id: str | None = None):
        if not force and now_ms < self._last_pool_reconciliation_ms + POOL_RECONCILIATION_SETTLE_MS:
            return []
        audits = self.repository.finalize_stale_pools(
            conn,
            now_ms=now_ms,
            settle_ms=POOL_RECONCILIATION_SETTLE_MS,
            refresh_window_ms=ROLLING_POOL_RECONCILIATION_WINDOW_MS,
            tenant_id=tenant_id,
        )
        self._last_pool_reconciliation_ms = now_ms
        return audits

    def _record_claim_attempt_if_needed(self, conn, event: RawLineEvent, payload: dict[str, str]):
        if (event.tag or "").upper() != "ATTEMPT_RECORD":
            return []
        if (payload.get("event") or "").strip() != "user_clicked":
            return []
        order_received_at_ms = maybe_int(payload.get("received_at_ms")) or maybe_int(payload.get("received_at"))
        clicked_at_ms = maybe_int(payload.get("user_clicked_at_ms")) or event.received_at_ms
        if not order_received_at_ms:
            return []
        return self.repository.mark_claim_attempted_from_attempt_record(
            conn,
            event,
            order_received_at_ms=order_received_at_ms,
            clicked_at_ms=clicked_at_ms,
            window_ms=CLAIM_ATTEMPT_MATCH_WINDOW_MS,
        )

    def _record_claim_evidence_if_needed(self, conn, event: RawLineEvent):
        tag = (event.tag or "").upper()
        classification = str((event.payload or {}).get("classification") or "").upper()
        if tag != "CLAIM_REPLY_EVIDENCE" and not (
            tag == "FOREGROUND_MESSAGE_EVIDENCE" and classification == "FOREGROUND_CLAIM_REPLY"
        ):
            return []
        return self.repository.record_claim_evidence_from_event(conn, event)

    def _record_dispatch_if_needed(self, conn, event: RawLineEvent):
        tag = (event.tag or "").upper()
        classification = str((event.payload or {}).get("classification") or "").upper()
        if tag != "DISPATCH_MENTION_EVIDENCE" and not (
            tag == "FOREGROUND_MESSAGE_EVIDENCE" and classification == "FOREGROUND_DISPATCH_MENTION"
        ):
            return []
        return self.repository.mark_dispatch_from_mention_evidence(
            conn,
            event,
            window_ms=DISPATCH_MENTION_MATCH_WINDOW_MS,
        )


def order_for_pool(pickup_text: str | None, updated_orders: tuple[OrderState, ...]) -> OrderState | None:
    pickup_key = normalize_order_match_text(pickup_text)
    if not pickup_key:
        return None
    for order in updated_orders:
        if order.state not in {OrderLifecycleState.ACTIVE, OrderLifecycleState.CLAIM_ATTEMPTED}:
            continue
        if normalize_order_match_text(order.pickup_text) == pickup_key:
            return order
    return None


def normalize_primary_order_event_from_raw_split(event: RawLineEvent) -> RawLineEvent:
    tag = (event.tag or "").upper()
    classification = str((event.payload or {}).get("classification") or "").upper()
    if tag not in {"SHADOW_EVIDENCE", "FOREGROUND_MESSAGE_EVIDENCE"}:
        return event
    if tag == "FOREGROUND_MESSAGE_EVIDENCE" and classification != "FOREGROUND_ORDER":
        return event

    raw = str((event.payload or {}).get("selected_raw") or event.raw_text or "")
    if len(extract_gd_inline_order_candidates(raw)) < 2:
        return event

    payload = dict(event.payload or {})
    pickup_original = str(payload.get("pickup") or "")
    dropoff_original = str(payload.get("dropoff") or "")
    pickup = clean_inline_order_text(pickup_original)
    dropoff = clean_inline_order_text(dropoff_original)
    pickup = re.sub(r"^[GD]\s*(?=[\u4e00-\u9fff])", "", pickup)
    dropoff = re.sub(r"^[GD]\s*(?=[\u4e00-\u9fff])", "", dropoff)
    if pickup == pickup_original and dropoff == dropoff_original:
        return event
    payload["pickup"] = pickup
    payload["dropoff"] = dropoff
    return RawLineEvent(
        event_id=event.event_id,
        tenant_id=event.tenant_id,
        board_id=event.board_id,
        group_id=event.group_id,
        group_name=event.group_name,
        sender_display_name=event.sender_display_name,
        sender_id=event.sender_id,
        raw_text=event.raw_text,
        notification_key=event.notification_key,
        line_message_id=event.line_message_id,
        ingest_sequence=event.ingest_sequence,
        received_at_ms=event.received_at_ms,
        source_quality=event.source_quality,
        tag=event.tag,
        payload=payload,
    )


def supplemental_order_events_from_raw(
    event: RawLineEvent,
    primary_pickup: str | None,
    primary_dropoff: str | None,
) -> list[RawLineEvent]:
    tag = (event.tag or "").upper()
    classification = str((event.payload or {}).get("classification") or "").upper()
    if tag not in {"SHADOW_EVIDENCE", "FOREGROUND_MESSAGE_EVIDENCE"}:
        return []
    if tag == "FOREGROUND_MESSAGE_EVIDENCE" and classification != "FOREGROUND_ORDER":
        return []

    raw = str((event.payload or {}).get("selected_raw") or event.raw_text or "")
    candidates = extract_gd_inline_order_candidates(raw)
    if len(candidates) < 2:
        return []

    primary_key = (
        normalize_order_match_text(primary_pickup),
        normalize_order_match_text(primary_dropoff),
    )
    result: list[RawLineEvent] = []
    for index, (pickup, dropoff) in enumerate(candidates):
        key = (
            normalize_order_match_text(pickup),
            normalize_order_match_text(dropoff),
        )
        if key == primary_key:
            continue
        payload = dict(event.payload or {})
        payload.update(
            {
                "pickup": pickup,
                "dropoff": dropoff,
                "source_quality": "SOURCE_RAW_SPLIT",
                "raw_split_parent_event_id": event.event_id,
                "raw_split_index": str(index),
            }
        )
        result.append(
            RawLineEvent(
                event_id=make_event_id(event.event_id, "raw_split", index, pickup, dropoff),
                tenant_id=event.tenant_id,
                board_id=event.board_id,
                group_id=event.group_id,
                group_name=event.group_name,
                sender_display_name=event.sender_display_name,
                sender_id=event.sender_id,
                raw_text=raw,
                notification_key=event.notification_key,
                line_message_id=event.line_message_id,
                ingest_sequence=event.ingest_sequence,
                received_at_ms=event.received_at_ms,
                source_quality="SOURCE_RAW_SPLIT",
                tag=event.tag,
                payload=payload,
            )
        )
    return result


def extract_gd_inline_order_candidates(raw: str) -> list[tuple[str, str]]:
    text = normalize_inline_order_raw(raw)
    if not text:
        return []
    markers = list(re.finditer(r"(?<![A-Za-z0-9])([GD])\s*(?:(?:\d{1,2}[:：]\d{2}|\d{3,4})\s*)?(?=[\u4e00-\u9fff])", text))
    if len(markers) < 2:
        return []

    candidates: list[tuple[str, str]] = []
    for index, marker in enumerate(markers):
        start = marker.end()
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        segment = clean_inline_order_segment(text[start:end])
        if not segment:
            continue
        pickup, dropoff = split_inline_pickup_dropoff(segment)
        pickup = clean_inline_order_text(pickup)
        dropoff = clean_inline_order_text(dropoff)
        pickup_key = normalize_order_match_text(pickup)
        if len(pickup_key) < 3:
            continue
        if is_inline_noise_order_text(pickup):
            continue
        candidates.append((pickup, dropoff))
    return unique_inline_candidates(candidates)


def normalize_inline_order_raw(raw: str) -> str:
    text = str(raw or "")
    text = text.replace("\r", " ").replace("\n", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def clean_inline_order_segment(segment: str) -> str:
    text = str(segment or "").strip(" ：:;；,，。|")
    text = re.split(r"(?:[-—_]{4,}|MG\s*&\s*MD|無條|徵司機|未指定)", text, maxsplit=1, flags=re.IGNORECASE)[0]
    return text.strip(" ：:;；,，。|")


def split_inline_pickup_dropoff(segment: str) -> tuple[str, str]:
    parts = re.split(r"(?:⬇️|⬇|↓|下車[:：]?)", segment, maxsplit=1)
    if len(parts) == 2:
        return parts[0], parts[1]
    return segment, ""


def clean_inline_order_text(text: str) -> str:
    value = str(text or "").strip(" ：:;；,，。|")
    value = re.sub(r"^(?:上車|上|地址|地點)[:：]?", "", value).strip()
    value = re.sub(r"^(?:下車|下|目的地|目地)[:：]?", "", value).strip()
    value = re.sub(r"\s+", " ", value)
    return value


def is_inline_noise_order_text(text: str) -> bool:
    key = normalize_text(text)
    noise = (
        "mgmd",
        "徵司機",
        "未指定",
        "無條",
        "代號",
    )
    return any(item in key for item in noise)


def unique_inline_candidates(candidates: list[tuple[str, str]]) -> list[tuple[str, str]]:
    seen: set[tuple[str, str]] = set()
    result: list[tuple[str, str]] = []
    for pickup, dropoff in candidates:
        key = (normalize_order_match_text(pickup), normalize_order_match_text(dropoff))
        if key in seen:
            continue
        seen.add(key)
        result.append((pickup, dropoff))
    return result


def raw_event_from_log(client: dict, tag: str, message: str, payload: dict[str, str]) -> RawLineEvent:
    auth_code = str(client.get("auth_code") or "unknown")
    device_uid = str(client.get("device_uid") or "unknown")
    group_name = payload.get("group") or payload.get("來源") or "unknown"
    sender = payload.get("dispatcher") or payload.get("發送訂單對象") or ""
    ingest_sequence = maybe_int(payload.get("ingest_sequence"))
    received_at_ms = (
        maybe_int(payload.get("received_at"))
        or maybe_int(payload.get("received_at_ms"))
        or maybe_int(payload.get("reply_received_at_ms"))
        or maybe_int(payload.get("notice_received_at_ms"))
        or int(time.time() * 1000)
    )
    notification_key = payload.get("notification_key") or None
    order_id = payload.get("order_id") or ""
    group_id = normalize_text(group_name) or "unknown"
    event_id = make_event_id(auth_code, device_uid, tag, order_id, notification_key, ingest_sequence, received_at_ms, message[:120])

    return RawLineEvent(
        event_id=event_id,
        tenant_id=auth_code,
        board_id=auth_code,
        group_id=group_id,
        group_name=group_name,
        sender_display_name=sender,
        sender_id=None,
        raw_text=payload.get("selected_raw") or payload.get("excerpt") or message,
        notification_key=notification_key,
        line_message_id=None,
        ingest_sequence=ingest_sequence,
        received_at_ms=received_at_ms,
        source_quality=payload.get("source_quality") or "SOURCE_UNKNOWN",
        tag=tag,
        payload=payload,
    )
