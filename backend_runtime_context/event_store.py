from __future__ import annotations

import json
import re
import sqlite3

from .models import AuditEntry, OrderLifecycleState, OrderState, RawLineEvent
from .normalization import normalize_order_match_text, normalize_text

DISPATCH_ORDER_TYPE_FALLBACK_WINDOW_MS = 20 * 60_000
DISPATCH_GENERIC_ASSIGNMENT_FALLBACK_WINDOW_MS = 5 * 60_000
DISPATCH_CLAIM_SEQUENCE_SCORE_THRESHOLD = 0.70
CLAIM_BACKEND_MATCH_WINDOW_MS = 5 * 60_000
CLAIM_BACKEND_UNIQUE_RECENT_WINDOW_MS = 90_000
LOOSE_CLAIM_ORDER_MATCH_WINDOW_MS = 20 * 60_000
DISPATCH_CLOSABLE_ORDER_STATES = {
    OrderLifecycleState.ACTIVE,
    OrderLifecycleState.CLAIM_ATTEMPTED,
    OrderLifecycleState.EXPIRED,
    OrderLifecycleState.DISAPPEARED,
    OrderLifecycleState.REMOVED,
}


def init_runtime_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS runtime_events (
            event_id TEXT PRIMARY KEY,
            tenant_id TEXT,
            board_id TEXT,
            group_id TEXT,
            group_name TEXT,
            sender_display_name TEXT,
            sender_id TEXT,
            raw_text TEXT,
            notification_key TEXT,
            line_message_id TEXT,
            ingest_sequence INTEGER,
            received_at_ms INTEGER,
            source_quality TEXT,
            tag TEXT,
            payload_json TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS runtime_order_states (
            order_id TEXT PRIMARY KEY,
            tenant_id TEXT,
            board_id TEXT,
            group_id TEXT,
            group_name TEXT,
            fingerprint TEXT,
            pickup_text TEXT,
            dropoff_text TEXT,
            remarks TEXT,
            state TEXT,
            first_seen_at_ms INTEGER,
            last_updated_at_ms INTEGER,
            source_event_ids_json TEXT,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS runtime_audit_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_event_id TEXT,
            order_id TEXT,
            previous_state TEXT,
            next_state TEXT,
            reason TEXT,
            confidence REAL,
            rule_profile_id TEXT,
            timestamp_ms INTEGER,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS runtime_order_pools (
            pool_id TEXT PRIMARY KEY,
            tenant_id TEXT,
            board_id TEXT,
            group_id TEXT,
            group_name TEXT,
            dispatcher TEXT,
            notification_key TEXT,
            raw_block_hash TEXT,
            received_at_ms INTEGER,
            source_quality TEXT,
            status TEXT DEFAULT 'OPEN',
            first_event_id TEXT,
            last_event_id TEXT,
            finalized_at_ms INTEGER,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS runtime_order_pool_items (
            pool_id TEXT,
            order_id TEXT,
            fingerprint TEXT,
            pickup_text TEXT,
            dropoff_text TEXT,
            event_id TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (pool_id, fingerprint)
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS runtime_claim_evidence (
            source_event_id TEXT PRIMARY KEY,
            tenant_id TEXT,
            board_id TEXT,
            group_id TEXT,
            group_name TEXT,
            driver_display_name TEXT,
            reply_text TEXT,
            app_order_id TEXT,
            runtime_order_id TEXT,
            pickup_text TEXT,
            dropoff_text TEXT,
            match_status TEXT,
            status TEXT DEFAULT 'PENDING',
            claim_received_at_ms INTEGER,
            consumed_by_event_id TEXT,
            consumed_at_ms INTEGER,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS runtime_trip_sessions (
            trip_id TEXT PRIMARY KEY,
            tenant_id TEXT,
            board_id TEXT,
            order_id TEXT,
            group_id TEXT,
            group_name TEXT,
            pickup_text TEXT,
            dropoff_text TEXT,
            state TEXT DEFAULT 'IN_TRIP_CHECK',
            started_at_ms INTEGER,
            cleared_at_ms INTEGER,
            clear_reason TEXT,
            source_event_id TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_events_group_ts ON runtime_events(group_id, received_at_ms)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_orders_group_state ON runtime_order_states(group_id, state)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_events_tenant_group_ts ON runtime_events(tenant_id, group_id, received_at_ms)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_orders_tenant_group_state ON runtime_order_states(tenant_id, group_id, state)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_audit_event ON runtime_audit_entries(source_event_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_pools_group_dispatcher_ts ON runtime_order_pools(group_id, dispatcher, received_at_ms)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_pools_tenant_group_dispatcher_ts ON runtime_order_pools(tenant_id, group_id, dispatcher, received_at_ms)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_pools_status_ts ON runtime_order_pools(status, received_at_ms, pool_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_pool_items_pool ON runtime_order_pool_items(pool_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_claims_group_driver_ts ON runtime_claim_evidence(group_id, driver_display_name, claim_received_at_ms)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_claims_status ON runtime_claim_evidence(status, group_id, claim_received_at_ms)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_claims_tenant_group_driver_ts ON runtime_claim_evidence(tenant_id, group_id, driver_display_name, claim_received_at_ms)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_claims_tenant_status ON runtime_claim_evidence(tenant_id, status, group_id, claim_received_at_ms)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_trips_state ON runtime_trip_sessions(state, tenant_id, started_at_ms)")


class SQLiteRuntimeRepository:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        init_runtime_tables(conn)
        return conn

    def append_event(self, conn: sqlite3.Connection, event: RawLineEvent) -> None:
        conn.execute(
            """
            INSERT OR IGNORE INTO runtime_events (
                event_id, tenant_id, board_id, group_id, group_name,
                sender_display_name, sender_id, raw_text, notification_key,
                line_message_id, ingest_sequence, received_at_ms,
                source_quality, tag, payload_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event.event_id,
                event.tenant_id,
                event.board_id,
                event.group_id,
                event.group_name,
                event.sender_display_name,
                event.sender_id,
                event.raw_text,
                event.notification_key,
                event.line_message_id,
                event.ingest_sequence,
                event.received_at_ms,
                event.source_quality,
                event.tag,
                json.dumps(event.payload, ensure_ascii=False),
            ),
        )

    def load_active_orders(self, conn: sqlite3.Connection, tenant_id: str, group_id: str) -> dict[str, OrderState]:
        rows = conn.execute(
            """
            SELECT * FROM runtime_order_states
            WHERE tenant_id = ?
              AND group_id = ?
              AND state IN (?, ?)
            """,
            (
                tenant_id,
                group_id,
                OrderLifecycleState.ACTIVE.value,
                OrderLifecycleState.CLAIM_ATTEMPTED.value,
            ),
        ).fetchall()
        return {row["order_id"]: row_to_order(row) for row in rows}

    def save_order(self, conn: sqlite3.Connection, tenant_id: str, board_id: str, order: OrderState) -> None:
        conn.execute(
            """
            INSERT INTO runtime_order_states (
                order_id, tenant_id, board_id, group_id, group_name, fingerprint,
                pickup_text, dropoff_text, remarks, state, first_seen_at_ms,
                last_updated_at_ms, source_event_ids_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(order_id) DO UPDATE SET
                group_name = excluded.group_name,
                fingerprint = excluded.fingerprint,
                pickup_text = excluded.pickup_text,
                dropoff_text = excluded.dropoff_text,
                remarks = excluded.remarks,
                state = excluded.state,
                last_updated_at_ms = excluded.last_updated_at_ms,
                source_event_ids_json = excluded.source_event_ids_json,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                order.order_id,
                tenant_id,
                board_id,
                order.group_id,
                order.group_name,
                order.fingerprint,
                order.pickup_text,
                order.dropoff_text,
                order.remarks,
                order.state.value,
                order.first_seen_at_ms,
                order.last_updated_at_ms,
                json.dumps(list(order.source_event_ids), ensure_ascii=False),
            ),
        )

    def record_audit(self, conn: sqlite3.Connection, entry: AuditEntry) -> None:
        conn.execute(
            """
            INSERT INTO runtime_audit_entries (
                source_event_id, order_id, previous_state, next_state,
                reason, confidence, rule_profile_id, timestamp_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry.source_event_id,
                entry.order_id,
                entry.previous_state.value if entry.previous_state else None,
                entry.next_state.value if entry.next_state else None,
                entry.reason,
                entry.confidence,
                entry.rule_profile_id,
                entry.timestamp_ms,
            ),
        )

    def mark_claim_attempted_from_attempt_record(
        self,
        conn: sqlite3.Connection,
        event: RawLineEvent,
        order_received_at_ms: int,
        clicked_at_ms: int,
        window_ms: int,
    ) -> list[AuditEntry]:
        rows = conn.execute(
            """
            SELECT *
            FROM runtime_order_states
            WHERE tenant_id = ?
              AND group_id = ?
              AND state = ?
              AND ABS(first_seen_at_ms - ?) <= ?
            ORDER BY ABS(first_seen_at_ms - ?) ASC, first_seen_at_ms DESC
            LIMIT 3
            """,
            (
                event.tenant_id,
                event.group_id,
                OrderLifecycleState.ACTIVE.value,
                order_received_at_ms,
                window_ms,
                order_received_at_ms,
            ),
        ).fetchall()
        if len(rows) != 1:
            reason = (
                "claim_attempted_no_matching_active_order"
                if len(rows) == 0
                else "claim_attempted_ambiguous_active_order"
            )
            return [
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=None,
                    previous_state=None,
                    next_state=None,
                    reason=reason,
                    confidence=0.0,
                    rule_profile_id="default",
                    timestamp_ms=clicked_at_ms,
                )
            ]

        row = rows[0]
        source_event_ids = json.loads(row["source_event_ids_json"] or "[]")
        if event.event_id not in source_event_ids:
            source_event_ids.append(event.event_id)
        conn.execute(
            """
            UPDATE runtime_order_states
            SET state = ?, last_updated_at_ms = ?, source_event_ids_json = ?, updated_at = CURRENT_TIMESTAMP
            WHERE tenant_id = ? AND order_id = ?
            """,
            (
                OrderLifecycleState.CLAIM_ATTEMPTED.value,
                clicked_at_ms,
                json.dumps(source_event_ids, ensure_ascii=False),
                event.tenant_id,
                row["order_id"],
            ),
        )
        return [
            AuditEntry(
                source_event_id=event.event_id,
                order_id=row["order_id"],
                previous_state=OrderLifecycleState.ACTIVE,
                next_state=OrderLifecycleState.CLAIM_ATTEMPTED,
                reason="claim_attempted_from_attempt_record",
                confidence=0.95,
                rule_profile_id="default",
                timestamp_ms=clicked_at_ms,
            )
        ]

    def record_claim_evidence_from_event(
        self,
        conn: sqlite3.Connection,
        event: RawLineEvent,
    ) -> list[AuditEntry]:
        payload = event.payload or {}
        match_status = str(payload.get("match_status") or "")
        app_order_id = str(payload.get("matched_order_id") or "").strip()
        driver = str(payload.get("reply_sender") or "").strip()
        if not driver:
            return []

        claim_received_at_ms = parse_int(payload.get("reply_received_at_ms")) or event.received_at_ms
        reply_text = str(payload.get("reply_text") or event.raw_text or "")
        if is_invalid_runtime_actor_name(driver, event.group_name):
            return [
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=None,
                    previous_state=None,
                    next_state=None,
                    reason="runtime_claim_evidence_ignored_invalid_sender",
                    confidence=0.8,
                    rule_profile_id="default",
                    timestamp_ms=claim_received_at_ms,
                )
            ]
        if is_non_claim_reply_text(reply_text):
            return [
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=None,
                    previous_state=None,
                    next_state=None,
                    reason="runtime_claim_evidence_ignored_non_claim_reply",
                    confidence=0.8,
                    rule_profile_id="default",
                    timestamp_ms=claim_received_at_ms,
                )
            ]
        runtime_order = (
            self.resolve_runtime_order_by_app_order_id(conn, event.tenant_id, event.group_id, app_order_id)
            if app_order_id
            else None
        )
        backend_match_reason = ""
        if runtime_order is None:
            runtime_order, backend_match_reason = self.resolve_runtime_order_for_claim(
                conn,
                event,
                payload,
                claim_received_at_ms,
            )
            if runtime_order is not None and not app_order_id:
                app_order_ids = self.extract_app_order_ids(
                    conn,
                    json.loads(runtime_order["source_event_ids_json"] or "[]"),
                )
                app_order_id = app_order_ids[0] if app_order_ids else str(runtime_order["order_id"])

        if runtime_order is None:
            loose_app_order_id = app_order_id or f"LOOSE:{event.event_id}"
            duplicate_claim = self.find_duplicate_claim_evidence(
                conn,
                event.tenant_id,
                event.group_id,
                driver,
                loose_app_order_id,
                reply_text,
                claim_received_at_ms,
                window_ms=1_000,
            )
            if duplicate_claim is not None:
                return [
                    AuditEntry(
                        source_event_id=event.event_id,
                        order_id=duplicate_claim["runtime_order_id"],
                        previous_state=None,
                        next_state=None,
                        reason="runtime_claim_evidence_duplicate_suppressed",
                        confidence=0.8,
                        rule_profile_id="default",
                        timestamp_ms=claim_received_at_ms,
                    )
                ]
            self.insert_claim_evidence(
                conn,
                event=event,
                driver=driver,
                reply_text=reply_text,
                app_order_id=loose_app_order_id,
                runtime_order_id=None,
                pickup_text=str(payload.get("matched_pickup") or ""),
                dropoff_text=str(payload.get("matched_dropoff") or ""),
                match_status=match_status,
                claim_received_at_ms=claim_received_at_ms,
            )
            return [
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=None,
                    previous_state=None,
                    next_state=None,
                    reason=f"runtime_claim_evidence_unresolved:{match_status or 'missing_match_status'}",
                    confidence=0.1,
                    rule_profile_id="default",
                    timestamp_ms=claim_received_at_ms,
                )
            ]

        runtime_order_id = runtime_order["order_id"] if runtime_order is not None else None
        if not app_order_id:
            app_order_ids = self.extract_app_order_ids(
                conn,
                json.loads(runtime_order["source_event_ids_json"] or "[]"),
            )
            app_order_id = app_order_ids[0] if app_order_ids else str(runtime_order["order_id"])
        claim_pickup_text = str(payload.get("matched_pickup") or runtime_order["pickup_text"] or "")
        claim_dropoff_text = str(payload.get("matched_dropoff") or runtime_order["dropoff_text"] or "")
        duplicate_claim = self.find_duplicate_claim_evidence(
            conn,
            event.tenant_id,
            event.group_id,
            driver,
            app_order_id,
            reply_text,
            claim_received_at_ms,
            window_ms=1_000,
        )
        if duplicate_claim is not None:
            if runtime_order_id and not duplicate_claim["runtime_order_id"]:
                conn.execute(
                    """
                    UPDATE runtime_claim_evidence
                    SET runtime_order_id = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE tenant_id = ? AND source_event_id = ?
                    """,
                    (runtime_order_id, event.tenant_id, duplicate_claim["source_event_id"]),
                )
            return [
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=runtime_order_id or duplicate_claim["runtime_order_id"],
                    previous_state=None,
                    next_state=None,
                    reason="runtime_claim_evidence_duplicate_suppressed",
                    confidence=0.8,
                    rule_profile_id="default",
                    timestamp_ms=claim_received_at_ms,
                )
            ]
        self.insert_claim_evidence(
            conn,
            event=event,
            driver=driver,
            reply_text=reply_text,
            app_order_id=app_order_id,
            runtime_order_id=runtime_order_id,
            pickup_text=claim_pickup_text,
            dropoff_text=claim_dropoff_text,
            match_status=match_status,
            claim_received_at_ms=claim_received_at_ms,
        )
        return [
            AuditEntry(
                source_event_id=event.event_id,
                order_id=runtime_order_id,
                previous_state=None,
                next_state=None,
                reason=(
                    "runtime_claim_evidence_recorded"
                    if not backend_match_reason
                    else f"runtime_claim_evidence_backend_matched:{backend_match_reason}"
                ),
                confidence=0.8 if not backend_match_reason else 0.65,
                rule_profile_id="default",
                timestamp_ms=claim_received_at_ms,
            )
        ]

    def insert_claim_evidence(
        self,
        conn: sqlite3.Connection,
        event: RawLineEvent,
        driver: str,
        reply_text: str,
        app_order_id: str,
        runtime_order_id: str | None,
        pickup_text: str,
        dropoff_text: str,
        match_status: str,
        claim_received_at_ms: int,
    ) -> None:
        conn.execute(
            """
            INSERT INTO runtime_claim_evidence (
                source_event_id, tenant_id, board_id, group_id, group_name,
                driver_display_name, reply_text, app_order_id, runtime_order_id,
                pickup_text, dropoff_text, match_status, status,
                claim_received_at_ms, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, CURRENT_TIMESTAMP)
            ON CONFLICT(source_event_id) DO UPDATE SET
                runtime_order_id = COALESCE(excluded.runtime_order_id, runtime_claim_evidence.runtime_order_id),
                pickup_text = COALESCE(NULLIF(excluded.pickup_text, ''), runtime_claim_evidence.pickup_text),
                dropoff_text = COALESCE(NULLIF(excluded.dropoff_text, ''), runtime_claim_evidence.dropoff_text),
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                event.event_id,
                event.tenant_id,
                event.board_id,
                event.group_id,
                event.group_name,
                driver,
                reply_text,
                app_order_id,
                runtime_order_id,
                pickup_text,
                dropoff_text,
                match_status,
                claim_received_at_ms,
            ),
        )

    def resolve_runtime_order_for_claim(
        self,
        conn: sqlite3.Connection,
        event: RawLineEvent,
        payload: dict,
        claim_received_at_ms: int,
    ) -> tuple[sqlite3.Row | None, str]:
        rows = conn.execute(
            """
            SELECT *
            FROM runtime_order_states
            WHERE tenant_id = ?
              AND group_id = ?
              AND state IN (?, ?, ?, ?, ?)
              AND first_seen_at_ms <= ?
              AND last_updated_at_ms >= ?
            ORDER BY last_updated_at_ms DESC
            LIMIT 80
            """,
            (
                event.tenant_id,
                event.group_id,
                OrderLifecycleState.ACTIVE.value,
                OrderLifecycleState.CLAIM_ATTEMPTED.value,
                OrderLifecycleState.EXPIRED.value,
                OrderLifecycleState.DISAPPEARED.value,
                OrderLifecycleState.REMOVED.value,
                claim_received_at_ms,
                claim_received_at_ms - CLAIM_BACKEND_MATCH_WINDOW_MS,
            ),
        ).fetchall()
        if not rows:
            return None, ""

        reply_text = str(payload.get("reply_text") or event.raw_text or "")
        scoped_rows, dispatcher_scope_reason = self.filter_orders_by_claim_dispatcher_target(
            conn,
            rows,
            reply_text,
        )
        if dispatcher_scope_reason:
            rows = scoped_rows
            if not rows:
                return None, ""

        keyword = normalize_loose_order_match_text(payload.get("bid_keyword"))
        if keyword:
            combined_matches = unique_claim_keyword_combination_matches(rows, keyword)
            if combined_matches:
                return combined_matches[0], "unique_bid_pickup_dropoff_keyword"

            keyword_matches = [
                row for row in rows
                if keyword in normalize_loose_order_match_text(
                    " ".join(str(part or "") for part in (
                        row["pickup_text"],
                        row["dropoff_text"],
                        row["remarks"],
                    ))
                )
            ]
            clustered = unique_pickup_cluster(keyword_matches)
            if clustered:
                return clustered[0], "unique_bid_keyword"

        recent_rows = [
            row for row in rows
            if int(row["first_seen_at_ms"] or 0) >= claim_received_at_ms - CLAIM_BACKEND_UNIQUE_RECENT_WINDOW_MS
        ]
        clustered = unique_pickup_cluster(recent_rows)
        if clustered and len(recent_rows) == len(clustered):
            return clustered[0], "unique_recent_order"

        return None, ""

    def filter_orders_by_claim_dispatcher_target(
        self,
        conn: sqlite3.Connection,
        rows: list[sqlite3.Row],
        reply_text: str,
    ) -> tuple[list[sqlite3.Row], str]:
        if not has_mention_marker(reply_text):
            return rows, ""
        filtered = [
            row for row in rows
            if self.claim_mentions_order_source_dispatcher(conn, row, reply_text)
        ]
        return filtered, "dispatcher_scoped"

    def order_has_source_dispatcher_key(
        self,
        conn: sqlite3.Connection,
        order_row: sqlite3.Row,
        dispatcher_key: str,
    ) -> bool:
        if not dispatcher_key:
            return False
        for source in self.load_order_source_events(conn, order_row):
            source_key = normalize_text(source["sender_display_name"])
            if mention_key_matches_name(dispatcher_key, source_key):
                return True
        return False

    def claim_mentions_order_source_dispatcher(
        self,
        conn: sqlite3.Connection,
        order_row: sqlite3.Row,
        reply_text: str,
    ) -> bool:
        for source in self.load_order_source_events(conn, order_row):
            if text_mentions_display_name(reply_text, str(source["sender_display_name"] or "")):
                return True
        return False

    def find_duplicate_claim_evidence(
        self,
        conn: sqlite3.Connection,
        tenant_id: str,
        group_id: str,
        driver_display_name: str,
        app_order_id: str,
        reply_text: str,
        claim_received_at_ms: int,
        window_ms: int,
    ) -> sqlite3.Row | None:
        driver_key = normalize_text(driver_display_name)
        reply_key = normalize_text(reply_text)
        if not driver_key or not reply_key:
            return None
        rows = conn.execute(
            (
                """
                SELECT *
                FROM runtime_claim_evidence
                WHERE tenant_id = ?
                  AND group_id = ?
                  AND claim_received_at_ms >= ?
                  AND claim_received_at_ms <= ?
                ORDER BY ABS(claim_received_at_ms - ?) ASC
                LIMIT 20
                """
                if str(app_order_id or "").startswith("LOOSE:")
                else
                """
                SELECT *
                FROM runtime_claim_evidence
                WHERE tenant_id = ?
                  AND group_id = ?
                  AND app_order_id = ?
                  AND claim_received_at_ms >= ?
                  AND claim_received_at_ms <= ?
                ORDER BY ABS(claim_received_at_ms - ?) ASC
                LIMIT 20
                """
            ),
            (
                (
                    tenant_id,
                    group_id,
                    claim_received_at_ms - window_ms,
                    claim_received_at_ms + window_ms,
                    claim_received_at_ms,
                )
                if str(app_order_id or "").startswith("LOOSE:")
                else (
                    tenant_id,
                    group_id,
                    app_order_id,
                    claim_received_at_ms - window_ms,
                    claim_received_at_ms + window_ms,
                    claim_received_at_ms,
                )
            ),
        ).fetchall()
        for row in rows:
            if normalize_text(row["driver_display_name"]) != driver_key:
                continue
            if normalize_text(row["reply_text"]) != reply_key:
                continue
            return row
        return None

    def mark_dispatch_from_mention_evidence(
        self,
        conn: sqlite3.Connection,
        event: RawLineEvent,
        window_ms: int,
    ) -> list[AuditEntry]:
        payload = event.payload or {}
        notice_text = str(payload.get("notice_text") or event.raw_text or "")
        notice_received_at_ms = parse_int(payload.get("notice_received_at_ms")) or event.received_at_ms
        mentions_user_tag = parse_bool(payload.get("mentions_user_tag"))
        if is_invalid_runtime_actor_name(event.sender_display_name, event.group_name) or has_foreground_ui_noise(notice_text):
            return [
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=None,
                    previous_state=None,
                    next_state=None,
                    reason="dispatch_mention_invalid_sender_or_ui_noise",
                    confidence=0.1,
                    rule_profile_id="default",
                    timestamp_ms=notice_received_at_ms,
                )
            ]
        if has_cancel_change_or_reminder_cue(notice_text):
            cancelled_audits = self.cancel_pending_claims_from_notice(
                conn,
                event,
                notice_text=notice_text,
                notice_received_at_ms=notice_received_at_ms,
                window_ms=window_ms,
            )
            return [
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=None,
                    previous_state=None,
                    next_state=None,
                    reason="dispatch_mention_cancel_change_or_reminder",
                    confidence=0.1,
                    rule_profile_id="default",
                    timestamp_ms=notice_received_at_ms,
                )
            ] + cancelled_audits
        if has_non_dispatch_followup_cue(notice_text):
            return [
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=None,
                    previous_state=None,
                    next_state=None,
                    reason="dispatch_mention_non_dispatch_followup",
                    confidence=0.2,
                    rule_profile_id="default",
                    timestamp_ms=notice_received_at_ms,
                )
            ]
        if (
            text_mentions_display_name(notice_text, event.sender_display_name)
            and not has_dispatch_assignment_cue(notice_text)
        ):
            return [
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=None,
                    previous_state=None,
                    next_state=None,
                    reason="dispatch_mention_non_dispatch_followup",
                    confidence=0.2,
                    rule_profile_id="default",
                    timestamp_ms=notice_received_at_ms,
                )
            ]

        claim_rows = conn.execute(
            """
            SELECT *
            FROM runtime_claim_evidence
            WHERE tenant_id = ?
              AND group_id = ?
              AND status = 'PENDING'
              AND claim_received_at_ms <= ?
              AND claim_received_at_ms >= ?
            ORDER BY claim_received_at_ms DESC
            """,
            (event.tenant_id, event.group_id, notice_received_at_ms, notice_received_at_ms - window_ms),
            ).fetchall()

        matched_claims: list[dict] = []
        dispatcher_scope_reject_count = 0
        for row in claim_rows:
            sequence_score = score_dispatch_claim_sequence(row, notice_text, notice_received_at_ms)
            if sequence_score < DISPATCH_CLAIM_SEQUENCE_SCORE_THRESHOLD:
                continue
            dispatcher_scope_score = self.score_claim_dispatcher_scope(
                conn,
                row,
                event.sender_display_name,
            )
            if dispatcher_scope_score <= 0:
                dispatcher_scope_reject_count += 1
                continue
            sequence_score = min(0.99, sequence_score + dispatcher_scope_score)
            reply_sender = str(row["driver_display_name"] or "").strip()
            app_order_id = str(row["app_order_id"] or "").strip()
            if not app_order_id:
                continue
            runtime_order_id = row["runtime_order_id"]
            if not runtime_order_id:
                resolved_order, resolve_reason = self.resolve_runtime_order_for_loose_claim_at_dispatch(
                    conn,
                    event,
                    row,
                    notice_received_at_ms,
                )
                if resolved_order is None:
                    continue
                runtime_order_id = resolved_order["order_id"]
                sequence_score = min(0.99, sequence_score + 0.04)
            matched_claims.append(
                {
                    "event_id": row["source_event_id"],
                    "app_order_id": app_order_id,
                    "runtime_order_id": runtime_order_id,
                    "reply_sender": reply_sender,
                    "reply_text": str(row["reply_text"] or ""),
                    "received_at_ms": int(row["claim_received_at_ms"] or 0),
                    "sequence_score": sequence_score,
                }
            )

        if not matched_claims:
            if mentions_user_tag:
                return self.mark_user_trip_from_recent_attempt(
                    conn,
                    event,
                    notice_received_at_ms=notice_received_at_ms,
                    window_ms=window_ms,
                )
            return [
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=None,
                    previous_state=None,
                    next_state=None,
                    reason=(
                        "dispatch_mention_no_dispatcher_scoped_claim"
                        if dispatcher_scope_reject_count
                        else "dispatch_mention_no_recent_unique_claim"
                    ),
                    confidence=0.0,
                    rule_profile_id="default",
                    timestamp_ms=notice_received_at_ms,
                )
            ]

        grouped_claims: dict[str, list[dict]] = {}
        unresolved_app_order_ids = set()
        for item in matched_claims:
            runtime_order_id = str(item.get("runtime_order_id") or "").strip()
            if runtime_order_id:
                grouped_claims.setdefault(runtime_order_id, []).append(item)
            else:
                unresolved_app_order_ids.add(item["app_order_id"])

        if unresolved_app_order_ids:
            if len(unresolved_app_order_ids) != 1:
                return [
                    AuditEntry(
                        source_event_id=event.event_id,
                        order_id=None,
                        previous_state=None,
                        next_state=None,
                        reason=f"dispatch_mention_ambiguous_claims:{len(unresolved_app_order_ids)}",
                        confidence=0.2,
                        rule_profile_id="default",
                        timestamp_ms=notice_received_at_ms,
                    )
                ]
            app_order_id = next(iter(unresolved_app_order_ids))
            order_row = self.resolve_runtime_order_by_app_order_id(
                conn,
                event.tenant_id,
                event.group_id,
                app_order_id,
            )
            if order_row is None:
                return [
                    AuditEntry(
                        source_event_id=event.event_id,
                        order_id=None,
                        previous_state=None,
                        next_state=None,
                        reason="dispatch_mention_runtime_order_not_found",
                        confidence=0.2,
                        rule_profile_id="default",
                        timestamp_ms=notice_received_at_ms,
                    )
                ]
            grouped_claims.setdefault(str(order_row["order_id"]), []).extend(
                item for item in matched_claims if not str(item.get("runtime_order_id") or "").strip()
            )

        audits: list[AuditEntry] = []
        for runtime_order_id, claim_group in grouped_claims.items():
            order_row = self.load_order_by_id(conn, event.tenant_id, event.group_id, runtime_order_id)
            if order_row is None:
                audits.append(
                    AuditEntry(
                        source_event_id=event.event_id,
                        order_id=None,
                        previous_state=None,
                        next_state=None,
                        reason="dispatch_mention_runtime_order_not_found",
                        confidence=0.2,
                        rule_profile_id="default",
                        timestamp_ms=notice_received_at_ms,
                    )
                )
                continue
            audits.extend(
                self.apply_dispatch_to_order_claims(
                    conn,
                    event,
                    order_row,
                    claim_group,
                    notice_received_at_ms=notice_received_at_ms,
                    mentions_user_tag=mentions_user_tag,
                )
            )
        return audits

    def apply_dispatch_to_order_claims(
        self,
        conn: sqlite3.Connection,
        event: RawLineEvent,
        order_row: sqlite3.Row,
        matched_claims: list[dict],
        notice_received_at_ms: int,
        mentions_user_tag: bool,
    ) -> list[AuditEntry]:
        previous_state = OrderLifecycleState(order_row["state"])
        if previous_state not in DISPATCH_CLOSABLE_ORDER_STATES:
            return [
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=order_row["order_id"],
                    previous_state=previous_state,
                    next_state=previous_state,
                    reason="dispatch_mention_matched_non_active_order",
                    confidence=0.4,
                    rule_profile_id="default",
                    timestamp_ms=notice_received_at_ms,
                )
            ]

        next_state = (
            OrderLifecycleState.IN_TRIP_CHECK
            if previous_state is OrderLifecycleState.CLAIM_ATTEMPTED and mentions_user_tag
            else OrderLifecycleState.ASSIGNED_OR_UNAVAILABLE
        )
        reason = (
            "dispatch_mention_correlated_to_user_claim"
            if next_state is OrderLifecycleState.IN_TRIP_CHECK
            else "dispatch_mention_correlated_to_unique_claim"
        )

        source_event_ids = json.loads(order_row["source_event_ids_json"] or "[]")
        if event.event_id not in source_event_ids:
            source_event_ids.append(event.event_id)
        conn.execute(
            """
            UPDATE runtime_order_states
            SET state = ?, last_updated_at_ms = ?, source_event_ids_json = ?, updated_at = CURRENT_TIMESTAMP
            WHERE tenant_id = ? AND order_id = ?
            """,
            (
                next_state.value,
                notice_received_at_ms,
                json.dumps(source_event_ids, ensure_ascii=False),
                event.tenant_id,
                order_row["order_id"],
            ),
        )
        if next_state is OrderLifecycleState.IN_TRIP_CHECK:
            self.upsert_trip_session(conn, event, order_row, notice_received_at_ms)
        conn.execute(
            """
            UPDATE runtime_claim_evidence
            SET status = 'CONSUMED',
                runtime_order_id = ?,
                consumed_by_event_id = ?,
                consumed_at_ms = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE source_event_id IN ({})
              AND tenant_id = ?
              AND status = 'PENDING'
            """.format(",".join("?" for _ in matched_claims)),
            (
                order_row["order_id"],
                event.event_id,
                notice_received_at_ms,
                *(item["event_id"] for item in matched_claims),
                event.tenant_id,
            ),
        )
        return [
            AuditEntry(
                source_event_id=event.event_id,
                order_id=order_row["order_id"],
                previous_state=previous_state,
                next_state=next_state,
                reason=reason,
                confidence=0.85,
                rule_profile_id="default",
                timestamp_ms=notice_received_at_ms,
            )
        ]

    def cancel_pending_claims_from_notice(
        self,
        conn: sqlite3.Connection,
        event: RawLineEvent,
        notice_text: str,
        notice_received_at_ms: int,
        window_ms: int,
    ) -> list[AuditEntry]:
        claim_rows = conn.execute(
            """
            SELECT *
            FROM runtime_claim_evidence
            WHERE tenant_id = ?
              AND group_id = ?
              AND status = 'PENDING'
              AND claim_received_at_ms <= ?
              AND claim_received_at_ms >= ?
            ORDER BY claim_received_at_ms DESC
            LIMIT 50
            """,
            (event.tenant_id, event.group_id, notice_received_at_ms, notice_received_at_ms - window_ms),
        ).fetchall()

        matched_rows = []
        matched_order_rows: dict[str, sqlite3.Row] = {}
        matched_order_by_claim_event_id: dict[str, sqlite3.Row] = {}
        for row in claim_rows:
            if score_driver_mention_match(str(row["driver_display_name"] or ""), notice_text) <= 0:
                continue
            if self.score_claim_dispatcher_scope(conn, row, event.sender_display_name) <= 0:
                continue
            matched_rows.append(row)
            order_row = None
            runtime_order_id = str(row["runtime_order_id"] or "").strip()
            if runtime_order_id:
                order_row = self.load_order_by_id(
                    conn,
                    str(row["tenant_id"] or event.tenant_id),
                    str(row["group_id"] or ""),
                    runtime_order_id,
                )
            else:
                resolved_order, _resolve_reason = self.resolve_runtime_order_for_loose_claim_at_dispatch(
                    conn,
                    event,
                    row,
                    notice_received_at_ms,
                )
                order_row = resolved_order
            if order_row is not None:
                matched_order_rows[str(order_row["order_id"])] = order_row
                matched_order_by_claim_event_id[str(row["source_event_id"])] = order_row

        if not matched_rows:
            return []

        for row in matched_rows:
            order_row = matched_order_by_claim_event_id.get(str(row["source_event_id"]))
            order_id = str(order_row["order_id"] if order_row is not None else row["runtime_order_id"] or "").strip()
            conn.execute(
                """
                UPDATE runtime_claim_evidence
                SET status = 'CANCELLED',
                    runtime_order_id = COALESCE(NULLIF(?, ''), runtime_order_id),
                    consumed_by_event_id = ?,
                    consumed_at_ms = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE source_event_id = ?
                  AND tenant_id = ?
                  AND status = 'PENDING'
                """,
                (
                    order_id,
                    event.event_id,
                    notice_received_at_ms,
                    row["source_event_id"],
                    event.tenant_id,
                ),
            )

        audits = []
        for row in matched_rows:
            order_row = matched_order_by_claim_event_id.get(str(row["source_event_id"]))
            order_id = str(order_row["order_id"] if order_row is not None else row["runtime_order_id"] or "").strip()
            audits.append(
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=order_id or None,
                    previous_state=None,
                    next_state=None,
                    reason="runtime_claim_evidence_cancelled_by_notice",
                    confidence=0.8,
                    rule_profile_id="default",
                    timestamp_ms=notice_received_at_ms,
                )
            )
        for order_row in matched_order_rows.values():
            previous_state = OrderLifecycleState(order_row["state"])
            if previous_state not in {
                OrderLifecycleState.ACTIVE,
                OrderLifecycleState.CLAIM_ATTEMPTED,
                OrderLifecycleState.EXPIRED,
            }:
                continue
            source_event_ids = json.loads(order_row["source_event_ids_json"] or "[]")
            if event.event_id not in source_event_ids:
                source_event_ids.append(event.event_id)
            conn.execute(
                """
                UPDATE runtime_order_states
                SET state = ?, last_updated_at_ms = ?, source_event_ids_json = ?, updated_at = CURRENT_TIMESTAMP
                WHERE tenant_id = ? AND order_id = ?
                """,
                (
                    OrderLifecycleState.ASSIGNED_OR_UNAVAILABLE.value,
                    notice_received_at_ms,
                    json.dumps(source_event_ids, ensure_ascii=False),
                    event.tenant_id,
                    order_row["order_id"],
                ),
            )
            audits.append(
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=order_row["order_id"],
                    previous_state=previous_state,
                    next_state=OrderLifecycleState.ASSIGNED_OR_UNAVAILABLE,
                    reason="runtime_order_cancelled_by_notice",
                    confidence=0.8,
                    rule_profile_id="default",
                    timestamp_ms=notice_received_at_ms,
                )
            )
        return audits

    def resolve_runtime_order_for_loose_claim_at_dispatch(
        self,
        conn: sqlite3.Connection,
        event: RawLineEvent,
        claim_row: sqlite3.Row,
        notice_received_at_ms: int,
    ) -> tuple[sqlite3.Row | None, str]:
        claim_received_at_ms = int(claim_row["claim_received_at_ms"] or 0)
        rows = conn.execute(
            """
            SELECT *
            FROM runtime_order_states
            WHERE tenant_id = ?
              AND group_id = ?
              AND state IN (?, ?, ?, ?, ?)
              AND first_seen_at_ms <= ?
              AND (
                  last_updated_at_ms >= ?
                  OR first_seen_at_ms >= ?
              )
            ORDER BY last_updated_at_ms DESC
            LIMIT 100
            """,
            (
                event.tenant_id,
                event.group_id,
                OrderLifecycleState.ACTIVE.value,
                OrderLifecycleState.CLAIM_ATTEMPTED.value,
                OrderLifecycleState.EXPIRED.value,
                OrderLifecycleState.DISAPPEARED.value,
                OrderLifecycleState.REMOVED.value,
                notice_received_at_ms,
                claim_received_at_ms - LOOSE_CLAIM_ORDER_MATCH_WINDOW_MS,
                notice_received_at_ms - LOOSE_CLAIM_ORDER_MATCH_WINDOW_MS,
            ),
        ).fetchall()
        if not rows:
            return None, ""

        reply_text = str(claim_row["reply_text"] or "")
        target_key = first_mention_key(reply_text)
        dispatch_key = normalize_text(event.sender_display_name)
        if has_mention_marker(reply_text):
            if not text_mentions_display_name(reply_text, event.sender_display_name):
                return None, ""
            source_scoped_rows = [
                row for row in rows
                if self.claim_mentions_order_source_dispatcher(conn, row, reply_text)
            ]
            if source_scoped_rows:
                rows = source_scoped_rows
        elif dispatch_key:
            rows = [
                row for row in rows
                if self.order_has_source_dispatcher_key(conn, row, dispatch_key)
            ]
            if not rows:
                return None, ""

        keyword = normalize_loose_order_match_text(
            claim_keyword_from_reply_text(
                str(claim_row["reply_text"] or ""),
                event.sender_display_name,
            )
        )
        if keyword:
            combined_matches = unique_claim_keyword_combination_matches(rows, keyword)
            if combined_matches:
                return combined_matches[0], "loose_claim_pickup_dropoff_keyword"

            keyword_matches = [
                row for row in rows
                if keyword in normalize_loose_order_match_text(
                    " ".join(str(part or "") for part in (
                        row["pickup_text"],
                        row["dropoff_text"],
                        row["remarks"],
                    ))
                )
            ]
            clustered = unique_pickup_cluster(keyword_matches)
            if clustered:
                return clustered[0], "loose_claim_keyword"

            token_matches = unique_claim_keyword_token_matches(rows, keyword)
            if token_matches:
                return token_matches[0], "loose_claim_keyword_token"

        recent_rows = [
            row for row in rows
            if int(row["first_seen_at_ms"] or 0) >= claim_received_at_ms - CLAIM_BACKEND_UNIQUE_RECENT_WINDOW_MS
        ]
        clustered = unique_pickup_cluster(recent_rows)
        if clustered and len(recent_rows) == len(clustered):
            return clustered[0], "loose_claim_unique_recent_order"

        return None, ""

    def score_claim_dispatcher_scope(
        self,
        conn: sqlite3.Connection,
        claim_row: sqlite3.Row,
        dispatch_sender: str,
    ) -> float:
        dispatch_key = normalize_text(dispatch_sender)
        if not dispatch_key:
            return 0.0

        reply_text = str(claim_row["reply_text"] or "")
        target_key = first_mention_key(reply_text)
        if has_mention_marker(reply_text):
            return 0.08 if text_mentions_display_name(reply_text, dispatch_sender) else 0.0

        runtime_order_id = str(claim_row["runtime_order_id"] or "").strip()
        if not runtime_order_id:
            return 0.03
        order_row = self.load_order_by_id(
            conn,
            str(claim_row["tenant_id"] or ""),
            str(claim_row["group_id"] or ""),
            runtime_order_id,
        )
        if order_row is None:
            return 0.0
        return 0.05 if self.order_has_source_dispatcher_key(conn, order_row, dispatch_key) else 0.03

    def mark_dispatch_without_claim_by_order_type(
        self,
        conn: sqlite3.Connection,
        event: RawLineEvent,
        notice_text: str,
        notice_received_at_ms: int,
        window_ms: int,
    ) -> list[AuditEntry]:
        keywords = dispatch_order_type_keywords(notice_text)
        if not keywords:
            return []

        fallback_window_ms = max(window_ms, DISPATCH_ORDER_TYPE_FALLBACK_WINDOW_MS)
        rows = conn.execute(
            """
            SELECT *
            FROM runtime_order_states
            WHERE tenant_id = ?
              AND group_id = ?
              AND state IN (?, ?)
              AND last_updated_at_ms <= ?
              AND last_updated_at_ms >= ?
            ORDER BY last_updated_at_ms DESC
            LIMIT 50
            """,
            (
                event.tenant_id,
                event.group_id,
                OrderLifecycleState.ACTIVE.value,
                OrderLifecycleState.CLAIM_ATTEMPTED.value,
                notice_received_at_ms,
                notice_received_at_ms - fallback_window_ms,
            ),
        ).fetchall()

        dispatcher_key = normalize_text(event.sender_display_name)
        matches = []
        for row in rows:
            source_rows = self.load_order_source_events(conn, row)
            if dispatcher_key and not any(
                normalize_text(source["sender_display_name"]) == dispatcher_key
                for source in source_rows
            ):
                continue
            haystack_parts = [
                row["pickup_text"],
                row["dropoff_text"],
                row["remarks"],
            ]
            for source in source_rows:
                haystack_parts.append(source["raw_text"])
                try:
                    payload = json.loads(source["payload_json"] or "{}")
                except json.JSONDecodeError:
                    payload = {}
                haystack_parts.append(str(payload.get("selected_raw") or ""))
            haystack = normalize_text(" ".join(str(part or "") for part in haystack_parts))
            if any(keyword in haystack for keyword in keywords):
                matches.append(row)

        pickup_clusters: dict[str, list[sqlite3.Row]] = {}
        for row in matches:
            pickup_key = normalize_loose_order_match_text(row["pickup_text"])
            if pickup_key:
                pickup_clusters.setdefault(pickup_key, []).append(row)

        if len(pickup_clusters) != 1:
            if matches:
                return [
                    AuditEntry(
                        source_event_id=event.event_id,
                        order_id=None,
                        previous_state=None,
                        next_state=None,
                        reason=f"dispatch_mention_type_keyword_without_claim_ambiguous:{len(pickup_clusters)}",
                        confidence=0.25,
                        rule_profile_id="default",
                        timestamp_ms=notice_received_at_ms,
                    )
                ]
            return []

        cluster_rows = next(iter(pickup_clusters.values()))
        audits: list[AuditEntry] = []
        next_state = OrderLifecycleState.ASSIGNED_OR_UNAVAILABLE
        for order_row in cluster_rows:
            previous_state = OrderLifecycleState(order_row["state"])
            source_event_ids = json.loads(order_row["source_event_ids_json"] or "[]")
            if event.event_id not in source_event_ids:
                source_event_ids.append(event.event_id)
            conn.execute(
                """
                UPDATE runtime_order_states
                SET state = ?, last_updated_at_ms = ?, source_event_ids_json = ?, updated_at = CURRENT_TIMESTAMP
                WHERE tenant_id = ? AND order_id = ?
                """,
                (
                    next_state.value,
                    notice_received_at_ms,
                    json.dumps(source_event_ids, ensure_ascii=False),
                    event.tenant_id,
                    order_row["order_id"],
                ),
            )
            audits.append(
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=order_row["order_id"],
                    previous_state=previous_state,
                    next_state=next_state,
                    reason=f"dispatch_mention_type_keyword_without_claim:{','.join(keywords)}",
                    confidence=0.72,
                    rule_profile_id="default",
                    timestamp_ms=notice_received_at_ms,
                )
            )
        return audits

    def mark_dispatch_without_claim_by_unique_recent_order(
        self,
        conn: sqlite3.Connection,
        event: RawLineEvent,
        notice_text: str,
        notice_received_at_ms: int,
    ) -> list[AuditEntry]:
        if not has_dispatch_assignment_cue(notice_text):
            return []
        if has_non_dispatch_followup_cue(notice_text):
            return [
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=None,
                    previous_state=None,
                    next_state=None,
                    reason="dispatch_mention_assignment_cue_suppressed_followup",
                    confidence=0.2,
                    rule_profile_id="default",
                    timestamp_ms=notice_received_at_ms,
                )
            ]

        rows = conn.execute(
            """
            SELECT *
            FROM runtime_order_states
            WHERE tenant_id = ?
              AND group_id = ?
              AND state IN (?, ?)
              AND last_updated_at_ms <= ?
              AND last_updated_at_ms >= ?
              AND first_seen_at_ms >= ?
            ORDER BY last_updated_at_ms DESC
            LIMIT 20
            """,
            (
                event.tenant_id,
                event.group_id,
                OrderLifecycleState.ACTIVE.value,
                OrderLifecycleState.CLAIM_ATTEMPTED.value,
                notice_received_at_ms,
                notice_received_at_ms - DISPATCH_GENERIC_ASSIGNMENT_FALLBACK_WINDOW_MS,
                notice_received_at_ms - DISPATCH_GENERIC_ASSIGNMENT_FALLBACK_WINDOW_MS,
            ),
        ).fetchall()

        dispatcher_key = normalize_text(event.sender_display_name)
        candidates = []
        for row in rows:
            source_rows = self.load_order_source_events(conn, row)
            if dispatcher_key and not any(
                normalize_text(source["sender_display_name"]) == dispatcher_key
                for source in source_rows
            ):
                continue
            candidates.append(row)

        pickup_clusters: dict[str, list[sqlite3.Row]] = {}
        for row in candidates:
            pickup_key = normalize_order_match_text(row["pickup_text"])
            if pickup_key:
                pickup_clusters.setdefault(pickup_key, []).append(row)

        if len(pickup_clusters) != 1:
            if candidates:
                return [
                    AuditEntry(
                        source_event_id=event.event_id,
                        order_id=None,
                        previous_state=None,
                        next_state=None,
                        reason=f"dispatch_mention_unique_recent_order_ambiguous:{len(pickup_clusters)}",
                        confidence=0.25,
                        rule_profile_id="default",
                        timestamp_ms=notice_received_at_ms,
                    )
                ]
            return []

        cluster_rows = next(iter(pickup_clusters.values()))
        audits: list[AuditEntry] = []
        next_state = OrderLifecycleState.ASSIGNED_OR_UNAVAILABLE
        for order_row in cluster_rows:
            previous_state = OrderLifecycleState(order_row["state"])
            source_event_ids = json.loads(order_row["source_event_ids_json"] or "[]")
            if event.event_id not in source_event_ids:
                source_event_ids.append(event.event_id)
            conn.execute(
                """
                UPDATE runtime_order_states
                SET state = ?, last_updated_at_ms = ?, source_event_ids_json = ?, updated_at = CURRENT_TIMESTAMP
                WHERE tenant_id = ? AND order_id = ?
                """,
                (
                    next_state.value,
                    notice_received_at_ms,
                    json.dumps(source_event_ids, ensure_ascii=False),
                    event.tenant_id,
                    order_row["order_id"],
                ),
            )
            audits.append(
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=order_row["order_id"],
                    previous_state=previous_state,
                    next_state=next_state,
                    reason="dispatch_mention_unique_recent_order_without_claim",
                    confidence=0.62,
                    rule_profile_id="default",
                    timestamp_ms=notice_received_at_ms,
                )
            )
        return audits

    def load_order_source_events(
        self,
        conn: sqlite3.Connection,
        order_row: sqlite3.Row,
    ) -> list[sqlite3.Row]:
        try:
            source_event_ids = json.loads(order_row["source_event_ids_json"] or "[]")
        except json.JSONDecodeError:
            source_event_ids = []
        if not source_event_ids:
            return []
        placeholders = ",".join("?" for _ in source_event_ids)
        return conn.execute(
            f"""
            SELECT event_id, sender_display_name, raw_text, payload_json
            FROM runtime_events
            WHERE event_id IN ({placeholders})
            """,
            tuple(source_event_ids),
        ).fetchall()

    def mark_user_trip_from_recent_attempt(
        self,
        conn: sqlite3.Connection,
        event: RawLineEvent,
        notice_received_at_ms: int,
        window_ms: int,
    ) -> list[AuditEntry]:
        rows = conn.execute(
            """
            SELECT *
            FROM runtime_order_states
            WHERE tenant_id = ?
              AND group_id = ?
              AND state = ?
              AND last_updated_at_ms <= ?
              AND last_updated_at_ms >= ?
            ORDER BY last_updated_at_ms DESC
            LIMIT 3
            """,
            (
                event.tenant_id,
                event.group_id,
                OrderLifecycleState.CLAIM_ATTEMPTED.value,
                notice_received_at_ms,
                notice_received_at_ms - window_ms,
            ),
        ).fetchall()
        if len(rows) != 1:
            reason = (
                "dispatch_mention_user_tag_no_recent_claim_attempt"
                if len(rows) == 0
                else "dispatch_mention_user_tag_ambiguous_claim_attempts"
            )
            return [
                AuditEntry(
                    source_event_id=event.event_id,
                    order_id=None,
                    previous_state=None,
                    next_state=None,
                    reason=reason,
                    confidence=0.2 if rows else 0.0,
                    rule_profile_id="default",
                    timestamp_ms=notice_received_at_ms,
                )
            ]

        order_row = rows[0]
        source_event_ids = json.loads(order_row["source_event_ids_json"] or "[]")
        if event.event_id not in source_event_ids:
            source_event_ids.append(event.event_id)
        conn.execute(
            """
            UPDATE runtime_order_states
            SET state = ?, last_updated_at_ms = ?, source_event_ids_json = ?, updated_at = CURRENT_TIMESTAMP
            WHERE tenant_id = ? AND order_id = ?
            """,
            (
                OrderLifecycleState.IN_TRIP_CHECK.value,
                notice_received_at_ms,
                json.dumps(source_event_ids, ensure_ascii=False),
                event.tenant_id,
                order_row["order_id"],
            ),
        )
        self.upsert_trip_session(conn, event, order_row, notice_received_at_ms)
        return [
            AuditEntry(
                source_event_id=event.event_id,
                order_id=order_row["order_id"],
                previous_state=OrderLifecycleState.CLAIM_ATTEMPTED,
                next_state=OrderLifecycleState.IN_TRIP_CHECK,
                reason="dispatch_mention_user_tag_after_claim_attempt",
                confidence=0.9,
                rule_profile_id="default",
                timestamp_ms=notice_received_at_ms,
            )
        ]

    def upsert_trip_session(
        self,
        conn: sqlite3.Connection,
        event: RawLineEvent,
        order_row: sqlite3.Row,
        started_at_ms: int,
    ) -> None:
        trip_id = f"TRIP_{order_row['order_id']}"
        conn.execute(
            """
            INSERT INTO runtime_trip_sessions (
                trip_id, tenant_id, board_id, order_id, group_id, group_name,
                pickup_text, dropoff_text, state, started_at_ms,
                source_event_id, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(trip_id) DO UPDATE SET
                state = excluded.state,
                started_at_ms = excluded.started_at_ms,
                cleared_at_ms = NULL,
                clear_reason = NULL,
                source_event_id = excluded.source_event_id,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                trip_id,
                event.tenant_id,
                event.board_id,
                order_row["order_id"],
                order_row["group_id"],
                order_row["group_name"],
                order_row["pickup_text"],
                order_row["dropoff_text"],
                OrderLifecycleState.IN_TRIP_CHECK.value,
                started_at_ms,
                event.event_id,
            ),
        )

    def load_order_by_id(
        self,
        conn: sqlite3.Connection,
        tenant_id: str,
        group_id: str,
        order_id: str | None,
    ) -> sqlite3.Row | None:
        if not order_id:
            return None
        return conn.execute(
            """
            SELECT *
            FROM runtime_order_states
            WHERE tenant_id = ? AND group_id = ? AND order_id = ?
            """,
            (tenant_id, group_id, order_id),
        ).fetchone()

    def resolve_runtime_order_by_app_order_id(
        self,
        conn: sqlite3.Connection,
        tenant_id: str,
        group_id: str,
        app_order_id: str,
    ) -> sqlite3.Row | None:
        direct = conn.execute(
            """
            SELECT *
            FROM runtime_order_states
            WHERE tenant_id = ? AND group_id = ? AND order_id = ?
            """,
            (tenant_id, group_id, app_order_id),
        ).fetchone()
        if direct is not None:
            return direct

        event_rows = conn.execute(
            """
            SELECT event_id, payload_json
            FROM runtime_events
            WHERE tenant_id = ? AND group_id = ? AND tag IN ('SHADOW_EVIDENCE', 'FOREGROUND_MESSAGE_EVIDENCE')
            """,
            (tenant_id, group_id),
        ).fetchall()
        source_event_ids: set[str] = set()
        for row in event_rows:
            try:
                payload = json.loads(row["payload_json"] or "{}")
            except json.JSONDecodeError:
                continue
            if str(payload.get("order_id") or "") == app_order_id:
                source_event_ids.add(str(row["event_id"]))
        if not source_event_ids:
            return None

        candidate_rows = conn.execute(
            """
            SELECT *
            FROM runtime_order_states
            WHERE tenant_id = ? AND group_id = ?
            """,
            (tenant_id, group_id),
        ).fetchall()
        matches = []
        for row in candidate_rows:
            try:
                order_source_event_ids = set(json.loads(row["source_event_ids_json"] or "[]"))
            except json.JSONDecodeError:
                continue
            if order_source_event_ids & source_event_ids:
                matches.append(row)
        if len(matches) != 1:
            return None
        return matches[0]

    def upsert_pool_item(
        self,
        conn: sqlite3.Connection,
        event: RawLineEvent,
        order: OrderState,
        pool_id: str,
        raw_block_hash: str,
        pool_item_key: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO runtime_order_pools (
                pool_id, tenant_id, board_id, group_id, group_name, dispatcher,
                notification_key, raw_block_hash, received_at_ms, source_quality,
                status, first_event_id, last_event_id, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(pool_id) DO UPDATE SET
                last_event_id = excluded.last_event_id,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                pool_id,
                event.tenant_id,
                event.board_id,
                event.group_id,
                event.group_name,
                event.sender_display_name,
                event.notification_key,
                raw_block_hash,
                event.received_at_ms,
                event.source_quality,
                event.event_id,
                event.event_id,
            ),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO runtime_order_pool_items (
                pool_id, order_id, fingerprint, pickup_text, dropoff_text, event_id
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                pool_id,
                order.order_id,
                pool_item_key,
                order.pickup_text,
                order.dropoff_text,
                event.event_id,
            ),
        )

    def extract_app_order_ids(
        self,
        conn: sqlite3.Connection,
        source_event_ids: list[str] | tuple[str, ...],
    ) -> list[str]:
        if not source_event_ids:
            return []
        placeholders = ",".join("?" for _ in source_event_ids)
        rows = conn.execute(
            f"""
            SELECT payload_json
            FROM runtime_events
            WHERE event_id IN ({placeholders})
            """,
            tuple(source_event_ids),
        ).fetchall()
        app_order_ids: list[str] = []
        for row in rows:
            try:
                payload = json.loads(row["payload_json"] or "{}")
            except json.JSONDecodeError:
                continue
            app_order_id = str(payload.get("order_id") or "").strip()
            if app_order_id and app_order_id not in app_order_ids:
                app_order_ids.append(app_order_id)
        return app_order_ids

    def finalize_stale_pools(
        self,
        conn: sqlite3.Connection,
        now_ms: int,
        settle_ms: int,
        refresh_window_ms: int,
        tenant_id: str | None = None,
    ) -> list[AuditEntry]:
        tenant_clause = "AND tenant_id = ?" if tenant_id else ""
        params: list[object] = [now_ms - settle_ms]
        if tenant_id:
            params.append(tenant_id)
        pools = conn.execute(
            f"""
            SELECT * FROM runtime_order_pools
            WHERE status = 'OPEN' AND received_at_ms <= ?
              {tenant_clause}
            ORDER BY received_at_ms ASC, pool_id ASC
            """,
            params,
        ).fetchall()
        audits: list[AuditEntry] = []
        for pool in pools:
            conn.execute(
                """
                UPDATE runtime_order_pools
                SET status = 'FINALIZED', finalized_at_ms = ?, updated_at = CURRENT_TIMESTAMP
                WHERE pool_id = ?
                """,
                (now_ms, pool["pool_id"]),
            )
            audits.extend(self._apply_subset_refresh(conn, pool, refresh_window_ms))
        return audits

    def _apply_subset_refresh(
        self,
        conn: sqlite3.Connection,
        current_pool: sqlite3.Row,
        refresh_window_ms: int,
    ) -> list[AuditEntry]:
        if current_pool["source_quality"] != "SOURCE_COMPLETE":
            return []
        current_items = load_pool_items(conn, current_pool["pool_id"])
        if not current_items:
            return []

        previous_pool = conn.execute(
            """
            SELECT *
            FROM runtime_order_pools
            WHERE tenant_id = ?
              AND group_id = ?
              AND dispatcher = ?
              AND status = 'FINALIZED'
              AND pool_id != ?
              AND received_at_ms < ?
              AND received_at_ms >= ?
              AND source_quality = 'SOURCE_COMPLETE'
            ORDER BY received_at_ms DESC
            LIMIT 1
            """,
            (
                current_pool["tenant_id"],
                current_pool["group_id"],
                current_pool["dispatcher"],
                current_pool["pool_id"],
                current_pool["received_at_ms"],
                current_pool["received_at_ms"] - refresh_window_ms,
            ),
        ).fetchone()
        if previous_pool is None:
            return []

        previous_items = load_pool_items(conn, previous_pool["pool_id"])
        if len(previous_items) < 2:
            return []

        current_fingerprints = set(current_items)
        previous_fingerprints = set(previous_items)
        if len(current_fingerprints) == 1 and not has_prior_pool_with_same_items(
            conn,
            previous_pool,
            previous_fingerprints,
            refresh_window_ms,
        ):
            return []
        if not current_fingerprints < previous_fingerprints:
            return []

        removed_fingerprints = previous_fingerprints - current_fingerprints
        audits: list[AuditEntry] = []
        for fingerprint in removed_fingerprints:
            previous_item = previous_items[fingerprint]
            order = conn.execute(
                """
                SELECT *
                FROM runtime_order_states
                WHERE tenant_id = ? AND order_id = ? AND state IN (?, ?)
                """,
                (
                    current_pool["tenant_id"],
                    previous_item["order_id"],
                    OrderLifecycleState.ACTIVE.value,
                    OrderLifecycleState.CLAIM_ATTEMPTED.value,
                ),
            ).fetchone()
            if order is None:
                continue
            previous_state = OrderLifecycleState(order["state"])
            next_state = OrderLifecycleState.DISAPPEARED
            conn.execute(
                """
                UPDATE runtime_order_states
                SET state = ?, last_updated_at_ms = ?, updated_at = CURRENT_TIMESTAMP
                WHERE tenant_id = ? AND order_id = ?
                """,
                (
                    next_state.value,
                    current_pool["received_at_ms"],
                    current_pool["tenant_id"],
                    order["order_id"],
                ),
            )
            audits.append(
                AuditEntry(
                    source_event_id=current_pool["last_event_id"],
                    order_id=order["order_id"],
                    previous_state=previous_state,
                    next_state=next_state,
                    reason=(
                        "order_disappeared_from_pool:"
                        f" previous_pool={previous_pool['pool_id']} current_pool={current_pool['pool_id']}"
                    ),
                    confidence=0.95,
                    rule_profile_id="default",
                    timestamp_ms=current_pool["received_at_ms"],
                )
            )
        return audits

    def expire_stale_active_orders(
        self,
        conn: sqlite3.Connection,
        now_ms: int,
        ttl_ms: int,
        tenant_id: str | None = None,
    ) -> list[AuditEntry]:
        cutoff_ms = now_ms - ttl_ms
        tenant_clause = "AND tenant_id = ?" if tenant_id else ""
        params: list[object] = [
            OrderLifecycleState.ACTIVE.value,
            OrderLifecycleState.CLAIM_ATTEMPTED.value,
            cutoff_ms,
        ]
        if tenant_id:
            params.append(tenant_id)
        rows = conn.execute(
            f"""
            SELECT *
            FROM runtime_order_states
            WHERE state IN (?, ?) AND first_seen_at_ms <= ?
              {tenant_clause}
            """,
            params,
        ).fetchall()
        audits: list[AuditEntry] = []
        for row in rows:
            previous_state = OrderLifecycleState(row["state"])
            conn.execute(
                """
                UPDATE runtime_order_states
                SET state = ?, last_updated_at_ms = ?, updated_at = CURRENT_TIMESTAMP
                WHERE tenant_id = ? AND order_id = ?
                """,
                (
                    OrderLifecycleState.EXPIRED.value,
                    now_ms,
                    row["tenant_id"],
                    row["order_id"],
                ),
            )
            audits.append(
                AuditEntry(
                    source_event_id="runtime_ttl_sweep",
                    order_id=row["order_id"],
                    previous_state=previous_state,
                    next_state=OrderLifecycleState.EXPIRED,
                    reason="immediate_order_active_ttl_expired:sweep",
                    confidence=0.95,
                    rule_profile_id="default",
                    timestamp_ms=now_ms,
                )
            )
        return audits


def row_to_order(row: sqlite3.Row) -> OrderState:
    return OrderState(
        order_id=row["order_id"],
        group_id=row["group_id"],
        group_name=row["group_name"] or "",
        fingerprint=row["fingerprint"],
        pickup_text=row["pickup_text"],
        dropoff_text=row["dropoff_text"],
        remarks=row["remarks"],
        state=OrderLifecycleState(row["state"]),
        first_seen_at_ms=int(row["first_seen_at_ms"]),
        last_updated_at_ms=int(row["last_updated_at_ms"]),
        source_event_ids=tuple(json.loads(row["source_event_ids_json"] or "[]")),
    )


def load_pool_items(conn: sqlite3.Connection, pool_id: str) -> dict[str, sqlite3.Row]:
    rows = conn.execute(
        """
        SELECT *
        FROM runtime_order_pool_items
        WHERE pool_id = ?
        """,
        (pool_id,),
    ).fetchall()
    return {row["fingerprint"]: row for row in rows}


def has_prior_pool_with_same_items(
    conn: sqlite3.Connection,
    previous_pool: sqlite3.Row,
    previous_fingerprints: set[str],
    refresh_window_ms: int,
) -> bool:
    rows = conn.execute(
        """
        SELECT *
        FROM runtime_order_pools
        WHERE tenant_id = ?
          AND group_id = ?
          AND dispatcher = ?
          AND status = 'FINALIZED'
          AND pool_id != ?
          AND received_at_ms < ?
          AND received_at_ms >= ?
          AND source_quality = 'SOURCE_COMPLETE'
        ORDER BY received_at_ms DESC
        LIMIT 5
        """,
        (
            previous_pool["tenant_id"],
            previous_pool["group_id"],
            previous_pool["dispatcher"],
            previous_pool["pool_id"],
            previous_pool["received_at_ms"],
            previous_pool["received_at_ms"] - refresh_window_ms,
        ),
    ).fetchall()
    for row in rows:
        if set(load_pool_items(conn, row["pool_id"])) == previous_fingerprints:
            return True
    return False


def score_dispatch_claim_sequence(
    claim_row: sqlite3.Row,
    notice_text: str,
    notice_received_at_ms: int,
) -> float:
    """Score CLAIM_REPLY -> DISPATCH_MENTION sequence evidence.

    This keeps assignment deterministic while using an LM-style context-window
    score: candidate claim, mention token match, recency, and resolved order.
    """
    score = 0.0

    driver_score = score_driver_mention_match(
        str(claim_row["driver_display_name"] or ""),
        notice_text,
    )
    if driver_score <= 0:
        return 0.0
    score += driver_score

    claim_received_at_ms = int(claim_row["claim_received_at_ms"] or 0)
    age_ms = max(0, notice_received_at_ms - claim_received_at_ms)
    if age_ms <= 2 * 60_000:
        score += 0.14
    elif age_ms <= 5 * 60_000:
        score += 0.10
    elif age_ms <= 20 * 60_000:
        score += 0.04

    if claim_row["runtime_order_id"]:
        score += 0.05

    if token_overlap_score(str(claim_row["reply_text"] or ""), notice_text) > 0:
        score += 0.03

    return min(score, 0.99)


def score_driver_mention_match(driver_display_name: str, notice_text: str) -> float:
    driver_key = normalize_text(driver_display_name)
    if not driver_key:
        return 0.0

    if text_mentions_display_name(notice_text, driver_display_name):
        return 0.74
    if has_mention_marker(notice_text) and is_ascii_display_name(driver_display_name):
        return 0.0

    mention_keys = extract_mention_keys(notice_text)
    if not mention_keys:
        mention_keys = [normalize_text(notice_text)]

    for mention_key in mention_keys:
        if not mention_key:
            continue
        if mention_key == driver_key:
            return 0.74
        if driver_key in mention_key:
            return 0.72
        if len(mention_key) >= 3 and mention_key in driver_key:
            return 0.70

    return 0.0


def first_mention_key(text: str) -> str:
    keys = extract_mention_keys(text)
    return keys[0] if keys else ""


def mention_key_matches_name(mention_key: str, name_key: str) -> bool:
    if not mention_key or not name_key:
        return False
    if mention_key == name_key:
        return True
    if name_key in mention_key:
        return True
    return len(mention_key) >= 3 and mention_key in name_key


def extract_mention_keys(text: str) -> list[str]:
    result: list[str] = []
    for match in re.finditer(r"[@＠]\s*([^\s:：,，、]{1,32})", text or ""):
        key = normalize_text(match.group(1))
        if key:
            result.append(key)
    return result


def has_mention_marker(text: str) -> bool:
    return bool(re.search(r"[@＠嚗]", text or ""))


def text_mentions_display_name(text: str, display_name: str) -> bool:
    name = str(display_name or "").strip()
    name_key = normalize_text(name)
    if not name_key:
        return False

    for tail in re.split(r"[@＠嚗]", text or "")[1:]:
        raw_tail = tail.strip()
        if not raw_tail:
            continue
        if ascii_name_prefix_conflict(raw_tail, name):
            continue
        if raw_mention_starts_with_display_name(raw_tail, name):
            return True
        tail_key = normalize_text(raw_tail)
        if not tail_key:
            continue
        if len(name_key) == 1:
            first_token = re.split(r"[\s:：,，;；]", raw_tail, maxsplit=1)[0]
            if normalize_text(first_token) == name_key:
                return True
            continue
        if tail_key.startswith(name_key):
            return True
        if len(name_key) >= 3 and name_key in tail_key[: max(len(name_key) + 6, 16)]:
            return True
    return False


def raw_mention_starts_with_display_name(raw_tail: str, display_name: str) -> bool:
    raw_name = str(display_name or "").strip()
    if not raw_tail or not raw_name:
        return False
    if ascii_name_prefix_conflict(raw_tail, raw_name):
        return False
    tail_key = re.sub(r"\s+", "", raw_tail).casefold()
    name_key = re.sub(r"\s+", "", raw_name).casefold()
    if not name_key or not tail_key.startswith(name_key):
        return False
    if len(normalize_text(raw_name)) > 1:
        return True
    return re.match(rf"^{re.escape(raw_name)}(?:\s|[:：,，;；]|$)", raw_tail, flags=re.IGNORECASE) is not None


def token_overlap_score(left: str, right: str) -> float:
    left_tokens = semantic_tokens(left)
    right_tokens = semantic_tokens(right)
    if not left_tokens or not right_tokens:
        return 0.0
    overlap = left_tokens & right_tokens
    return len(overlap) / max(len(left_tokens), 1)


def is_ascii_display_name(display_name: str) -> bool:
    return re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._\\-]{1,31}", str(display_name or "").strip()) is not None


def ascii_name_prefix_conflict(raw_tail: str, display_name: str) -> bool:
    raw_name = str(display_name or "").strip()
    if not is_ascii_display_name(raw_name) or " " in raw_name:
        return False
    tail = str(raw_tail or "").lstrip()
    if not tail.casefold().startswith(raw_name.casefold()):
        return False
    rest = tail[len(raw_name):]
    return re.match(r"\s+[A-Za-z0-9]", rest) is not None


def semantic_tokens(text: str) -> set[str]:
    normalized = normalize_text(text)
    if not normalized:
        return set()
    tokens = set(re.findall(r"[a-zA-Z]{2,}|\d{1,4}|[\u4e00-\u9fff]{2,6}", normalized))
    return {token for token in tokens if len(token) >= 2}


def claim_keyword_from_reply_text(reply_text: str, target_display_name: str = "") -> str:
    text = str(reply_text or "")
    text = re.sub(r"^[^:：]{1,32}[:：]", " ", text)
    text = strip_claim_target_mention(text, target_display_name)
    text = strip_claim_eta_noise(text)
    text = strip_claim_question_tail(text)
    text = re.sub(r"\d+\s*(分|分鐘)?", " ", text)
    text = re.sub(r"(準|到|派|搶|可|可以|謝謝|麻煩|趕|急|加群找我|喊單快丟資|喊單|快丟資)", " ", text)
    text = strip_claim_question_tail(text)
    return normalize_order_match_text(text)


def strip_claim_question_tail(text: str) -> str:
    result = str(text or "").strip()
    result = re.sub(r"(?:等嗎|等ㄇ|可嗎|可ㄇ|到嗎|到ㄇ|嗎|ㄇ|呢)+\s*$", " ", result)
    result = re.sub(r"(?:晚|準|到|等)+\s*$", " ", result)
    return result


def normalize_loose_order_match_text(value: str | None) -> str:
    key = normalize_order_match_text(value).replace("臺", "台")
    return re.sub(r"[區鄉鎮村里]", "", key)


def strip_claim_eta_noise(text: str) -> str:
    """Remove ETA/bid suffixes while preserving location keywords."""
    if not text:
        return ""
    result = str(text)
    eta_words = (
        "\u5206\u9418",
        "\u5206",
        "\u5c0e",
        "\u665a",
        "\u6e96",
        "\u53ef",
        "\u5167",
        "\u5230",
        "\u7b49",
    )
    eta_pattern = "|".join(re.escape(word) for word in eta_words)
    result = re.sub(rf"\d+\s*(?:{eta_pattern})?\s*\d*", " ", result)
    result = re.sub(r"[，,、\s]*(?:預約|約|抵達|到達|到點).*$", " ", result)
    result = re.sub(rf"(?:{eta_pattern})+\s*$", " ", result)
    result = re.sub(r"(?:\bETA\b|\beta\b)", " ", result)
    return result


def strip_claim_target_mention(text: str, target_display_name: str = "") -> str:
    if not text:
        return ""
    target_key = normalize_text(target_display_name)
    if target_key and re.search(r"[@＠]", text):
        head, tail = re.split(r"[@＠]", text, maxsplit=1)
        parts = tail.split()
        consumed = 0
        for idx in range(len(parts)):
            candidate_key = normalize_text(" ".join(parts[:idx + 1]))
            if not candidate_key:
                continue
            if candidate_key == target_key or candidate_key.startswith(target_key) or target_key.startswith(candidate_key):
                consumed = idx + 1
                if candidate_key == target_key or candidate_key.startswith(target_key):
                    break
        if consumed:
            return f"{head} {' '.join(parts[consumed:])}"
    return re.sub(r"[@＠]\s*[^\s:：,，、]{1,32}", " ", text)


def unique_claim_keyword_combination_matches(
    rows: list[sqlite3.Row],
    keyword: str,
) -> list[sqlite3.Row]:
    tokens = claim_keyword_tokens(keyword)
    if len(tokens) < 2:
        return []

    matches: list[sqlite3.Row] = []
    for row in rows:
        pickup_key = normalize_loose_order_match_text(row["pickup_text"])
        dropoff_key = normalize_loose_order_match_text(row["dropoff_text"])
        remarks_key = normalize_loose_order_match_text(row["remarks"])
        dropoff_haystack = f"{dropoff_key}{remarks_key}"
        if not pickup_key or not dropoff_haystack:
            continue
        pickup_hit = any(token in pickup_key for token in tokens)
        dropoff_hit = any(token in dropoff_haystack for token in tokens)
        if pickup_hit and dropoff_hit:
            matches.append(row)

    return unique_pickup_cluster(matches)


def unique_claim_keyword_token_matches(
    rows: list[sqlite3.Row],
    keyword: str,
) -> list[sqlite3.Row]:
    tokens = [
        token for token in claim_keyword_tokens(keyword)
        if len(token) >= 2 and not re.fullmatch(r"\d{1,4}", token)
    ]
    if not tokens:
        return []

    matches: list[sqlite3.Row] = []
    for row in rows:
        haystack = normalize_loose_order_match_text(
            " ".join(str(part or "") for part in (
                row["pickup_text"],
                row["dropoff_text"],
                row["remarks"],
            ))
        )
        if not haystack:
            continue
        if any(token in haystack for token in tokens):
            matches.append(row)

    return unique_pickup_cluster(matches)


def claim_keyword_tokens(keyword: str) -> list[str]:
    normalized = normalize_loose_order_match_text(keyword)
    raw_tokens = re.findall(r"[a-zA-Z]{2,}|\d{2,4}|[\u4e00-\u9fff]{2,6}", normalized)
    tokens: list[str] = []
    for token in raw_tokens:
        if token in tokens:
            continue
        if len(token) < 2:
            continue
        tokens.append(token)
        if re.fullmatch(r"[\u4e00-\u9fff]{3,6}", token):
            for size in range(2, min(4, len(token)) + 1):
                for start in range(0, len(token) - size + 1):
                    sub_token = token[start:start + size]
                    if sub_token not in tokens:
                        tokens.append(sub_token)
    if not tokens and len(normalized) >= 4:
        tokens.append(normalized)
    return sorted(tokens, key=len, reverse=True)


def unique_pickup_cluster(rows: list[sqlite3.Row]) -> list[sqlite3.Row]:
    clusters: dict[str, list[sqlite3.Row]] = {}
    for row in rows:
        pickup_key = normalize_loose_order_match_text(row["pickup_text"])
        if pickup_key:
            clusters.setdefault(pickup_key, []).append(row)
    if len(clusters) == 1:
        return next(iter(clusters.values()))
    return compatible_order_cluster(rows)


def compatible_order_cluster(rows: list[sqlite3.Row]) -> list[sqlite3.Row]:
    keyed_rows: list[tuple[sqlite3.Row, str, str]] = []
    for row in rows:
        pickup_key = normalize_loose_order_match_text(row["pickup_text"])
        dropoff_key = normalize_loose_order_match_text(row["dropoff_text"])
        if pickup_key:
            keyed_rows.append((row, pickup_key, dropoff_key))
    if not keyed_rows:
        return []

    anchor_row, anchor_pickup, anchor_dropoff = max(
        keyed_rows,
        key=lambda item: len(item[1]) + len(item[2]),
    )
    for _, pickup_key, dropoff_key in keyed_rows:
        if not compatible_order_text(pickup_key, anchor_pickup):
            return []
        if dropoff_key and anchor_dropoff and not compatible_order_text(dropoff_key, anchor_dropoff):
            return []
    return [row for row, _, _ in keyed_rows]


def compatible_order_text(left: str, right: str) -> bool:
    if not left or not right:
        return False
    if left == right or left in right or right in left:
        return True
    if len(left) >= 6 and len(right) >= 6 and (left[-6:] == right[-6:] or left[:6] == right[:6]):
        return True
    return token_overlap_score(left, right) >= 0.75




def parse_int(value: object) -> int | None:
    match = re.search(r"-?\d+", str(value or ""))
    return int(match.group(0)) if match else None


def parse_bool(value: object) -> bool:
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def has_cancel_change_or_reminder_cue(text: str) -> bool:
    compact = normalize_text(text)
    cues = (
        "\u53d6\u6d88",  # 取消
        "\u8981\u6539",  # 要改
        "\u6539\u6642\u9593",  # 改時間
        "\u6539\u4e0b",  # 改下
        "\u6539\u4e0a",  # 改上
        "\u66f4\u6539",  # 更改
        "\u5ef6\u5f8c",  # 延後
        "\u63d0\u65e9",  # 提早
        "\u4e0d\u7528",  # 不用
        "\u4e0d\u8981",  # 不要
        "\u64a4",  # 撤
        "\u6536\u56de",  # 收回
        "\u904e\u982d",  # 過頭
        "\u770b\u7fa4",  # 看群
        "\u770b\u4e00\u4e0b",  # 看一下
        "\u7b49\u4e00\u4e0b",  # 等一下
        "\u63d0\u9192",  # 提醒
        "\u5225\u53bb",  # 別去
        "\u5148\u5225",  # 先別
        "\u4e0d\u8981\u53bb",  # 不要去
    )
    return any(normalize_text(cue) in compact for cue in cues)


def is_non_claim_reply_text(text: str) -> bool:
    compact = normalize_text(text)
    if not compact:
        return True
    if has_cancel_change_or_reminder_cue(text):
        return True
    direct_cues = (
        "\u54ea\u5f35",  # 哪張
        "\u62cd\u7167",  # 拍照
        "\u8acb\u5979\u52a0\u5feb",  # 請她加快
        "\u8acb\u4ed6\u52a0\u5feb",  # 請他加快
        "\u4e0d\u597d\u505c",  # 不好停
        "\u8acb\u5979\u7b49",  # 請她等
        "\u8acb\u4ed6\u7b49",  # 請他等
    )
    if any(normalize_text(cue) in compact for cue in direct_cues):
        return True
    if re.search(r"[\u8def\u8857\u5df7\u865f\u5340].{0,10}\u5230\s*$", text or ""):
        return True
    cues = (
        "\u5ba2\u4e0b",  # 客下
        "\u5ba2\u4e0a",  # 客上
        "\u4e58\u5ba2\u4e0b\u8eca",  # 乘客下車
        "\u4e58\u5ba2\u4e0a\u8eca",  # 乘客上車
        "\u5ba2\u4eba\u4e0b\u8eca",  # 客人下車
        "\u5ba2\u4eba\u4e0a\u8eca",  # 客人上車
        "\u5230\u9ede",  # 到點
        "\u5df2\u5230",  # 已到
        "\u5230\u5834",  # 到場
        "\u8b1d\u6d3e",  # 謝派
        "\u8b1d\u8b1d\u6d3e\u8eca",  # 謝謝派車
        "\u611f\u8b1d\u6d3e\u8eca",  # 感謝派車
        "\u4ee3\u6536",  # 代收
        "\u8eca\u8cc7",  # 車資
        "\u8def\u908a\u4e0d\u597d\u505c",  # 路邊不好停
        "\u505c\u8eca\u5834",  # 停車場
        "\u5c01\u8857",  # 封街
        "\u5835\u4f4f",  # 堵住
        "\u4e0d\u6e96\u6642",  # 不準時
        "\u80fd\u6e96",  # 能準
        "\u5e6b\u901a\u77e5",  # 幫通知
        "\u8eca\u5361",  # 車卡
        "\u99d5\u99db\u8cc7\u8a0a",  # 駕駛資訊
        "\u7de8\u865f",  # 編號
        "\u5b58\u8d77\u4f86",  # 存起來
        "\u5df2\u7d93\u8ddf\u4f60\u8aaa",  # 已經跟你說
        "\u4f60\u5462",  # 你呢
        "\u770b\u932f\u6642\u9593",  # 看錯時間
        "\u592a\u591a\u55ae",  # 太多單
        "\u62b1\u6b49",  # 抱歉
        "\u6211\u4e0d\u662f\u5831",  # 我不是報
        "\u8acb\u4ed6\u7b49",  # 請他等
        "\u5947\u602a\u8036",  # 奇怪耶
    )
    return any(normalize_text(cue) in compact for cue in cues)


def has_foreground_ui_noise(text: str) -> bool:
    compact = normalize_text(text)
    cues = (
        "\u8f38\u5165\u60a8\u7684\u8a0a\u606f",  # 輸入您的訊息
        "\u67e5\u770b\u6700\u65b0\u8a0a\u606f",  # 查看最新訊息
    )
    return any(normalize_text(cue) in compact for cue in cues)


def is_invalid_runtime_actor_name(name: str, group_name: str = "") -> bool:
    raw = str(name or "").strip()
    key = normalize_text(raw)
    group_key = normalize_text(group_name)
    if not key:
        return True
    if raw == ":" or key in {"unknown", "null", "none"}:
        return True
    if group_key and key == group_key:
        return True
    if re.fullmatch(r"\(\d{1,4}\)", raw):
        return True
    if "\u500b\u4eba\u5716\u7247" in raw:  # 個人圖片
        return True
    if has_foreground_ui_noise(raw):
        return True
    return False


def has_dispatch_assignment_cue(text: str) -> bool:
    compact = normalize_text(text)
    return normalize_text("\u6d3e") in compact  # 派


def has_non_dispatch_followup_cue(text: str) -> bool:
    compact = normalize_text(text)
    if re.search(r"[\?\uff1f\u55ce]\s*$", text or "") and not has_dispatch_assignment_cue(text):
        return True
    if is_short_mention_followup_text(text):
        return True
    direct_cues = (
        "\u54ea\u5f35",  # 哪張
        "\u62cd\u7167",  # 拍照
        "\u8acb\u5979\u52a0\u5feb",  # 請她加快
        "\u8acb\u4ed6\u52a0\u5feb",  # 請他加快
        "\u4e0d\u597d\u505c",  # 不好停
        "\u8acb\u5979\u7b49",  # 請她等
        "\u8acb\u4ed6\u7b49",  # 請他等
    )
    if any(normalize_text(cue) in compact for cue in direct_cues):
        return True
    if re.search(r"[\u8def\u8857\u5df7\u865f\u5340].{0,10}\u5230\s*$", text or ""):
        return True
    cues = (
        "\u5ba2\u4e0b",  # 客下
        "\u5ba2\u4e0a",  # 客上
        "\u4e58\u5ba2\u4e0b\u8eca",  # 乘客下車
        "\u4e58\u5ba2\u4e0a\u8eca",  # 乘客上車
        "\u4e0b\u8eca",  # 下車
        "\u5230\u4e86",  # 到了
        "\u5df2\u5230",  # 已到
        "\u5230\u9ede",  # 到點
        "\u5230\u5834",  # 到場
        "\u8b1d\u6d3e",  # 謝派
        "\u8b1d\u8b1d\u6d3e\u8eca",  # 謝謝派車
        "\u611f\u8b1d\u6d3e\u8eca",  # 感謝派車
        "\u4ee3\u6536",  # 代收
        "\u8eca\u5361",  # 車卡
        "\u99d5\u99db\u8cc7\u8a0a",  # 駕駛資訊
        "\u7de8\u865f",  # 編號
        "\u5b58\u8d77\u4f86",  # 存起來
        "\u5df2\u7d93\u8ddf\u4f60\u8aaa",  # 已經跟你說
        "\u4f60\u5462",  # 你呢
        "\u770b\u932f\u6642\u9593",  # 看錯時間
        "\u592a\u591a\u55ae",  # 太多單
        "\u62b1\u6b49",  # 抱歉
        "\u6253\u96fb\u8a71",  # 打電話
        "\u96fb\u8a71",  # 電話
        "\u7b49\u5f85\u8cbb",  # 等待費
    )
    if any(normalize_text(cue) in compact for cue in cues):
        return True
    return re.search(r"[@＠]\S{1,32}\s*下\s*\d", text or "") is not None


def is_short_mention_followup_text(text: str) -> bool:
    content = re.sub(r"^[^:：]{1,80}[:：]\s*", "", str(text or "").strip())
    if not has_mention_marker(content):
        return False
    compact = normalize_text(content)
    followups = (
        "\u6709",  # 有
        "\u8981\u5f80\u54ea",  # 要往哪
        "\u5230\u54ea",  # 到哪
        "\u53bb\u54ea",  # 去哪
        "\u54ea\u5f35",  # 哪張
        "\u62cd\u7167",  # 拍照
    )
    return any(compact.endswith(normalize_text(cue)) for cue in followups)


def dispatch_order_type_keywords(text: str) -> list[str]:
    compact = normalize_text(text)
    keyword_pairs = (
        ("派代駕", "代駕"),
    )
    result: list[str] = []
    for cue, keyword in keyword_pairs:
        normalized_keyword = normalize_text(keyword)
        if normalize_text(cue) in compact and normalized_keyword not in result:
            result.append(normalized_keyword)
    return result
