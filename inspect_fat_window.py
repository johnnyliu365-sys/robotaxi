import argparse
import sqlite3
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def short(text, limit=1200):
    text = str(text or "")
    return text if len(text) <= limit else text[:limit] + "...<truncated>"


def print_rows(title, rows, limit=None):
    print(f"\n## {title}")
    count = 0
    for row in rows:
        count += 1
        if limit is not None and count > limit:
            break
        data = dict(row)
        if "message" in data:
            data["message"] = short(data["message"])
        print(data)
    print(f"count={count if limit is None else min(count, limit)}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="robotaxi_monitor.db")
    parser.add_argument("--since", required=True)
    parser.add_argument("--until", required=True)
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    captured_cols = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(captured_orders)").fetchall()
    }

    print(f"DB={args.db}")
    print(f"range={args.since} .. {args.until}")

    patterns = [
        "%報修%",
        "%手動%",
        "%manual%",
        "%FAILED%",
        "%failed%",
        "%解析結果%",
        "%原文%",
    ]
    for pattern in patterns:
        rows = conn.execute(
            """
            SELECT id, timestamp, tag, message
            FROM system_logs
            WHERE timestamp BETWEEN ? AND ?
              AND (tag LIKE ? OR message LIKE ?)
            ORDER BY id
            """,
            (args.since, args.until, pattern, pattern),
        ).fetchall()
        print_rows(f"system_logs pattern {pattern}", rows, limit=40)

    raw_select = ", raw_text" if "raw_text" in captured_cols else ""
    rows = conn.execute(
        f"""
        SELECT id, auth_code, device_uid, timestamp, road_name, dest_name,
               lat, lng, dest_lat, dest_lng, distance, status{raw_select}
        FROM captured_orders
        WHERE timestamp BETWEEN ? AND ?
        ORDER BY timestamp, id
        """,
        (args.since, args.until),
    ).fetchall()
    print_rows("captured_orders", rows)

    rows = conn.execute(
        """
        SELECT id, timestamp, tag, message
        FROM system_logs
        WHERE timestamp BETWEEN ? AND ?
          AND tag IN (
              'REMOTE_PICKUP_RESOLVED',
              'REMOTE_DROPOFF_RESOLVED',
              'LOCAL_PICKUP_RESOLVED',
              'LOCAL_DROPOFF_RESOLVED',
              'ETA_OK',
              'NEARBY_FILTER_ETA'
          )
        ORDER BY id
        """,
        (args.since, args.until),
    ).fetchall()
    print_rows("coordinate and eta logs", rows, limit=120)

    conn.close()


if __name__ == "__main__":
    main()
