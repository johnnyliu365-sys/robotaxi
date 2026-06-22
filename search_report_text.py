import argparse
import sqlite3
import sys
from pathlib import Path


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("needle")
    parser.add_argument("--db", default=r"C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication\runtime_exports_from_a\robotaxi_monitor_A_20260613.db")
    args = parser.parse_args()
    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        "SELECT id,timestamp,tag,message FROM system_logs WHERE message LIKE ? ORDER BY id LIMIT 80",
        (f"%{args.needle}%",),
    ).fetchall()
    print("count", len(rows))
    for row in rows:
        print("\n---", row["id"], row["timestamp"], row["tag"])
        print((row["message"] or "").replace("\r", "")[:1600])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
