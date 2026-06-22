import sqlite3
import sys
from pathlib import Path


sys.stdout.reconfigure(encoding="utf-8")

conn = sqlite3.connect(Path("runtime_exports_from_a/robotaxi_monitor_A_20260613.db"))
conn.row_factory = sqlite3.Row

needles = [
    "重新路二段29號",
    "樂善二路197號",
    "淡水巧克力",
    "中央北路二段17號",
    "北投",
    "茄苳路130號",
    "忠孝東路四段209號",
]

for needle in needles:
    print(f"\n# {needle}")
    rows = conn.execute(
        """
        SELECT order_id, group_name, pickup_text, dropoff_text, remarks, state,
               first_seen_at_ms, last_updated_at_ms
        FROM runtime_order_states
        WHERE last_updated_at_ms >= 1781280000000
          AND last_updated_at_ms < 1781366400000
          AND (
              pickup_text LIKE ?
              OR dropoff_text LIKE ?
              OR COALESCE(remarks, '') LIKE ?
          )
        ORDER BY first_seen_at_ms ASC
        """,
        (f"%{needle}%", f"%{needle}%", f"%{needle}%"),
    ).fetchall()
    print("count", len(rows))
    for r in rows:
        print(dict(r))

conn.close()
