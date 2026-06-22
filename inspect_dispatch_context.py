from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path


def trim(value: object, limit: int = 180) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\r", " ").replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def parse_payload(value: str | None) -> dict:
    try:
        return json.loads(value or "{}")
    except json.JSONDecodeError:
        return {}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--diagnosis-json", required=True)
    parser.add_argument("--category", required=True)
    parser.add_argument("--index", type=int, default=1)
    parser.add_argument("--window-ms", type=int, default=5 * 60_000)
    args = parser.parse_args()

    data = json.loads(Path(args.diagnosis_json).read_text(encoding="utf-8"))
    rows = (data.get("samples_by_category") or {}).get(args.category) or []
    if not rows or args.index < 1 or args.index > len(rows):
        raise SystemExit(f"no sample category={args.category} index={args.index}")
    sample = rows[args.index - 1]
    event_id = sample["event_id"]

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    event = conn.execute("SELECT * FROM runtime_events WHERE event_id=?", (event_id,)).fetchone()
    if event is None:
        raise SystemExit(f"event not found: {event_id}")

    start_ms = int(event["received_at_ms"]) - args.window_ms
    end_ms = int(event["received_at_ms"]) + args.window_ms
    print("# target")
    print(f"category: {args.category}")
    print(f"event_id: {event_id}")
    print(f"time_ms: {event['received_at_ms']}")
    print(f"group: {event['group_name']}")
    print(f"sender: {event['sender_display_name']}")
    print(f"raw: {trim(event['raw_text'], 260)}")

    print("\n# nearby runtime_events")
    events = conn.execute(
        """
        SELECT tag, sender_display_name, raw_text, payload_json, received_at_ms
        FROM runtime_events
        WHERE group_id = ?
          AND received_at_ms BETWEEN ? AND ?
          AND tag IN (
              'SHADOW_EVIDENCE',
              'FOREGROUND_MESSAGE_EVIDENCE',
              'CLAIM_REPLY_EVIDENCE',
              'DISPATCH_MENTION_EVIDENCE'
          )
        ORDER BY received_at_ms
        """,
        (event["group_id"], start_ms, end_ms),
    ).fetchall()
    for row in events:
        payload = parse_payload(row["payload_json"])
        bits = [
            f"{row['received_at_ms']}",
            row["tag"],
            f"sender={trim(row['sender_display_name'], 50)}",
        ]
        pickup = payload.get("pickup") or payload.get("matched_pickup")
        dropoff = payload.get("dropoff") or payload.get("matched_dropoff")
        if pickup or dropoff:
            bits.append(f"pickup={trim(pickup, 60)}")
            bits.append(f"dropoff={trim(dropoff, 60)}")
        print(" | ".join(bits))
        print(f"  raw={trim(row['raw_text'], 220)}")

    print("\n# nearby runtime_order_states")
    orders = conn.execute(
        """
        SELECT order_id, state, pickup_text, dropoff_text, remarks, first_seen_at_ms, last_updated_at_ms
        FROM runtime_order_states
        WHERE group_id = ?
          AND first_seen_at_ms <= ?
          AND last_updated_at_ms >= ?
        ORDER BY first_seen_at_ms
        LIMIT 80
        """,
        (event["group_id"], end_ms, start_ms),
    ).fetchall()
    for row in orders:
        print(
            f"{row['first_seen_at_ms']}..{row['last_updated_at_ms']} "
            f"{row['state']} pickup={trim(row['pickup_text'], 70)} "
            f"dropoff={trim(row['dropoff_text'], 70)} remarks={trim(row['remarks'], 60)}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
