import sqlite3
import sys
from pathlib import Path


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    db = Path(r"C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication\runtime_exports_from_a\robotaxi_monitor_A_20260613.db")
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    print("runtime_events columns")
    for row in conn.execute("PRAGMA table_info(runtime_events)"):
        print(tuple(row))
    print("\ndispatch samples")
    for row in conn.execute(
        "SELECT * FROM runtime_events WHERE tag = ? ORDER BY received_at_ms LIMIT 5",
        ("DISPATCH_MENTION_EVIDENCE",),
    ):
        print(dict(row))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
