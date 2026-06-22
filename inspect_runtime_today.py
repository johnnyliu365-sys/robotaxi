import sqlite3
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

DB = "robotaxi_monitor.db"
SQLITE_SINCE = "2026-06-17 16:00:00"
SQLITE_UNTIL = "2026-06-18 16:00:00"
MS_SINCE = 1781712000000
MS_UNTIL = 1781798400000


def rows(conn, sql, params=()):
    return [dict(r) for r in conn.execute(sql, params).fetchall()]


def print_table(title, items):
    print(f"\n## {title}")
    if not items:
        print("(none)")
        return
    for item in items:
        print(item)


def main():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    print(f"DB={DB}")
    print(f"sqlite_utc={SQLITE_SINCE} .. {SQLITE_UNTIL}")
    print(f"ms={MS_SINCE} .. {MS_UNTIL}")

    print_table(
        "latest clocks",
        [
            {
                "system_logs_max": conn.execute("SELECT MAX(timestamp) FROM system_logs").fetchone()[0],
                "runtime_events_max": conn.execute("SELECT MAX(received_at_ms) FROM runtime_events").fetchone()[0],
                "runtime_orders_max": conn.execute("SELECT MAX(last_updated_at_ms) FROM runtime_order_states").fetchone()[0],
            }
        ],
    )
    print_table(
        "system tag counts",
        rows(
            conn,
            """
            SELECT tag, COUNT(*) AS count
            FROM system_logs
            WHERE timestamp >= ? AND timestamp < ?
            GROUP BY tag
            ORDER BY count DESC
            LIMIT 50
            """,
            (SQLITE_SINCE, SQLITE_UNTIL),
        ),
    )
    print_table(
        "runtime event tag counts",
        rows(
            conn,
            """
            SELECT tag, COUNT(*) AS count
            FROM runtime_events
            WHERE received_at_ms >= ? AND received_at_ms < ?
            GROUP BY tag
            ORDER BY count DESC
            LIMIT 50
            """,
            (MS_SINCE, MS_UNTIL),
        ),
    )
    print_table(
        "runtime order states",
        rows(
            conn,
            """
            SELECT state, COUNT(*) AS count
            FROM runtime_order_states
            WHERE last_updated_at_ms >= ? AND last_updated_at_ms < ?
            GROUP BY state
            ORDER BY count DESC
            """,
            (MS_SINCE, MS_UNTIL),
        ),
    )
    print_table(
        "audit reasons",
        rows(
            conn,
            """
            SELECT reason, COUNT(*) AS count
            FROM runtime_audit_entries
            WHERE timestamp_ms >= ? AND timestamp_ms < ?
            GROUP BY reason
            ORDER BY count DESC
            LIMIT 80
            """,
            (MS_SINCE, MS_UNTIL),
        ),
    )
    print_table(
        "claim status",
        rows(
            conn,
            """
            SELECT status, match_status, COUNT(*) AS count
            FROM runtime_claim_evidence
            WHERE claim_received_at_ms >= ? AND claim_received_at_ms < ?
            GROUP BY status, match_status
            ORDER BY count DESC
            """,
            (MS_SINCE, MS_UNTIL),
        ),
    )
    print_table(
        "assigned latest",
        rows(
            conn,
            """
            SELECT order_id, group_name, pickup_text, dropoff_text, state, first_seen_at_ms, last_updated_at_ms
            FROM runtime_order_states
            WHERE state IN ('ASSIGNED_OR_UNAVAILABLE', 'IN_TRIP_CHECK', 'DISAPPEARED')
              AND last_updated_at_ms >= ? AND last_updated_at_ms < ?
            ORDER BY last_updated_at_ms DESC
            LIMIT 50
            """,
            (MS_SINCE, MS_UNTIL),
        ),
    )
    conn.close()


if __name__ == "__main__":
    main()
