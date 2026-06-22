import sqlite3
import sys
from pathlib import Path


DB = Path("runtime_exports_from_a/robotaxi_monitor_A_20260613.db")
REPORT_IDS = [
    254214,
    255901,
    257184,
    257247,
    263996,
    265024,
    266798,
    272942,
    273700,
    274401,
    274405,
    276634,
    276640,
    276641,
    276646,
]

TAGS = {
    "SHADOW_EVIDENCE",
    "FOREGROUND_MESSAGE_EVIDENCE",
    "MANUAL_REPORT",
    "AUTO_REPORT",
    "NOTIF_DROPPED",
}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    for report_id in REPORT_IDS:
        print(f"\n### report_id={report_id}")
        rows = conn.execute(
            """
            SELECT id, timestamp, tag, message
            FROM system_logs
            WHERE id BETWEEN ? AND ?
            ORDER BY id
            """,
            (report_id - 80, report_id + 80),
        ).fetchall()
        for row in rows:
            if row["tag"] not in TAGS:
                continue
            msg = (row["message"] or "").replace("\r", " ").replace("\n", " ")
            if len(msg) > 260:
                msg = msg[:260] + "..."
            print(f"{row['id']} {row['timestamp']} {row['tag']}: {msg}")
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
