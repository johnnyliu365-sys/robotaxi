import argparse
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path


TPE = timezone(timedelta(hours=8))
UTC = timezone.utc


def ms_to_tpe_text(value: int | None) -> str:
    if not value:
        return ""
    return datetime.fromtimestamp(int(value) / 1000, tz=UTC).astimezone(TPE).strftime("%Y-%m-%d %H:%M:%S")


def configure_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")


def local_to_utc_text(value: str) -> str:
    dt = datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=TPE)
    return dt.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


def local_to_ms(value: str) -> int:
    dt = datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=TPE)
    return int(dt.timestamp() * 1000)


def table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def count_by(conn: sqlite3.Connection, sql: str, params: tuple = ()) -> list[dict]:
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def fetch_key_system_counts(conn: sqlite3.Connection, since_utc: str, until_utc: str) -> dict:
    rows = conn.execute(
        """
        SELECT tag, COUNT(*) AS count
        FROM system_logs
        WHERE timestamp >= ? AND timestamp < ?
          AND tag IN (
            'CLAIM_REPLY_EVIDENCE',
            'DISPATCH_MENTION_EVIDENCE',
            'FOREGROUND_MESSAGE_EVIDENCE',
            'SHADOW_EVIDENCE',
            'ATTEMPT_RECORD'
          )
        GROUP BY tag
        ORDER BY count DESC
        """,
        (since_utc, until_utc),
    ).fetchall()
    return {row["tag"]: row["count"] for row in rows}


def fetch_key_runtime_counts(conn: sqlite3.Connection, since_ms: int, until_ms: int) -> dict:
    rows = conn.execute(
        """
        SELECT tag, COUNT(*) AS count
        FROM runtime_events
        WHERE received_at_ms >= ? AND received_at_ms < ?
          AND tag IN (
            'CLAIM_REPLY_EVIDENCE',
            'DISPATCH_MENTION_EVIDENCE',
            'FOREGROUND_MESSAGE_EVIDENCE',
            'SHADOW_EVIDENCE',
            'ATTEMPT_RECORD'
          )
        GROUP BY tag
        ORDER BY count DESC
        """,
        (since_ms, until_ms),
    ).fetchall()
    return {row["tag"]: row["count"] for row in rows}


