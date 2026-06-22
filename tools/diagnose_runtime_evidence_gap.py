from __future__ import annotations

import argparse
import json
import re
import sqlite3
from pathlib import Path


DEFAULT_TAGS = (
    "CLAIM_REPLY_EVIDENCE",
    "DISPATCH_MENTION_EVIDENCE",
    "FOREGROUND_MESSAGE_EVIDENCE",
)


def row_dict(row: sqlite3.Row) -> dict:
    return {key: row[key] for key in row.keys()}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Read-only audit for evidence logs that reached system_logs but did not "
            "reach runtime_events. This is a sidecar diagnostic tool; it does not "
            "change runtime decisions."
        )
    )
    parser.add_argument("--db", default="robotaxi_monitor.db", help="SQLite DB path")
    parser.add_argument("--since", help="system_logs timestamp lower bound, e.g. 2026-06-11 18:00:00")
    parser.add_argument("--until", help="system_logs timestamp upper bound, e.g. 2026-06-11 19:00:00")
    parser.add_argument("--limit", type=int, default=100, help="Max unmatched rows to include")
    parser.add_argument(
        "--tags",
        default=",".join(DEFAULT_TAGS),
        help="Comma-separated tags to audit",
    )
    parser.add_argument("--out-json", help="Optional JSON output path")
    parser.add_argument("--out-md", help="Optional Markdown output path")
    return parser.parse_args()


def build_time_clause(column: str, since: str | None, until: str | None) -> tuple[str, list[str]]:
    clauses = []
    params: list[str] = []
    if since:
        clauses.append(f"{column} >= ?")
        params.append(since)
    if until:
        clauses.append(f"{column} < ?")
        params.append(until)
    if not clauses:
        return "", []
    return " AND " + " AND ".join(clauses), params


def count_by_tag(conn: sqlite3.Connection, table: str, tags: list[str], since: str | None, until: str | None) -> dict[str, int]:
    timestamp_col = "timestamp" if table == "system_logs" else "created_at"
    time_clause, time_params = build_time_clause(timestamp_col, since, until)
    placeholders = ",".join("?" for _ in tags)
    rows = conn.execute(
        f"""
        SELECT tag, COUNT(*) AS count
        FROM {table}
        WHERE tag IN ({placeholders}){time_clause}
        GROUP BY tag
        ORDER BY tag
        """,
        [*tags, *time_params],
    ).fetchall()
    return {row["tag"]: int(row["count"]) for row in rows}


def normalize_message(text: str | None) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


KEY_PATTERNS = (
    ("order_id", re.compile(r"\border_id=([^;\s]+)")),
    ("attempt_id", re.compile(r"\battempt_id=([^;\s]+)")),
    ("received_at_ms", re.compile(r"\breceived_at_ms=(\d+)")),
    ("received_at", re.compile(r"\breceived_at=(\d+)")),
    ("notice_received_at_ms", re.compile(r"\bnotice_received_at_ms=(\d+)")),
    ("notice_ingest_sequence", re.compile(r"\bnotice_ingest_sequence=(\d+)")),
)


def extract_match_keys(text: str | None) -> set[tuple[str, str]]:
    value = str(text or "")
    keys: set[tuple[str, str]] = set()
    for name, pattern in KEY_PATTERNS:
        for match in pattern.finditer(value):
            keys.add((name, match.group(1)))
    return keys


def fetch_rows(
    conn: sqlite3.Connection,
    table: str,
    tags: list[str],
    since: str | None,
    until: str | None,
) -> list[dict]:
    timestamp_col = "timestamp" if table == "system_logs" else "created_at"
    text_col = "message" if table == "system_logs" else "raw_text"
    time_clause, time_params = build_time_clause(timestamp_col, since, until)
    placeholders = ",".join("?" for _ in tags)
    rows = conn.execute(
        f"""
        SELECT tag, {timestamp_col} AS row_time, {text_col} AS body
        FROM {table}
        WHERE tag IN ({placeholders}){time_clause}
        ORDER BY {timestamp_col} DESC
        """,
        [*tags, *time_params],
    ).fetchall()
    return [row_dict(row) for row in rows]


