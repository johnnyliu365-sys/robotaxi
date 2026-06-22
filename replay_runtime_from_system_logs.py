from __future__ import annotations

import argparse
import datetime as dt
import json
import sqlite3
import sys
from pathlib import Path

from backend_runtime_context.message_parser import maybe_int, parse_key_value_message
from backend_runtime_context.runtime_service import RuntimeContextService


RUNTIME_TAGS = (
    "SHADOW_EVIDENCE",
    "CONSOLIDATED_DUPLICATE",
    "DUPLICATE_CLASSIFICATION",
    "COMPETITION_AUDIT",
    "CLAIM_REPLY_EVIDENCE",
    "DISPATCH_MENTION_EVIDENCE",
    "FOREGROUND_MESSAGE_EVIDENCE",
    "ATTEMPT_RECORD",
    "NOTIF_DROPPED",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Replay system_logs into a fresh runtime DB using the current "
            "backend_runtime_context code. Read-only for the source DB."
        )
    )
    parser.add_argument("--db", default="robotaxi_monitor.db", help="Source SQLite DB path")
    parser.add_argument("--since", required=True, help="UTC system_logs.timestamp lower bound")
    parser.add_argument("--until", required=True, help="UTC system_logs.timestamp upper bound")
    parser.add_argument(
        "--replay-db",
        default="runtime_exports/runtime_replay.db",
        help="Output replay SQLite DB. Existing file is deleted unless --keep-existing is set.",
    )
    parser.add_argument("--keep-existing", action="store_true", help="Append to existing replay DB")
    parser.add_argument("--limit", type=int, default=0, help="Optional max source rows to replay")
    parser.add_argument("--out-json", default="", help="Optional JSON summary output path")
    parser.add_argument("--out-md", default="", help="Optional Markdown summary output path")
    return parser.parse_args()


