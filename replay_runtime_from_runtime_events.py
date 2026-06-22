from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

from backend_runtime_context.runtime_service import RuntimeContextService
from replay_runtime_from_system_logs import build_summary, write_json, write_markdown


RUNTIME_TAG_PRIORITY = {
    "SHADOW_EVIDENCE": 0,
    "FOREGROUND_MESSAGE_EVIDENCE": 0,
    "DUPLICATE_CLASSIFICATION": 1,
    "CONSOLIDATED_DUPLICATE": 1,
    "ATTEMPT_RECORD": 2,
    "CLAIM_REPLY_EVIDENCE": 3,
    "DISPATCH_MENTION_EVIDENCE": 4,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Replay an existing runtime_events table into a fresh runtime DB."
    )
    parser.add_argument("--db", required=True, help="Source SQLite DB containing runtime_events")
    parser.add_argument("--replay-db", required=True, help="Fresh replay output DB")
    parser.add_argument("--out-json", default="", help="Optional JSON summary output path")
    parser.add_argument("--out-md", default="", help="Optional Markdown summary output path")
    parser.add_argument("--limit", type=int, default=0, help="Optional max runtime_events rows")
    parser.add_argument("--since-ms", type=int, default=0, help="Inclusive received_at_ms lower bound")
    parser.add_argument("--until-ms", type=int, default=0, help="Exclusive received_at_ms upper bound")
    parser.add_argument(
        "--tags",
        default="",
        help="Optional comma-separated tag allowlist, e.g. SHADOW_EVIDENCE,CLAIM_REPLY_EVIDENCE",
    )
    return parser.parse_args()


def fetch_rows(
    conn: sqlite3.Connection,
    limit: int,
    since_ms: int = 0,
    until_ms: int = 0,
    tags: list[str] | None = None,
) -> list[sqlite3.Row]:
    limit_sql = " LIMIT ?" if limit and limit > 0 else ""
    params: list[object] = []
    where_sql = ""
    if since_ms:
        where_sql += " AND received_at_ms >= ?"
        params.append(since_ms)
    if until_ms:
        where_sql += " AND received_at_ms < ?"
        params.append(until_ms)
    if tags:
        placeholders = ",".join("?" for _ in tags)
        where_sql += f" AND tag IN ({placeholders})"
        params.extend(tags)
    if limit and limit > 0:
        params.append(limit)
    rows = conn.execute(
        f"""
        SELECT event_id, tenant_id, board_id, group_name, sender_display_name,
               raw_text, received_at_ms, source_quality, tag, payload_json, created_at
        FROM runtime_events
        WHERE 1=1
          {where_sql}
        ORDER BY received_at_ms ASC, created_at ASC
        {limit_sql}
        """,
        params,
    ).fetchall()
    return sorted(
        rows,
        key=lambda row: (
            int(row["received_at_ms"] or 0),
            RUNTIME_TAG_PRIORITY.get(str(row["tag"] or ""), 9),
            str(row["event_id"] or ""),
        ),
    )


def runtime_event_to_system_log_message(row: sqlite3.Row) -> str:
    tag = str(row["tag"] or "")
    raw_text = str(row["raw_text"] or "")
    try:
        payload = json.loads(str(row["payload_json"] or "{}"))
    except json.JSONDecodeError:
        payload = {}
    if tag == "SHADOW_EVIDENCE" and payload:
        return "\n".join(
            [
                "ShadowEvidence",
                f"ingest_sequence={payload.get('ingest_sequence', '')}",
                f"order_id={payload.get('order_id', '')}",
                f"received_at={payload.get('received_at') or row['received_at_ms'] or ''}",
                f"group={payload.get('group') or row['group_name'] or ''}",
                f"dispatcher={payload.get('dispatcher') or row['sender_display_name'] or ''}",
                f"notification_key={payload.get('notification_key', '')}",
                f"source_quality={payload.get('source_quality') or row['source_quality'] or ''}",
                f"selected_raw={payload.get('selected_raw') or raw_text}",
                f"pickup={payload.get('pickup', '')}",
                f"dropoff={payload.get('dropoff', '')}",
                f"time={payload.get('time', '')}",
                f"remarks={payload.get('remarks', '')}",
                f"final_decision={payload.get('final_decision', 'AUTO_CANDIDATE')}",
            ]
        )
    return raw_text


def main() -> int:
    args = parse_args()
    source_db = str(Path(args.db))
    replay_db = str(Path(args.replay_db))
    replay_path = Path(replay_db)
    replay_path.parent.mkdir(parents=True, exist_ok=True)
    if replay_path.exists():
        replay_path.unlink()

    source = sqlite3.connect(source_db)
    source.row_factory = sqlite3.Row
    try:
        tag_filter = [item.strip() for item in args.tags.split(",") if item.strip()]
        rows = fetch_rows(source, args.limit, args.since_ms, args.until_ms, tag_filter)
    finally:
        source.close()

    service = RuntimeContextService(replay_db)
    service.ensure_schema()
    recorded = 0
    errors: list[dict] = []
    for row in rows:
        client = {
            "auth_code": str(row["tenant_id"] or "REPLAY"),
            "device_uid": "REPLAY_DEVICE",
        }
        try:
            result = service.record_system_log(
                client,
                str(row["tag"] or ""),
                runtime_event_to_system_log_message(row),
            )
            if result.get("recorded"):
                recorded += 1
            if result.get("processing_error"):
                errors.append(
                    {
                        "source_id": row["event_id"],
                        "timestamp": row["received_at_ms"],
                        "tag": row["tag"],
                        "error": result.get("processing_error"),
                    }
                )
        except Exception as exc:
            errors.append(
                {
                    "source_id": row["event_id"],
                    "timestamp": row["received_at_ms"],
                    "tag": row["tag"],
                    "error": repr(exc),
                }
            )

    payload = {
        "source_db": source_db,
        "replay_db": replay_db,
        "range": {
            "since": str(args.since_ms or "runtime_events:min"),
            "until": str(args.until_ms or "runtime_events:max"),
            "since_ms": args.since_ms,
            "until_ms": args.until_ms,
            "tags": tag_filter,
        },
        "source_rows": len(rows),
        "recorded_rows": recorded,
        "processing_errors": errors,
        "summary": build_summary(replay_db),
    }
    write_json(args.out_json, payload)
    write_markdown(args.out_md, payload)
    print(
        json.dumps(
            {
                "source_rows": payload["source_rows"],
                "recorded_rows": payload["recorded_rows"],
                "processing_errors": len(errors),
                "order_state_counts": payload["summary"]["order_state_counts"],
                "claim_status_counts": payload["summary"]["claim_status_counts"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