def fetch_unmatched(
    conn: sqlite3.Connection,
    tags: list[str],
    since: str | None,
    until: str | None,
    limit: int,
) -> tuple[list[dict], dict[str, int]]:
    system_rows = fetch_rows(conn, "system_logs", tags, since, until)
    runtime_rows = fetch_rows(conn, "runtime_events", tags, since, until)

    runtime_exact: set[tuple[str, str]] = set()
    runtime_keys_by_tag: dict[str, set[tuple[str, str]]] = {}
    for row in runtime_rows:
        tag = str(row.get("tag") or "")
        body = str(row.get("body") or "")
        runtime_exact.add((tag, normalize_message(body)))
        runtime_keys_by_tag.setdefault(tag, set()).update(extract_match_keys(body))

    stats = {
        "system_rows": len(system_rows),
        "runtime_rows": len(runtime_rows),
        "matched_exact": 0,
        "matched_by_key": 0,
        "unmatched_total": 0,
    }
    unmatched: list[dict] = []
    for row in system_rows:
        tag = str(row.get("tag") or "")
        body = str(row.get("body") or "")
        normalized = normalize_message(body)
        keys = extract_match_keys(body)

        if (tag, normalized) in runtime_exact:
            stats["matched_exact"] += 1
            continue

        common_keys = keys & runtime_keys_by_tag.get(tag, set())
        if common_keys:
            stats["matched_by_key"] += 1
            continue

        stats["unmatched_total"] += 1
        if len(unmatched) < limit:
            unmatched.append(
                {
                    "id": None,
                    "timestamp": row.get("row_time"),
                    "tag": tag,
                    "message": body,
                    "match_keys": sorted([f"{name}={value}" for name, value in keys]),
                }
            )
    return unmatched, stats


def fetch_strict_unmatched_count(
    conn: sqlite3.Connection,
    tags: list[str],
    since: str | None,
    until: str | None,
) -> int:
    time_clause, time_params = build_time_clause("s.timestamp", since, until)
    placeholders = ",".join("?" for _ in tags)
    row = conn.execute(
        f"""
        SELECT COUNT(*) AS count
        FROM system_logs s
        WHERE s.tag IN ({placeholders}){time_clause}
          AND NOT EXISTS (
              SELECT 1
              FROM runtime_events r
              WHERE r.tag = s.tag
                AND r.raw_text = s.message
          )
        """,
        [*tags, *time_params],
    ).fetchone()
    return int(row["count"] or 0)


def fetch_processing_errors(conn: sqlite3.Connection, since: str | None, until: str | None, limit: int) -> list[dict]:
    time_clause, time_params = build_time_clause("timestamp", since, until)
    rows = conn.execute(
        f"""
        SELECT *
        FROM system_logs
        WHERE tag = 'RUNTIME_CONTEXT_ERROR'{time_clause}
        ORDER BY timestamp DESC
        LIMIT ?
        """,
        [*time_params, limit],
    ).fetchall()
    return [row_dict(row) for row in rows]


