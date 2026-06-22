import sqlite3
import sys
from pathlib import Path


sys.stdout.reconfigure(encoding="utf-8")

DB = Path("runtime_exports_from_a/robotaxi_monitor_A_20260613.db")
NEEDLES = [
    "重新路二段29號",
    "樂善二路197號",
    "淡水巧克力",
    "中央北路二段17號",
    "茄苳路130號",
    "忠孝東路四段209號",
]


def show(label, rows):
    print(f"\n## {label}")
    print("count", len(rows))
    for row in rows[:20]:
        d = dict(row)
        for key in ("raw_text", "message", "payload_json"):
            if key in d and d[key]:
                d[key] = d[key].replace("\r", " ").replace("\n", " ")[:500]
        print(d)


conn = sqlite3.connect(DB)
conn.row_factory = sqlite3.Row

for needle in NEEDLES:
    print(f"\n\n# NEEDLE {needle}")
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='system_logs'").fetchone():
        rows = conn.execute(
            """
            SELECT id, timestamp, tag, message
            FROM system_logs
            WHERE timestamp >= '2026-06-13 00:00:00'
              AND timestamp < '2026-06-14 00:00:00'
              AND message LIKE ?
            ORDER BY timestamp ASC, id ASC
            """,
            (f"%{needle}%",),
        ).fetchall()
        show("system_logs", rows)

    rows = conn.execute(
        """
        SELECT event_id, tag, group_name, sender_display_name, raw_text, received_at_ms, created_at
        FROM runtime_events
        WHERE received_at_ms >= 1781280000000
          AND received_at_ms < 1781366400000
          AND raw_text LIKE ?
        ORDER BY received_at_ms ASC
        """,
        (f"%{needle}%",),
    ).fetchall()
    show("runtime_events", rows)

    rows = conn.execute(
        """
        SELECT order_id, group_name, pickup_text, dropoff_text, state, first_seen_at_ms, last_updated_at_ms
        FROM runtime_order_states
        WHERE last_updated_at_ms >= 1781280000000
          AND last_updated_at_ms < 1781366400000
          AND (pickup_text LIKE ? OR dropoff_text LIKE ? OR remarks LIKE ?)
        ORDER BY last_updated_at_ms ASC
        """,
        (f"%{needle}%", f"%{needle}%", f"%{needle}%"),
    ).fetchall()
    show("runtime_order_states", rows)

conn.close()
