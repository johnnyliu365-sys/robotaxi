import json
import sqlite3
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

DB = "robotaxi_monitor.db"


def trim_row(row, limit=900):
    data = dict(row)
    for key, value in list(data.items()):
        if isinstance(value, str) and len(value) > limit:
            data[key] = value[:limit] + "..."
    return data


def print_rows(title, rows):
    print(title)
    print("count", len(rows))
    for row in rows:
        print(json.dumps(trim_row(row), ensure_ascii=False))


def main():
    since = sys.argv[1] if len(sys.argv) > 1 else "2026-06-18 03:00:00"
    until = sys.argv[2] if len(sys.argv) > 2 else "2026-06-18 03:10:00"
    conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=1)
    conn.row_factory = sqlite3.Row

    print(f"DB={DB}")
    print(f"range={since} .. {until}")

    system_rows = conn.execute(
        """
        SELECT id, timestamp, auth_code, device_uid, tag, message
        FROM system_logs
        WHERE timestamp >= ? AND timestamp < ?
        ORDER BY id
        """,
        (since, until),
    ).fetchall()
    key_tags = {
        "MANUAL_REPORT",
        "SHADOW_EVIDENCE",
        "ATTEMPT_RECORD",
        "REMOTE_PICKUP_RESOLVED",
        "REMOTE_DROPOFF_RESOLVED",
        "LOCAL_PICKUP_RESOLVED",
        "LOCAL_DROPOFF_RESOLVED",
        "ETA_OK",
        "ETA_FAIL",
        "NEARBY_FILTER_ETA",
        "DUPLICATE_CLASSIFICATION",
    }
    print_rows(
        "\n## system_logs key tags",
        [row for row in system_rows if row["tag"] in key_tags],
    )

    captured_rows = conn.execute(
        """
        SELECT id, auth_code, device_uid, road_name, dest_name, timestamp,
               lat, lng, dest_lat, dest_lng, distance, status
        FROM captured_orders
        WHERE timestamp >= ? AND timestamp < ?
        ORDER BY timestamp
        """,
        (since, until),
    ).fetchall()
    print_rows("\n## captured_orders", captured_rows)

    latest_states = conn.execute(
        """
        SELECT order_id, group_name, pickup_text, dropoff_text, state,
               first_seen_at_ms, last_updated_at_ms
        FROM runtime_order_states
        ORDER BY last_updated_at_ms DESC
        LIMIT 30
        """
    ).fetchall()
    print_rows("\n## latest runtime_order_states", latest_states)

    conn.close()


if __name__ == "__main__":
    main()
