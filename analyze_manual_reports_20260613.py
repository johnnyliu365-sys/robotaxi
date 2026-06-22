import argparse
import json
import sqlite3
from pathlib import Path


TAGS_OF_INTEREST = (
    "SHADOW_EVIDENCE",
    "NOTIF_DROPPED",
    "NOTIF_SUPPRESSED",
    "ATTEMPT_RECORD",
    "CLAIM_REPLY_EVIDENCE",
    "DISPATCH_MENTION_EVIDENCE",
    "FOREGROUND_MESSAGE_EVIDENCE",
    "INGEST_UPDATE_TIMING",
)


def row_dict(row):
    return {k: row[k] for k in row.keys()}


def table_exists(conn, table):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone() is not None


def columns(conn, table):
    return [r[1] for r in conn.execute(f"PRAGMA table_info({table})")]


def fetch_report_like_rows(conn, since, until):
    rows = []
    if table_exists(conn, "system_logs"):
        rows.extend(
            row_dict(r) | {"source_table": "system_logs"}
            for r in conn.execute(
                """
                SELECT id, timestamp, tag, message
                FROM system_logs
                WHERE timestamp >= ? AND timestamp < ?
                  AND (
                    message LIKE '%使用者手動報修%'
                    OR message LIKE '%手動報修%'
                    OR message LIKE '%報修種類%'
                    OR message LIKE '%報修%'
                    OR message LIKE '%manual%'
                    OR tag LIKE '%MANUAL%'
                    OR tag LIKE '%REPORT%'
                    OR tag LIKE '%FAILED%'
                  )
                ORDER BY timestamp ASC, id ASC
                """,
                (since, until),
            )
        )

    for table in ("failed_orders", "manual_reports", "reports", "failed_reports"):
        if not table_exists(conn, table):
            continue
        cols = columns(conn, table)
        timestamp_col = next((c for c in ("timestamp", "created_at", "time", "reported_at") if c in cols), None)
        select_cols = ", ".join(cols)
        if timestamp_col:
            sql = f"SELECT {select_cols} FROM {table} WHERE {timestamp_col} >= ? AND {timestamp_col} < ?"
            params = (since, until)
        else:
            sql = f"SELECT {select_cols} FROM {table}"
            params = ()
        for r in conn.execute(sql, params):
            rows.append(row_dict(r) | {"source_table": table})
    return rows


def fetch_nearby_system_logs(conn, timestamp, limit=40):
    if not table_exists(conn, "system_logs") or not timestamp:
        return []
    day = timestamp[:10]
    rows = conn.execute(
        f"""
        SELECT id, timestamp, tag, message
        FROM system_logs
        WHERE timestamp >= ? AND timestamp < datetime(?, '+1 day')
          AND tag IN ({",".join("?" for _ in TAGS_OF_INTEREST)})
        ORDER BY ABS(strftime('%s', timestamp) - strftime('%s', ?)) ASC, id DESC
        LIMIT ?
        """,
        (day, day, *TAGS_OF_INTEREST, timestamp, limit),
    ).fetchall()
    return [row_dict(r) for r in rows]


def fetch_runtime_counts(conn, since_ms, until_ms):
    result = {}
    if table_exists(conn, "runtime_events"):
        result["runtime_events_by_tag"] = [
            row_dict(r)
            for r in conn.execute(
                """
                SELECT tag, COUNT(*) AS count
                FROM runtime_events
                WHERE received_at_ms >= ? AND received_at_ms < ?
                GROUP BY tag
                ORDER BY count DESC
                """,
                (since_ms, until_ms),
            )
        ]
    if table_exists(conn, "runtime_audit_entries"):
        result["runtime_audit_reason_top"] = [
            row_dict(r)
            for r in conn.execute(
                """
                SELECT reason, COUNT(*) AS count
                FROM runtime_audit_entries
                WHERE timestamp_ms >= ? AND timestamp_ms < ?
                GROUP BY reason
                ORDER BY count DESC
                LIMIT 50
                """,
                (since_ms, until_ms),
            )
        ]
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--out-md", default="runtime_exports_from_a/manual_reports_20260613.md")
    parser.add_argument("--out-json", default="runtime_exports_from_a/manual_reports_20260613.json")
    args = parser.parse_args()

    since = "2026-06-13 00:00:00"
    until = "2026-06-14 00:00:00"
    # Taiwan 2026-06-13 00:00:00 to 24:00:00 in ms.
    since_ms = 1781280000000
    until_ms = 1781366400000

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row

    reports = fetch_report_like_rows(conn, since, until)
    runtime_counts = fetch_runtime_counts(conn, since_ms, until_ms)

    enriched = []
    for report in reports:
        timestamp = report.get("timestamp") or report.get("created_at") or report.get("reported_at")
        nearby = fetch_nearby_system_logs(conn, timestamp) if timestamp else []
        enriched.append(report | {"nearby_system_logs": nearby})

    payload = {
        "db": str(Path(args.db).resolve()),
        "range": {"since": since, "until": until, "since_ms": since_ms, "until_ms": until_ms},
        "report_like_count": len(enriched),
        "runtime_counts": runtime_counts,
        "reports": enriched,
    }

    Path(args.out_json).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# Manual / Report-like Rows - 2026-06-13",
        "",
        f"- DB: `{Path(args.db).resolve()}`",
        f"- report_like_count: `{len(enriched)}`",
        "",
        "## Runtime Counts",
        "",
        "### runtime_events_by_tag",
    ]
    for r in runtime_counts.get("runtime_events_by_tag", []):
        lines.append(f"- {r['tag']}: {r['count']}")
    lines += ["", "### runtime_audit_reason_top"]
    for r in runtime_counts.get("runtime_audit_reason_top", []):
        lines.append(f"- {r['reason']}: {r['count']}")
    lines += ["", "## Reports"]

    for idx, report in enumerate(enriched, 1):
        lines += [
            "",
            f"### #{idx}",
            "",
            f"- source_table: `{report.get('source_table')}`",
            f"- id: `{report.get('id', '')}`",
            f"- timestamp: `{report.get('timestamp') or report.get('created_at') or ''}`",
            f"- tag: `{report.get('tag', '')}`",
            "",
            "```text",
            str(report.get("message") or report.get("raw_text") or report.get("original_text") or report)[:3000],
            "```",
            "",
            "Nearby system logs:",
        ]
        for log in report.get("nearby_system_logs", [])[:12]:
            msg = (log.get("message") or "").replace("\r", " ").replace("\n", " ")
            lines.append(f"- {log.get('timestamp')} [{log.get('tag')}] {msg[:260]}")

    Path(args.out_md).write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({
        "report_like_count": len(enriched),
        "out_md": args.out_md,
        "out_json": args.out_json,
        "runtime_events_by_tag": runtime_counts.get("runtime_events_by_tag", [])[:10],
        "runtime_audit_reason_top": runtime_counts.get("runtime_audit_reason_top", [])[:10],
    }, ensure_ascii=False, indent=2))

    conn.close()


if __name__ == "__main__":
    main()