def table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {str(row[1]) for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def fetch_source_rows(conn: sqlite3.Connection, since: str, until: str, limit: int) -> list[sqlite3.Row]:
    cols = table_columns(conn, "system_logs")
    select_cols = ["id", "timestamp", "tag", "message"]
    for optional in ("auth_code", "device_uid"):
        if optional in cols:
            select_cols.append(optional)
    placeholders = ",".join("?" for _ in RUNTIME_TAGS)
    limit_sql = " LIMIT ?" if limit and limit > 0 else ""
    params: list[object] = [*RUNTIME_TAGS, since, until]
    if limit and limit > 0:
        params.append(limit)
    return conn.execute(
        f"""
        SELECT {", ".join(select_cols)}
        FROM system_logs
        WHERE tag IN ({placeholders})
          AND timestamp >= ?
          AND timestamp < ?
        ORDER BY timestamp ASC, id ASC
        {limit_sql}
        """,
        params,
    ).fetchall()


def utc_text_to_ms(value: object) -> int:
    text = str(value or "").strip()
    if not text:
        return 0
    try:
        parsed = dt.datetime.fromisoformat(text.replace(" ", "T"))
    except ValueError:
        return 0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return int(parsed.timestamp() * 1000)


def source_event_ms(row: sqlite3.Row) -> int:
    payload = parse_key_value_message(str(row["message"] or ""))
    return (
        maybe_int(payload.get("received_at"))
        or maybe_int(payload.get("received_at_ms"))
        or maybe_int(payload.get("reply_received_at_ms"))
        or maybe_int(payload.get("notice_received_at_ms"))
        or utc_text_to_ms(row["timestamp"])
    )


def sorted_for_replay(rows: list[sqlite3.Row]) -> list[sqlite3.Row]:
    return sorted(
        rows,
        key=lambda row: (
            source_event_ms(row),
            0 if str(row["tag"] or "").upper() in {"SHADOW_EVIDENCE", "FOREGROUND_MESSAGE_EVIDENCE"} else 1,
            int(row["id"] or 0),
        ),
    )


def count_by(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict]:
    conn.row_factory = sqlite3.Row
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def build_summary(replay_db: str) -> dict:
    conn = sqlite3.connect(replay_db)
    conn.row_factory = sqlite3.Row
    try:
        return {
            "runtime_events_by_tag": count_by(
                conn,
                """
                SELECT tag, COUNT(*) AS count
                FROM runtime_events
                GROUP BY tag
                ORDER BY count DESC, tag
                """,
            ),
            "order_state_counts": count_by(
                conn,
                """
                SELECT state, COUNT(*) AS count
                FROM runtime_order_states
                GROUP BY state
                ORDER BY count DESC, state
                """,
            ),
            "audit_reason_counts": count_by(
                conn,
                """
                SELECT reason, COUNT(*) AS count
                FROM runtime_audit_entries
                GROUP BY reason
                ORDER BY count DESC, reason
                LIMIT 80
                """,
            ),
            "claim_status_counts": count_by(
                conn,
                """
                SELECT status, match_status, COUNT(*) AS count
                FROM runtime_claim_evidence
                GROUP BY status, match_status
                ORDER BY count DESC, status, match_status
                """,
            ),
            "assigned_orders": count_by(
                conn,
                """
                SELECT order_id, group_name, pickup_text, dropoff_text, state,
                       first_seen_at_ms, last_updated_at_ms
                FROM runtime_order_states
                WHERE state IN ('ASSIGNED_OR_UNAVAILABLE', 'IN_TRIP_CHECK')
                ORDER BY last_updated_at_ms DESC
                LIMIT 100
                """,
            ),
        }
    finally:
        conn.close()


def write_json(path: str, payload: dict) -> None:
    if not path:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_markdown(path: str, payload: dict) -> None:
    if not path:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines: list[str] = [
        "# Runtime Replay Summary",
        "",
        f"- source_db: `{payload['source_db']}`",
        f"- replay_db: `{payload['replay_db']}`",
        f"- since_utc: `{payload['range']['since']}`",
        f"- until_utc: `{payload['range']['until']}`",
        f"- source_rows: `{payload['source_rows']}`",
        f"- recorded_rows: `{payload['recorded_rows']}`",
        f"- processing_errors: `{len(payload['processing_errors'])}`",
        "",
    ]

    def table(title: str, rows: list[dict], columns: list[str]) -> None:
        lines.extend([f"## {title}", ""])
        if not rows:
            lines.extend(["(none)", ""])
            return
        lines.append("| " + " | ".join(columns) + " |")
        lines.append("| " + " | ".join("---" for _ in columns) + " |")
        for row in rows:
            values = [str(row.get(col) if row.get(col) is not None else "") for col in columns]
            values = [value.replace("\n", " ")[:180] for value in values]
            lines.append("| " + " | ".join(values) + " |")
        lines.append("")

    summary = payload["summary"]
    table("Runtime Events By Tag", summary["runtime_events_by_tag"], ["tag", "count"])
    table("Order State Counts", summary["order_state_counts"], ["state", "count"])
    table("Audit Reason Counts", summary["audit_reason_counts"], ["reason", "count"])
    table("Claim Status Counts", summary["claim_status_counts"], ["status", "match_status", "count"])
    table(
        "Assigned / In Trip Orders",
        summary["assigned_orders"],
        ["group_name", "pickup_text", "dropoff_text", "state", "last_updated_at_ms", "order_id"],
    )
    if payload["processing_errors"]:
        table(
            "Processing Errors",
            payload["processing_errors"][:50],
            ["source_id", "timestamp", "tag", "error"],
        )
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    args = parse_args()
    source_db = str(Path(args.db))
    replay_db = str(Path(args.replay_db))
    replay_path = Path(replay_db)
    replay_path.parent.mkdir(parents=True, exist_ok=True)
    if replay_path.exists() and not args.keep_existing:
        replay_path.unlink()

    source = sqlite3.connect(source_db)
    source.row_factory = sqlite3.Row
    try:
        rows = sorted_for_replay(fetch_source_rows(source, args.since, args.until, args.limit))
    finally:
        source.close()

    service = RuntimeContextService(replay_db)
    service.ensure_schema()
    recorded = 0
    errors: list[dict] = []
    for row in rows:
        client = {
            "auth_code": str(row["auth_code"] if "auth_code" in row.keys() else "REPLAY"),
            "device_uid": str(row["device_uid"] if "device_uid" in row.keys() else "REPLAY_DEVICE"),
        }
        try:
            result = service.record_system_log(client, str(row["tag"] or ""), str(row["message"] or ""))
            if result.get("recorded"):
                recorded += 1
            if result.get("processing_error"):
                errors.append(
                    {
                        "source_id": row["id"],
                        "timestamp": row["timestamp"],
                        "tag": row["tag"],
                        "error": result.get("processing_error"),
                    }
                )
        except Exception as exc:
            errors.append(
                {
                    "source_id": row["id"],
                    "timestamp": row["timestamp"],
                    "tag": row["tag"],
                    "error": repr(exc),
                }
            )

    payload = {
        "source_db": source_db,
        "replay_db": replay_db,
        "range": {"since": args.since, "until": args.until},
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
