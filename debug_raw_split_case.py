from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile

from backend_runtime_context.runtime_service import RuntimeContextService
from backend_runtime_context.tests.test_runtime_context import (
    claim_reply_message,
    dispatch_mention_message,
    shadow_message,
)


def emit(label: str, value) -> None:
    print(label)
    print(json.dumps(value, ensure_ascii=False, indent=2))


def fetch_all(conn: sqlite3.Connection, sql: str, params=()):
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    with tempfile.TemporaryDirectory() as tmp:
        db_path = os.path.join(tmp, "runtime.db")
        service = RuntimeContextService(db_path)
        client = {"auth_code": "TEST999", "device_uid": "device1"}
        group = "【主】MG&MD 🈲聊"
        raw = (
            "G 2010土城青隆街226號⬇️ 敦化南路一段219 "
            "G 泰山貴子路67巷27號 "
            "G 汐止長興街二段4巷12弄4號 ⬇️西門 "
            "D 青島東路7號⬇️新店 "
            "D中和區景新街230號⬇️大安"
        )

        emit(
            "shadow_result",
            service.record_system_log(
                client,
                "SHADOW_EVIDENCE",
                shadow_message(
                    1_000,
                    "mgmd-integrated",
                    "青島東路7號",
                    "新店",
                    1,
                    raw,
                    group=group,
                    dispatcher="ㄉㄉ",
                ),
            ),
        )
        emit(
            "claim_result",
            service.record_system_log(
                client,
                "CLAIM_REPLY_EVIDENCE",
                claim_reply_message(
                    2_000,
                    group,
                    "Wen Yi 🌓",
                    "Wen Yi 🌓 : @ㄉㄉ 泰山20導15",
                    "",
                    "",
                    "",
                    match_status="MULTIPLE_RECENT_ORDERS",
                ),
            ),
        )
        emit(
            "dispatch_result",
            service.record_system_log(
                client,
                "DISPATCH_MENTION_EVIDENCE",
                dispatch_mention_message(
                    3_000,
                    group,
                    "ㄉㄉ",
                    "ㄉㄉ : @Wen Yi 🌓",
                ),
            ),
        )

        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        try:
            emit(
                "orders",
                fetch_all(
                    conn,
                    """
                    SELECT order_id, pickup_text, dropoff_text, state, first_seen_at_ms, last_updated_at_ms
                    FROM runtime_order_states
                    ORDER BY pickup_text
                    """,
                ),
            )
            emit(
                "claims",
                fetch_all(
                    conn,
                    """
                    SELECT group_id, group_name, driver_display_name, reply_text, app_order_id, runtime_order_id,
                           match_status, status, consumed_by_event_id
                    FROM runtime_claim_evidence
                    """,
                ),
            )
            emit(
                "events",
                fetch_all(
                    conn,
                    """
                    SELECT tag, group_id, group_name, sender_display_name, raw_text, received_at_ms
                    FROM runtime_events
                    ORDER BY received_at_ms, tag
                    """,
                ),
            )
            emit(
                "audits",
                fetch_all(
                    conn,
                    """
                    SELECT order_id, previous_state, next_state, reason, confidence, timestamp_ms
                    FROM runtime_audit_entries
                    ORDER BY id
                    """,
                ),
            )
        finally:
            conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
