from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path


ASSIGNED_REASONS = (
    "dispatch_mention_correlated_to_unique_claim",
    "dispatch_mention_type_keyword_without_claim",
    "dispatch_mention_unique_recent_order_without_claim",
)


def row_dict(row: sqlite3.Row) -> dict:
    return {key: row[key] for key in row.keys()}


def app_order_ids_for_sources(conn: sqlite3.Connection, source_event_ids_json: str | None) -> list[str]:
    try:
        source_event_ids = json.loads(source_event_ids_json or "[]")
    except (TypeError, json.JSONDecodeError):
        return []
    if not source_event_ids:
        return []
    placeholders = ",".join("?" for _ in source_event_ids)
    rows = conn.execute(
        f"SELECT payload_json FROM runtime_events WHERE event_id IN ({placeholders})",
        tuple(source_event_ids),
    ).fetchall()
    app_order_ids: list[str] = []
    for row in rows:
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            continue
        app_order_id = str(payload.get("order_id") or "").strip()
        if app_order_id and app_order_id not in app_order_ids:
            app_order_ids.append(app_order_id)
    return app_order_ids


def print_counts(conn: sqlite3.Connection) -> None:
    print("=== runtime_order_states by state ===")
    for row in conn.execute(
        """
        SELECT state, COUNT(*) AS count
        FROM runtime_order_states
        GROUP BY state
        ORDER BY count DESC, state
        """
    ):
        print(f"{row['count']:>6}  {row['state']}")

    print("\n=== latest audit reason counts for removed states ===")
    for row in conn.execute(
        """
        SELECT s.state, latest.reason, COUNT(*) AS count
        FROM runtime_order_states s
        JOIN (
            SELECT a.order_id, a.reason
            FROM runtime_audit_entries a
            JOIN (
                SELECT order_id, MAX(id) AS max_id
                FROM runtime_audit_entries
                GROUP BY order_id
            ) m ON m.order_id = a.order_id AND m.max_id = a.id
        ) latest ON latest.order_id = s.order_id
        WHERE s.state IN ('ASSIGNED_OR_UNAVAILABLE', 'DISAPPEARED', 'EXPIRED')
        GROUP BY s.state, latest.reason
        ORDER BY s.state, count DESC, latest.reason
        """
    ):
        print(f"{row['count']:>6}  {row['state']}  {row['reason']}")


def print_assigned(conn: sqlite3.Connection, limit: int) -> None:
    print("\n=== ASSIGNED_OR_UNAVAILABLE candidates ===")
    rows = conn.execute(
        """
        SELECT
            s.*,
            latest.reason AS state_reason,
            latest.confidence,
            latest.timestamp_ms AS audit_timestamp_ms
        FROM runtime_order_states s
        JOIN (
            SELECT a.order_id, a.reason, a.confidence, a.timestamp_ms
            FROM runtime_audit_entries a
            JOIN (
                SELECT order_id, MAX(id) AS max_id
                FROM runtime_audit_entries
                GROUP BY order_id
            ) m ON m.order_id = a.order_id AND m.max_id = a.id
        ) latest ON latest.order_id = s.order_id
        WHERE s.state = 'ASSIGNED_OR_UNAVAILABLE'
        ORDER BY s.last_updated_at_ms DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    if not rows:
        print("(none)")
        return
    for row in rows:
        app_ids = app_order_ids_for_sources(conn, row["source_event_ids_json"])
        print("---")
        print(f"time_ms: {row['last_updated_at_ms']}  audit_ms: {row['audit_timestamp_ms']}")
        print(f"reason: {row['state_reason']}  confidence: {row['confidence']}")
        print(f"group: {row['group_name']}")
        print(f"pickup: {row['pickup_text']}")
        print(f"dropoff: {row['dropoff_text'] or ''}")
        print(f"runtime_order_id: {row['order_id']}")
        print(f"app_order_ids: {', '.join(app_ids)}")


def print_search(conn: sqlite3.Connection, terms: list[str]) -> None:
    if not terms:
        return
    print("\n=== search orders ===")
    clauses = []
    params: list[str] = []
    for term in terms:
        pattern = f"%{term}%"
        clauses.append("(s.pickup_text LIKE ? OR s.dropoff_text LIKE ? OR s.remarks LIKE ? OR s.order_id LIKE ?)")
        params.extend([pattern, pattern, pattern, pattern])
    query = f"""
        SELECT
            s.*,
            latest.reason AS state_reason,
            latest.confidence,
            latest.timestamp_ms AS audit_timestamp_ms
        FROM runtime_order_states s
        LEFT JOIN (
            SELECT a.order_id, a.reason, a.confidence, a.timestamp_ms
            FROM runtime_audit_entries a
            JOIN (
                SELECT order_id, MAX(id) AS max_id
                FROM runtime_audit_entries
                GROUP BY order_id
            ) m ON m.order_id = a.order_id AND m.max_id = a.id
        ) latest ON latest.order_id = s.order_id
        WHERE {" OR ".join(clauses)}
        ORDER BY s.last_updated_at_ms DESC
        LIMIT 80
    """
    rows = conn.execute(query, params).fetchall()
    if not rows:
        print("(none)")
        return
    for row in rows:
        app_ids = app_order_ids_for_sources(conn, row["source_event_ids_json"])
        print("---")
        print(f"state: {row['state']}  reason: {row['state_reason']}  confidence: {row['confidence']}")
        print(f"time_ms: {row['last_updated_at_ms']}  audit_ms: {row['audit_timestamp_ms']}")
        print(f"group: {row['group_name']}")
        print(f"pickup: {row['pickup_text']}")
        print(f"dropoff: {row['dropoff_text'] or ''}")
        print(f"runtime_order_id: {row['order_id']}")
        print(f"app_order_ids: {', '.join(app_ids)}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Report Robotaxi runtime removal states.")
    parser.add_argument("--db", default="robotaxi_monitor.db")
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--search", nargs="*", default=[])
    args = parser.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        raise SystemExit(f"DB not found: {db_path}")

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        print(f"DB: {db_path.resolve()}")
        print_counts(conn)
        print_assigned(conn, max(1, args.limit))
        print_search(conn, args.search)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