def fetch_observation_window(conn: sqlite3.Connection, since_ms: int, until_ms: int, since_utc: str, until_utc: str) -> dict:
    runtime_rows = []
    if "runtime_events" in {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
        runtime_rows = conn.execute(
            """
            SELECT received_at_ms AS ts
            FROM runtime_events
            WHERE received_at_ms >= ? AND received_at_ms < ?
              AND tag IN (
                'CLAIM_REPLY_EVIDENCE',
                'DISPATCH_MENTION_EVIDENCE',
                'FOREGROUND_MESSAGE_EVIDENCE',
                'SHADOW_EVIDENCE',
                'ATTEMPT_RECORD'
              )
            """,
            (since_ms, until_ms),
        ).fetchall()

    system_rows = []
    if "system_logs" in {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
        system_rows = conn.execute(
            """
            SELECT timestamp
            FROM system_logs
            WHERE timestamp >= ? AND timestamp < ?
              AND tag IN (
                'CLAIM_REPLY_EVIDENCE',
                'DISPATCH_MENTION_EVIDENCE',
                'FOREGROUND_MESSAGE_EVIDENCE',
                'SHADOW_EVIDENCE',
                'ATTEMPT_RECORD'
              )
            """,
            (since_utc, until_utc),
        ).fetchall()

    points = [int(row["ts"] or 0) for row in runtime_rows if int(row["ts"] or 0) > 0]
    points.extend(utc_text_to_ms(row["timestamp"]) for row in system_rows)
    points = sorted(point for point in points if since_ms <= point < until_ms)
    bucket_ms = 5 * 60_000
    buckets = sorted({point // bucket_ms for point in points})
    active_minutes = len(buckets) * 5
    if points:
        observed_first_ms = points[0]
        observed_last_ms = points[-1]
    else:
        observed_first_ms = None
        observed_last_ms = None
    total_minutes = max((until_ms - since_ms) / 60_000, 0)
    left_gap_minutes = ((observed_first_ms - since_ms) / 60_000) if observed_first_ms else None
    right_gap_minutes = ((until_ms - observed_last_ms) / 60_000) if observed_last_ms else None
    truncation_threshold_minutes = 5
    return {
        "event_points": len(points),
        "bucket_minutes": 5,
        "active_bucket_count": len(buckets),
        "active_observation_minutes": active_minutes,
        "requested_range_minutes": total_minutes,
        "coverage_ratio": (active_minutes / total_minutes) if total_minutes else None,
        "requested_since_ms": since_ms,
        "requested_until_ms": until_ms,
        "requested_since_time_tpe": ms_to_tpe_text(since_ms),
        "requested_until_time_tpe": ms_to_tpe_text(until_ms),
        "observed_first_ms": observed_first_ms,
        "observed_last_ms": observed_last_ms,
        "observed_first_time_tpe": ms_to_tpe_text(observed_first_ms),
        "observed_last_time_tpe": ms_to_tpe_text(observed_last_ms),
        "left_gap_minutes": left_gap_minutes,
        "right_gap_minutes": right_gap_minutes,
        "left_truncation_risk": bool(left_gap_minutes is not None and left_gap_minutes > truncation_threshold_minutes),
        "right_truncation_risk": bool(right_gap_minutes is not None and right_gap_minutes > truncation_threshold_minutes),
        "truncation_threshold_minutes": truncation_threshold_minutes,
    }


def utc_text_to_ms(value: str) -> int:
    try:
        parsed = datetime.fromisoformat(str(value).replace(" ", "T")).replace(tzinfo=UTC)
    except ValueError:
        return 0
    return int(parsed.timestamp() * 1000)


def normalize_key(value: str) -> str:
    return re.sub(r"[\s,，。:：;；()（）\[\]【】]+", "", value or "").lower()


def event_payload(row: sqlite3.Row) -> dict:
    try:
        return json.loads(row["payload_json"] or "{}")
    except json.JSONDecodeError:
        return {}


def notice_text(row: sqlite3.Row) -> str:
    payload = event_payload(row)
    return str(payload.get("notice_text") or row["raw_text"] or "")


def dedupe_dispatch_events(rows: list[sqlite3.Row], window_ms: int = 15_000) -> list[dict]:
    clusters: list[dict] = []
    last_by_key: dict[tuple[str, str, str], dict] = {}
    for row in sorted(rows, key=lambda r: int(r["received_at_ms"] or 0)):
        text = notice_text(row)
        key = (
            str(row["group_id"] or ""),
            normalize_key(str(row["sender_display_name"] or "")),
            normalize_key(text),
        )
        ts = int(row["received_at_ms"] or 0)
        current = last_by_key.get(key)
        if current and ts - current["last_ms"] <= window_ms:
            current["event_ids"].append(row["event_id"])
            current["last_ms"] = ts
            current["count"] += 1
            continue
        cluster = {
            "key": "|".join(key),
            "group_name": row["group_name"],
            "sender_display_name": row["sender_display_name"],
            "notice_text": text,
            "first_ms": ts,
            "last_ms": ts,
            "event_ids": [row["event_id"]],
            "count": 1,
        }
        clusters.append(cluster)
        last_by_key[key] = cluster
    return clusters


def fetch_dispatch_clusters(conn: sqlite3.Connection, since_ms: int, until_ms: int) -> dict:
    rows = conn.execute(
        """
        SELECT *
        FROM runtime_events
        WHERE received_at_ms >= ? AND received_at_ms < ?
          AND tag = 'DISPATCH_MENTION_EVIDENCE'
        ORDER BY received_at_ms
        """,
        (since_ms, until_ms),
    ).fetchall()
    clusters = dedupe_dispatch_events(rows)
    all_event_ids = [event_id for cluster in clusters for event_id in cluster["event_ids"]]
    audit_by_event: dict[str, list[str]] = defaultdict(list)
    if all_event_ids and "source_event_id" in table_columns(conn, "runtime_audit_entries"):
        for i in range(0, len(all_event_ids), 800):
            chunk = all_event_ids[i : i + 800]
            placeholders = ",".join("?" for _ in chunk)
            for row in conn.execute(
                f"""
                SELECT source_event_id, reason, previous_state, next_state
                FROM runtime_audit_entries
                WHERE source_event_id IN ({placeholders})
                """,
                chunk,
            ):
                audit_by_event[str(row["source_event_id"])].append(str(row["reason"] or ""))

    category_counts = Counter()
    success_clusters = []
    samples_by_category: dict[str, list[dict]] = defaultdict(list)
    for cluster in clusters:
        reasons = []
        for event_id in cluster["event_ids"]:
            reasons.extend(audit_by_event.get(event_id, []))
        reason_text = " ".join(reasons)
        cluster["audit_reasons"] = sorted(set(reasons))
        if "dispatch_mention_correlated_to_unique_claim" in reasons:
            category = "CORRELATED_AND_CONSUMED"
            success_clusters.append(cluster)
        elif "dispatch_mention_cancel_change_or_reminder" in reasons:
            category = "CANCEL_CHANGE_OR_REMINDER"
        elif any("ambiguous" in reason for reason in reasons):
            category = "AMBIGUOUS"
        elif "dispatch_mention_no_dispatcher_scoped_claim" in reasons:
            category = "NO_DISPATCHER_SCOPED_CLAIM"
        elif "dispatch_mention_no_recent_unique_claim" in reasons:
            category = "NO_RECENT_UNIQUE_CLAIM"
        elif not reasons:
            category = "NO_AUDIT_REASON"
        else:
            category = "OTHER"
        cluster["category"] = category
        category_counts[category] += 1
        if len(samples_by_category[category]) < 10:
            samples_by_category[category].append(
                {
                    "group_name": cluster["group_name"],
                    "sender_display_name": cluster["sender_display_name"],
                    "notice_text": cluster["notice_text"],
                    "first_ms": cluster["first_ms"],
                    "last_ms": cluster["last_ms"],
                    "first_time_tpe": ms_to_tpe_text(cluster["first_ms"]),
                    "last_time_tpe": ms_to_tpe_text(cluster["last_ms"]),
                    "count": cluster["count"],
                    "audit_reasons": cluster["audit_reasons"],
                }
            )

    return {
        "raw_event_count": len(rows),
        "unique_cluster_count": len(clusters),
        "success_cluster_count": len(success_clusters),
        "unique_success_rate": (len(success_clusters) / len(clusters)) if clusters else None,
        "category_counts": dict(category_counts),
        "samples_by_category": dict(samples_by_category),
    }


def build_report(conn: sqlite3.Connection, since_local: str, until_local: str) -> dict:
    since_utc = local_to_utc_text(since_local)
    until_utc = local_to_utc_text(until_local)
    since_ms = local_to_ms(since_local)
    until_ms = local_to_ms(until_local)

    runtime_state_cols = table_columns(conn, "runtime_order_states")
    state_time_col = "last_updated_at_ms" if "last_updated_at_ms" in runtime_state_cols else "first_seen_at_ms"

    audit_reason_counts = count_by(
        conn,
        """
        SELECT reason, COUNT(*) AS count
        FROM runtime_audit_entries
        WHERE timestamp_ms >= ? AND timestamp_ms < ?
        GROUP BY reason
        ORDER BY count DESC
        LIMIT 80
        """,
        (since_ms, until_ms),
    )
    audit_counter = {row["reason"]: row["count"] for row in audit_reason_counts}

    state_counts = count_by(
        conn,
        f"""
        SELECT state, COUNT(*) AS count
        FROM runtime_order_states
        WHERE {state_time_col} >= ? AND {state_time_col} < ?
        GROUP BY state
        ORDER BY count DESC
        """,
        (since_ms, until_ms),
    )

    claim_counts = count_by(
        conn,
        """
        SELECT status, match_status, COUNT(*) AS count
        FROM runtime_claim_evidence
        WHERE claim_received_at_ms >= ? AND claim_received_at_ms < ?
        GROUP BY status, match_status
        ORDER BY count DESC
        """,
        (since_ms, until_ms),
    )

    assigned_rows = count_by(
        conn,
        """
        SELECT a.id AS audit_id, a.timestamp_ms, a.reason, a.confidence,
               s.order_id, s.group_name, s.pickup_text, s.dropoff_text, s.state
        FROM runtime_audit_entries a
        LEFT JOIN runtime_order_states s ON s.order_id = a.order_id
        WHERE a.timestamp_ms >= ? AND a.timestamp_ms < ?
          AND a.next_state = 'ASSIGNED_OR_UNAVAILABLE'
        ORDER BY a.timestamp_ms
        """,
        (since_ms, until_ms),
    )

    dispatch_rows = count_by(
        conn,
        """
        SELECT reason, COUNT(*) AS count
        FROM runtime_audit_entries
        WHERE timestamp_ms >= ? AND timestamp_ms < ?
          AND reason LIKE 'dispatch_mention%'
        GROUP BY reason
        ORDER BY count DESC
        """,
        (since_ms, until_ms),
    )

    claim_audit_rows = count_by(
        conn,
        """
        SELECT reason, COUNT(*) AS count
        FROM runtime_audit_entries
        WHERE timestamp_ms >= ? AND timestamp_ms < ?
          AND reason LIKE 'runtime_claim_evidence%'
        GROUP BY reason
        ORDER BY count DESC
        """,
        (since_ms, until_ms),
    )

    system_counts = fetch_key_system_counts(conn, since_utc, until_utc)
    runtime_counts = fetch_key_runtime_counts(conn, since_ms, until_ms)
    observation = fetch_observation_window(conn, since_ms, until_ms, since_utc, until_utc)
    dedup_dispatch = fetch_dispatch_clusters(conn, since_ms, until_ms)

    dispatch_event_count = runtime_counts.get("DISPATCH_MENTION_EVIDENCE", 0)
    claim_event_count = runtime_counts.get("CLAIM_REPLY_EVIDENCE", 0)
    assigned_count = sum(1 for row in assigned_rows if str(row.get("reason", "")).startswith("dispatch_mention"))
    correlated_count = sum(row["count"] for row in dispatch_rows if row["reason"] == "dispatch_mention_correlated_to_unique_claim")
    no_recent_count = sum(row["count"] for row in dispatch_rows if row["reason"] == "dispatch_mention_no_recent_unique_claim")
    ambiguous_count = sum(row["count"] for row in dispatch_rows if "ambiguous" in row["reason"])
    cancel_count = sum(row["count"] for row in dispatch_rows if "cancel_change_or_reminder" in row["reason"])

    eligible_dispatch_count = correlated_count + no_recent_count + ambiguous_count
    success_rate_all_dispatch = (assigned_count / dispatch_event_count) if dispatch_event_count else None
    success_rate_eligible = (correlated_count / eligible_dispatch_count) if eligible_dispatch_count else None
    claim_consumed = sum(row["count"] for row in claim_counts if row["status"] == "CONSUMED")
    claim_pending = sum(row["count"] for row in claim_counts if row["status"] == "PENDING")
    claim_consumption_rate = (claim_consumed / (claim_consumed + claim_pending)) if (claim_consumed + claim_pending) else None

    return {
        "range": {
            "since_local": since_local,
            "until_local": until_local,
            "since_utc": since_utc,
            "until_utc": until_utc,
            "since_ms": since_ms,
            "until_ms": until_ms,
        },
        "system_event_counts": system_counts,
        "runtime_event_counts": runtime_counts,
        "observation": observation,
        "state_counts": state_counts,
        "claim_status_counts": claim_counts,
        "dispatch_audit_counts": dispatch_rows,
        "claim_audit_counts": claim_audit_rows,
        "audit_reason_counts_top80": audit_reason_counts,
        "assigned_rows": assigned_rows,
        "metrics": {
            "dispatch_event_count": dispatch_event_count,
            "claim_event_count": claim_event_count,
            "assigned_count": assigned_count,
            "correlated_count": correlated_count,
            "no_recent_unique_claim_count": no_recent_count,
            "ambiguous_count": ambiguous_count,
            "cancel_or_reminder_count": cancel_count,
            "eligible_dispatch_count": eligible_dispatch_count,
            "success_rate_all_dispatch": success_rate_all_dispatch,
            "success_rate_eligible_dispatch": success_rate_eligible,
            "claim_consumed": claim_consumed,
            "claim_pending": claim_pending,
            "claim_consumption_rate": claim_consumption_rate,
            "observed_first_time_tpe": observation["observed_first_time_tpe"],
            "observed_last_time_tpe": observation["observed_last_time_tpe"],
            "active_observation_minutes": observation["active_observation_minutes"],
            "requested_range_minutes": observation["requested_range_minutes"],
            "coverage_ratio": observation["coverage_ratio"],
            "left_truncation_risk": observation["left_truncation_risk"],
            "right_truncation_risk": observation["right_truncation_risk"],
            "left_gap_minutes": observation["left_gap_minutes"],
            "right_gap_minutes": observation["right_gap_minutes"],
            "dedup_dispatch_raw_event_count": dedup_dispatch["raw_event_count"],
            "dedup_dispatch_unique_cluster_count": dedup_dispatch["unique_cluster_count"],
            "dedup_dispatch_success_cluster_count": dedup_dispatch["success_cluster_count"],
            "dedup_dispatch_success_rate": dedup_dispatch["unique_success_rate"],
        },
        "dedup_dispatch": dedup_dispatch,
    }


def percent(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100:.1f}%"


def write_md(report: dict, path: Path) -> None:
    metrics = report["metrics"]
    lines = [
        "# Assignment Success Report",
        "",
        f"- local range: `{report['range']['since_local']}` to `< {report['range']['until_local']}`",
        f"- utc range: `{report['range']['since_utc']}` to `< {report['range']['until_utc']}`",
        "",
        "## Summary",
        "",
        f"- runtime dispatch evidence: `{metrics['dispatch_event_count']}`",
        f"- runtime claim evidence: `{metrics['claim_event_count']}`",
        f"- assigned/correlated: `{metrics['assigned_count']}`",
        f"- all-dispatch success rate: `{percent(metrics['success_rate_all_dispatch'])}`",
        f"- eligible-dispatch success rate: `{percent(metrics['success_rate_eligible_dispatch'])}`",
        f"- claim consumption rate: `{percent(metrics['claim_consumption_rate'])}`",
        f"- dedup dispatch clusters: `{metrics['dedup_dispatch_unique_cluster_count']}`",
        f"- dedup dispatch success clusters: `{metrics['dedup_dispatch_success_cluster_count']}`",
        f"- dedup dispatch success rate: `{percent(metrics['dedup_dispatch_success_rate'])}`",
        "",
        "## Runtime Event Counts",
        "",
    ]
    for key, value in report["runtime_event_counts"].items():
        lines.append(f"- {key}: {value}")
    lines += ["", "## System Event Counts", ""]
    for key, value in report["system_event_counts"].items():
        lines.append(f"- {key}: {value}")
    lines += ["", "## State Counts", ""]
    for row in report["state_counts"]:
        lines.append(f"- {row['state']}: {row['count']}")
    lines += ["", "## Dispatch Audit Counts", ""]
    for row in report["dispatch_audit_counts"]:
        lines.append(f"- {row['reason']}: {row['count']}")
    lines += ["", "## Dedup Dispatch Categories", ""]
    for key, value in sorted(report["dedup_dispatch"]["category_counts"].items(), key=lambda x: x[1], reverse=True):
        lines.append(f"- {key}: {value}")
    lines += ["", "## Claim Status Counts", ""]
    for row in report["claim_status_counts"]:
        lines.append(f"- {row['status']} / {row['match_status']}: {row['count']}")
    lines += ["", "## Assigned Rows", ""]
    if not report["assigned_rows"]:
        lines.append("- none")
    for row in report["assigned_rows"]:
        lines += [
            f"### {row.get('audit_id')} `{row.get('reason')}`",
            f"- group: {row.get('group_name')}",
            f"- pickup: {row.get('pickup_text')}",
            f"- dropoff: {row.get('dropoff_text')}",
            f"- order_id: {row.get('order_id')}",
            "",
        ]
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    configure_stdout()
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--since", default="2026-06-14 00:00:00")
    parser.add_argument("--until", default="2026-06-15 00:00:00")
    parser.add_argument("--out-json", required=True)
    parser.add_argument("--out-md", required=True)
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    report = build_report(conn, args.since, args.until)
    conn.close()

    Path(args.out_json).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_md(report, Path(args.out_md))
    print(json.dumps(report["metrics"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