def build_report(conn: sqlite3.Connection, args: argparse.Namespace) -> dict:
    tags = [tag.strip().upper() for tag in str(args.tags or "").split(",") if tag.strip()]
    unmatched, match_stats = fetch_unmatched(conn, tags, args.since, args.until, args.limit)
    system_counts = count_by_tag(conn, "system_logs", tags, args.since, args.until)
    runtime_counts = count_by_tag(conn, "runtime_events", tags, args.since, args.until)
    count_delta_by_tag = {
        tag: int(system_counts.get(tag, 0)) - int(runtime_counts.get(tag, 0))
        for tag in tags
    }
    unmatched_by_tag: dict[str, int] = {}
    for row in unmatched:
        tag = str(row.get("tag") or "")
        unmatched_by_tag[tag] = unmatched_by_tag.get(tag, 0) + 1
    return {
        "range": {
            "since": args.since,
            "until": args.until,
        },
        "tags": tags,
        "system_log_counts": system_counts,
        "runtime_event_counts": runtime_counts,
        "count_delta_by_tag": count_delta_by_tag,
        "strict_unmatched_count": fetch_strict_unmatched_count(conn, tags, args.since, args.until),
        "semantic_match_stats": match_stats,
        "unmatched_count_limited": len(unmatched),
        "unmatched_by_tag_limited": unmatched_by_tag,
        "semantic_unmatched_total": match_stats["unmatched_total"],
        "unmatched": unmatched,
        "runtime_processing_errors": fetch_processing_errors(conn, args.since, args.until, min(args.limit, 50)),
    }


def write_json(path: str | None, report: dict) -> None:
    if not path:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def write_markdown(path: str | None, report: dict) -> None:
    if not path:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Runtime Evidence Gap Report",
        "",
        f"- since: `{report['range']['since']}`",
        f"- until: `{report['range']['until']}`",
        "",
        "## Counts",
        "",
        "| tag | system_logs | runtime_events |",
        "| --- | ---: | ---: |",
    ]
    for tag in report["tags"]:
        lines.append(
            f"| {tag} | {report['system_log_counts'].get(tag, 0)} | {report['runtime_event_counts'].get(tag, 0)} |"
        )
    lines.extend(
        [
            "",
            "## Count Delta",
            "",
            "This is the reliable pipeline-health signal. Positive values mean system_logs has more rows than runtime_events.",
            "",
            "| tag | system_logs - runtime_events |",
            "| --- | ---: |",
        ]
    )
    for tag in report["tags"]:
        lines.append(f"| {tag} | {report['count_delta_by_tag'].get(tag, 0)} |")
    lines.extend(
        [
            "",
            "## Unmatched Samples",
            "",
            "These are body/key unmatched samples and may include format-difference false positives.",
            "",
            f"- strict unmatched count: `{report['strict_unmatched_count']}`",
            f"- semantic unmatched total: `{report['semantic_unmatched_total']}`",
            f"- matched exact: `{report['semantic_match_stats']['matched_exact']}`",
            f"- matched by key: `{report['semantic_match_stats']['matched_by_key']}`",
            f"- limited count: `{report['unmatched_count_limited']}`",
            f"- unmatched by tag limited: `{report['unmatched_by_tag_limited']}`",
            "",
        ]
    )
    for row in report["unmatched"]:
        message = str(row.get("message") or "").replace("\n", " ")[:300]
        lines.extend(
            [
                "---",
                f"- id: `{row.get('id')}`",
                f"- timestamp: `{row.get('timestamp')}`",
                f"- tag: `{row.get('tag')}`",
                f"- match_keys: `{', '.join(row.get('match_keys') or [])}`",
                f"- message: {message}",
            ]
        )
    errors = report.get("runtime_processing_errors") or []
    lines.extend(["", "## Runtime Processing Errors", ""])
    if not errors:
        lines.append("(none)")
    for row in errors:
        lines.extend(
            [
                "---",
                f"- id: `{row.get('id')}`",
                f"- timestamp: `{row.get('timestamp')}`",
                f"- message: {str(row.get('message') or '')[:300]}",
            ]
        )
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    args = parse_args()
    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    try:
        report = build_report(conn, args)
    finally:
        conn.close()

    print(json.dumps({k: report[k] for k in ("range", "system_log_counts", "runtime_event_counts", "count_delta_by_tag", "strict_unmatched_count", "semantic_match_stats", "semantic_unmatched_total", "unmatched_by_tag_limited", "unmatched_count_limited")}, ensure_ascii=False, indent=2))
    write_json(args.out_json, report)
    write_markdown(args.out_md, report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
