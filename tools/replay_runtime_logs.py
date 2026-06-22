from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import sqlite3
import sys
from collections import Counter
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend_runtime_context.message_parser import maybe_int, parse_key_value_message
from backend_runtime_context.runtime_service import RuntimeContextService


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Replay exported system_logs JSON into a temporary Robotaxi runtime context DB."
    )
    parser.add_argument("--logs-json", required=True, help="JSON produced by Reciever /get_logs")
    parser.add_argument("--out-db", required=True, help="Temporary runtime DB output path")
    parser.add_argument("--out-json", required=True, help="Replay summary JSON output path")
    parser.add_argument("--out-md", required=True, help="Replay summary Markdown output path")
    return parser.parse_args()


def load_rows(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8-sig")
    data = json.loads(text)
    rows = data.get("data") or []
    return sorted(rows, key=lambda row: (str(row.get("timestamp") or ""), int(row.get("id") or 0)))


def count_rows(conn: sqlite3.Connection, sql: str) -> list[dict]:
    return [dict(row) for row in conn.execute(sql).fetchall()]


def md_cell(value: object, limit: int = 180) -> str:
    text = str(value or "").replace("\r", " ").replace("\n", " ")
    text = text.replace("|", "\\|")
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text


EVENT_TIME_KEYS = (
    "received_at",
    "received_at_ms",
    "reply_received_at_ms",
    "notice_received_at_ms",
)


def has_payload_event_time(payload: dict[str, str]) -> bool:
    return any(maybe_int(payload.get(key)) for key in EVENT_TIME_KEYS)


def timestamp_ms_from_row(row: dict) -> int | None:
    raw = str(row.get("timestamp") or "").strip()
    if not raw:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f"):
        try:
            dt = datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
            return int(dt.timestamp() * 1000)
        except ValueError:
            pass
    return None


def event_ms_from_payload_or_row(payload: dict[str, str], row: dict) -> int | None:
    for key in (
        "received_at",
        "received_at_ms",
        "reply_received_at_ms",
        "notice_received_at_ms",
    ):
        value = maybe_int(payload.get(key))
        if value:
            return value
    return timestamp_ms_from_row(row)


def message_with_replay_received_at(row: dict, payload: dict[str, str]) -> str:
    message = str(row.get("message") or "")
    if has_payload_event_time(payload):
        return message
    fallback_ms = timestamp_ms_from_row(row)
    if not fallback_ms:
        return message
    return f"{message}\nreceived_at={fallback_ms}"


def main() -> int:
    args = parse_args()
    logs_path = Path(args.logs_json)
    out_db = Path(args.out_db)
    out_json = Path(args.out_json)
    out_md = Path(args.out_md)
    out_db.parent.mkdir(parents=True, exist_ok=True)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    if out_db.exists():
        out_db.unlink()

    rows = load_rows(logs_path)
    service = RuntimeContextService(str(out_db))

    result_counts: Counter[str] = Counter()
    tag_counts: Counter[str] = Counter()
    max_event_ms = 0
    for row in rows:
        tag = str(row.get("tag") or "")
        tag_counts[tag] += 1
        payload = parse_key_value_message(str(row.get("message") or ""))
        row_event_ms = event_ms_from_payload_or_row(payload, row)
        if row_event_ms:
            max_event_ms = max(max_event_ms, row_event_ms)
        client = {
            "auth_code": row.get("auth_code") or "replay",
            "device_uid": row.get("device_uid") or "replay",
        }
        result = service.record_system_log(client, tag, message_with_replay_received_at(row, payload))
        if result.get("recorded"):
            result_counts[f"recorded:{result.get('event_type')}"] += 1
        else:
            result_counts[f"skipped:{result.get('reason')}"] += 1

    service.finalize_stale_pools(now_ms=(max_event_ms + 1) if max_event_ms else None)

    conn = service.repository.connect()
    try:
        order_states = count_rows(
            conn,
            """
            SELECT state, COUNT(*) AS count
            FROM runtime_order_states
            GROUP BY state
            ORDER BY count DESC
            """,
        )
        claim_states = count_rows(
            conn,
            """
            SELECT status, COUNT(*) AS count
            FROM runtime_claim_evidence
            GROUP BY status
            ORDER BY count DESC
            """,
        )
        audit_reasons = count_rows(
            conn,
            """
            SELECT previous_state, next_state, reason, COUNT(*) AS count
            FROM runtime_audit_entries
            GROUP BY previous_state, next_state, reason
            ORDER BY count DESC
            LIMIT 50
            """,
        )
        dispatch_audits = count_rows(
            conn,
            """
            SELECT previous_state, next_state, reason, COUNT(*) AS count
            FROM runtime_audit_entries
            WHERE reason LIKE 'dispatch_mention_%'
               OR reason LIKE 'runtime_claim_%'
            GROUP BY previous_state, next_state, reason
            ORDER BY count DESC
            """
        )
        assigned_samples = count_rows(
            conn,
            """
            SELECT group_name, pickup_text, dropoff_text, state, first_seen_at_ms, last_updated_at_ms
            FROM runtime_order_states
            WHERE state = 'ASSIGNED_OR_UNAVAILABLE'
            ORDER BY last_updated_at_ms DESC
            LIMIT 20
            """,
        )
        active_samples = count_rows(
            conn,
            """
            SELECT group_name, pickup_text, dropoff_text, state, first_seen_at_ms, last_updated_at_ms
            FROM runtime_order_states
            WHERE state IN ('ACTIVE', 'CLAIM_ATTEMPTED')
            ORDER BY last_updated_at_ms DESC
            LIMIT 20
            """,
        )
        pending_claim_samples = count_rows(
            conn,
            """
            SELECT group_name, driver_display_name, app_order_id, runtime_order_id,
                   claim_received_at_ms, pickup_text, dropoff_text, reply_text
            FROM runtime_claim_evidence
            WHERE status = 'PENDING'
            ORDER BY claim_received_at_ms DESC
            LIMIT 20
            """,
        )
        no_recent_dispatch_samples = count_rows(
            conn,
            """
            SELECT e.group_name, e.sender_display_name, e.received_at_ms, e.raw_text
            FROM runtime_audit_entries a
            JOIN runtime_events e ON e.event_id = a.source_event_id
            WHERE a.reason = 'dispatch_mention_no_recent_unique_claim'
            ORDER BY a.timestamp_ms DESC
            LIMIT 20
            """,
        )
    finally:
        conn.close()

    summary = {
        "logs_json": str(logs_path),
        "out_db": str(out_db),
        "rows_replayed": len(rows),
        "time_range": {
            "first": rows[0].get("timestamp") if rows else None,
            "last": rows[-1].get("timestamp") if rows else None,
        },
        "max_event_ms": max_event_ms or None,
        "tag_counts": dict(tag_counts.most_common()),
        "runtime_result_counts": dict(result_counts.most_common()),
        "order_states": order_states,
        "claim_states": claim_states,
        "dispatch_audits": dispatch_audits,
        "top_audit_reasons": audit_reasons,
        "assigned_samples": assigned_samples,
        "active_samples": active_samples,
        "pending_claim_samples": pending_claim_samples,
        "no_recent_dispatch_samples": no_recent_dispatch_samples,
    }
    out_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# Runtime Replay Summary",
        "",
        f"- Logs: `{logs_path}`",
        f"- Replay DB: `{out_db}`",
        f"- Rows replayed: {len(rows)}",
        f"- Range: `{summary['time_range']['first']}` -> `{summary['time_range']['last']}`",
        "",
        "## Order States",
        "",
        "| state | count |",
        "|---|---:|",
    ]
    for item in order_states:
        lines.append(f"| {item['state']} | {item['count']} |")
    lines.extend(["", "## Claim Evidence States", "", "| status | count |", "|---|---:|"])
    for item in claim_states:
        lines.append(f"| {item['status']} | {item['count']} |")
    lines.extend(["", "## Dispatch / Claim Audit", "", "| previous | next | reason | count |", "|---|---|---|---:|"])
    for item in dispatch_audits:
        lines.append(f"| {item['previous_state'] or ''} | {item['next_state'] or ''} | {item['reason']} | {item['count']} |")
    lines.extend(["", "## Assigned Samples", ""])
    for item in assigned_samples:
        lines.extend(
            [
                f"- `{item['group_name']}` | {item['pickup_text']} -> {item['dropoff_text']} | {item['state']}",
            ]
        )
    lines.extend(["", "## Pending Claim Samples", "", "| group | driver | pickup | dropoff | reply |", "|---|---|---|---|---|"])
    for item in pending_claim_samples:
        lines.append(
            "| "
            + " | ".join(
                [
                    md_cell(item["group_name"], 80),
                    md_cell(item["driver_display_name"], 60),
                    md_cell(item["pickup_text"], 80),
                    md_cell(item["dropoff_text"], 80),
                    md_cell(item["reply_text"], 160),
                ]
            )
            + " |"
        )
    lines.extend(["", "## No Recent Claim Dispatch Samples", "", "| group | dispatcher | notice |", "|---|---|---|"])
    for item in no_recent_dispatch_samples:
        lines.append(
            "| "
            + " | ".join(
                [
                    md_cell(item["group_name"], 80),
                    md_cell(item["sender_display_name"], 60),
                    md_cell(item["raw_text"], 220),
                ]
            )
            + " |"
        )
    lines.extend(["", "## Active Samples", ""])
    for item in active_samples:
        lines.append(f"- `{item['group_name']}` | {item['pickup_text']} -> {item['dropoff_text']} | {item['state']}")
    lines.extend(["", "## Top Audit Reasons", "", "| previous | next | reason | count |", "|---|---|---|---:|"])
    for item in audit_reasons:
        lines.append(f"| {item['previous_state'] or ''} | {item['next_state'] or ''} | {item['reason']} | {item['count']} |")
    out_md.write_text("\n".join(lines), encoding="utf-8")

    print(json.dumps({
        "rows_replayed": len(rows),
        "time_range": summary["time_range"],
        "order_states": order_states,
        "claim_states": claim_states,
        "dispatch_audits": dispatch_audits,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
