from __future__ import annotations

import argparse
import json
import re
import sqlite3
from pathlib import Path

from backend_runtime_context.event_store import (
    claim_keyword_from_reply_text,
    score_driver_mention_match as runtime_score_driver_mention_match,
    unique_claim_keyword_combination_matches,
    unique_claim_keyword_token_matches,
    unique_pickup_cluster,
)
from backend_runtime_context.models import OrderLifecycleState
from backend_runtime_context.normalization import normalize_order_match_text


WINDOWS_MS = {
    "5m": 5 * 60_000,
    "20m": 20 * 60_000,
    "60m": 60 * 60_000,
}
LOOSE_CLAIM_ORDER_MATCH_WINDOW_MS = 20 * 60_000
CLAIM_BACKEND_UNIQUE_RECENT_WINDOW_MS = 90_000
CLOSED_CLAIM_STATUSES = {"CANCELLED", "CONSUMED"}
CLOSED_RUNTIME_STATES = {
    OrderLifecycleState.ASSIGNED_OR_UNAVAILABLE.value,
    OrderLifecycleState.IN_TRIP_CHECK.value,
    OrderLifecycleState.DISAPPEARED.value,
    OrderLifecycleState.REMOVED.value,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Diagnose why replay dispatch events did not consume pending claim evidence."
    )
    parser.add_argument("--db", required=True, help="Replay SQLite DB path")
    parser.add_argument("--out-json", default="", help="Optional JSON output path")
    parser.add_argument("--out-md", default="", help="Optional Markdown output path")
    parser.add_argument("--limit", type=int, default=80, help="Max sample rows")
    parser.add_argument("--since-ms", type=int, default=0, help="Inclusive received_at_ms lower bound")
    parser.add_argument("--until-ms", type=int, default=0, help="Exclusive received_at_ms upper bound")
    return parser.parse_args()


def normalize_text(value: object) -> str:
    text = str(value or "").lower()
    text = re.sub(r"\s+", "", text)
    return text


def extract_mention_keys(text: str) -> list[str]:
    result: list[str] = []
    for match in re.finditer(r"[@＠]\s*([^\s:：,，、]{1,32})", text or ""):
        key = normalize_text(match.group(1))
        if key:
            result.append(key)
    return result


def first_mention_key(text: str) -> str:
    keys = extract_mention_keys(text)
    return keys[0] if keys else ""


def mention_key_matches_name(mention_key: str, name_key: str) -> bool:
    if not mention_key or not name_key:
        return False
    if mention_key == name_key:
        return True
    if name_key in mention_key:
        return True
    return len(mention_key) >= 3 and mention_key in name_key


def score_driver_mention_match(driver_display_name: str, notice_text: str) -> float:
    return runtime_score_driver_mention_match(driver_display_name, notice_text)


def payload(row: sqlite3.Row) -> dict:
    try:
        return json.loads(row["payload_json"] or "{}")
    except json.JSONDecodeError:
        return {}


def load_order(conn: sqlite3.Connection, order_id: str) -> sqlite3.Row | None:
    if not order_id:
        return None
    return conn.execute(
        "SELECT * FROM runtime_order_states WHERE order_id = ?",
        (order_id,),
    ).fetchone()


def load_source_events(conn: sqlite3.Connection, order_row: sqlite3.Row | None) -> list[sqlite3.Row]:
    if order_row is None:
        return []
    try:
        event_ids = json.loads(order_row["source_event_ids_json"] or "[]")
    except json.JSONDecodeError:
        event_ids = []
    if not event_ids:
        return []
    placeholders = ",".join("?" for _ in event_ids)
    return conn.execute(
        f"""
        SELECT sender_display_name
        FROM runtime_events
        WHERE event_id IN ({placeholders})
        """,
        tuple(event_ids),
    ).fetchall()


def dispatcher_scope_ok(
    conn: sqlite3.Connection,
    claim: sqlite3.Row,
    dispatch_sender: str,
) -> bool:
    dispatch_key = normalize_text(dispatch_sender)
    if not dispatch_key:
        return False
    target_key = first_mention_key(str(claim["reply_text"] or ""))
    if target_key:
        return mention_key_matches_name(target_key, dispatch_key)
    order_row = load_order(conn, str(claim["runtime_order_id"] or ""))
    for source in load_source_events(conn, order_row):
        source_key = normalize_text(source["sender_display_name"])
        if mention_key_matches_name(dispatch_key, source_key):
            return True
    return False


def order_has_source_dispatcher_key(
    conn: sqlite3.Connection,
    order_row: sqlite3.Row,
    dispatcher_key: str,
) -> bool:
    if not dispatcher_key:
        return False
    for source in load_source_events(conn, order_row):
        source_key = normalize_text(source["sender_display_name"])
        if mention_key_matches_name(dispatcher_key, source_key):
            return True
    return False


def order_samples(rows: list[sqlite3.Row]) -> list[dict]:
    samples = []
    for row in rows[:8]:
        if row is None:
            continue
        samples.append(
            {
                "state": str(row["state"] or ""),
                "pickup": str(row["pickup_text"] or "")[:80],
                "dropoff": str(row["dropoff_text"] or "")[:80],
                "first_seen_at_ms": row["first_seen_at_ms"],
                "last_updated_at_ms": row["last_updated_at_ms"],
                "order_id": row["order_id"],
            }
        )
    return samples


def diagnose_loose_claim_order_resolution(
    conn: sqlite3.Connection,
    event: sqlite3.Row,
    claim: sqlite3.Row,
    notice_ms: int,
) -> dict:
    if claim["runtime_order_id"]:
        order = load_order(conn, str(claim["runtime_order_id"] or ""))
        return {
            "order_resolution": "HAS_RUNTIME_ORDER_ID" if order else "RUNTIME_ORDER_ID_NOT_FOUND",
            "claim_keyword": "",
            "candidate_count": 1 if order else 0,
            "source_scoped_count": None,
            "keyword_match_count": None,
            "recent_unique_count": None,
            "candidate_samples": order_samples([order] if order else []),
        }

    claim_ms = int(claim["claim_received_at_ms"] or 0)
    rows = conn.execute(
        """
        SELECT *
        FROM runtime_order_states
        WHERE group_id = ?
          AND state IN (?, ?, ?)
          AND first_seen_at_ms <= ?
          AND last_updated_at_ms >= ?
        ORDER BY last_updated_at_ms DESC
        LIMIT 100
        """,
        (
            event["group_id"],
            OrderLifecycleState.ACTIVE.value,
            OrderLifecycleState.CLAIM_ATTEMPTED.value,
            OrderLifecycleState.EXPIRED.value,
            notice_ms,
            claim_ms - LOOSE_CLAIM_ORDER_MATCH_WINDOW_MS,
        ),
    ).fetchall()
    initial_count = len(rows)
    if not rows:
        return {
            "order_resolution": "ORDER_NO_CANDIDATES",
            "claim_keyword": "",
            "candidate_count": 0,
            "source_scoped_count": 0,
            "keyword_match_count": 0,
            "recent_unique_count": 0,
            "candidate_samples": [],
        }

    target_key = first_mention_key(str(claim["reply_text"] or ""))
    dispatch_key = normalize_text(event["sender_display_name"])
    source_scoped_count = None
    if target_key:
        if not mention_key_matches_name(target_key, dispatch_key):
            return {
                "order_resolution": "TARGET_DISPATCH_MISMATCH",
                "claim_keyword": "",
                "candidate_count": initial_count,
                "source_scoped_count": 0,
                "keyword_match_count": 0,
                "recent_unique_count": 0,
                "candidate_samples": order_samples(rows),
            }
        source_scoped_rows = [
            row for row in rows
            if order_has_source_dispatcher_key(conn, row, target_key)
        ]
        source_scoped_count = len(source_scoped_rows)
        if source_scoped_rows:
            rows = source_scoped_rows
    elif dispatch_key:
        rows = [
            row for row in rows
            if order_has_source_dispatcher_key(conn, row, dispatch_key)
        ]
        source_scoped_count = len(rows)
        if not rows:
            return {
                "order_resolution": "ORDER_SCOPE_FILTER_EMPTY",
                "claim_keyword": "",
                "candidate_count": initial_count,
                "source_scoped_count": source_scoped_count,
                "keyword_match_count": 0,
                "recent_unique_count": 0,
                "candidate_samples": [],
            }

    keyword = normalize_order_match_text(
        claim_keyword_from_reply_text(
            str(claim["reply_text"] or ""),
            str(event["sender_display_name"] or ""),
        )
    )
    if keyword:
        combined_matches = unique_claim_keyword_combination_matches(rows, keyword)
        if combined_matches:
            return {
                "order_resolution": "ORDER_RESOLVES_BY_PICKUP_DROPOFF_KEYWORD",
                "claim_keyword": keyword,
                "candidate_count": initial_count,
                "source_scoped_count": source_scoped_count,
                "keyword_match_count": len(combined_matches),
                "recent_unique_count": None,
                "candidate_samples": order_samples(combined_matches),
            }

        keyword_matches = [
            row for row in rows
            if keyword in normalize_order_match_text(
                " ".join(str(part or "") for part in (
                    row["pickup_text"],
                    row["dropoff_text"],
                    row["remarks"],
                ))
            )
        ]
        clustered = unique_pickup_cluster(keyword_matches)
        if clustered:
            return {
                "order_resolution": "ORDER_RESOLVES_BY_KEYWORD",
                "claim_keyword": keyword,
                "candidate_count": initial_count,
                "source_scoped_count": source_scoped_count,
                "keyword_match_count": len(keyword_matches),
                "recent_unique_count": None,
                "candidate_samples": order_samples(clustered),
            }
        token_matches = unique_claim_keyword_token_matches(rows, keyword)
        if token_matches:
            return {
                "order_resolution": "ORDER_RESOLVES_BY_KEYWORD_TOKEN",
                "claim_keyword": keyword,
                "candidate_count": initial_count,
                "source_scoped_count": source_scoped_count,
                "keyword_match_count": len(token_matches),
                "recent_unique_count": None,
                "candidate_samples": order_samples(token_matches),
            }
    else:
        keyword_matches = []

    recent_rows = [
        row for row in rows
        if int(row["first_seen_at_ms"] or 0) >= claim_ms - CLAIM_BACKEND_UNIQUE_RECENT_WINDOW_MS
    ]
    recent_clustered = unique_pickup_cluster(recent_rows)
    if recent_clustered and len(recent_rows) == len(recent_clustered):
        return {
            "order_resolution": "ORDER_RESOLVES_BY_UNIQUE_RECENT",
            "claim_keyword": keyword,
            "candidate_count": initial_count,
            "source_scoped_count": source_scoped_count,
            "keyword_match_count": len(keyword_matches),
            "recent_unique_count": len(recent_clustered),
            "candidate_samples": order_samples(recent_clustered),
        }

    if keyword and not keyword_matches:
        resolution = "ORDER_KEYWORD_NO_MATCH"
    elif keyword:
        resolution = "ORDER_KEYWORD_AMBIGUOUS"
    else:
        resolution = "ORDER_NO_KEYWORD_NOT_UNIQUE_RECENT"
    return {
        "order_resolution": resolution,
        "claim_keyword": keyword,
        "candidate_count": initial_count,
        "source_scoped_count": source_scoped_count,
        "keyword_match_count": len(keyword_matches),
        "recent_unique_count": len(recent_clustered),
        "candidate_samples": order_samples(rows),
    }


def audit_reasons_for_event(conn: sqlite3.Connection, event_id: str) -> list[str]:
    return [
        str(row["reason"] or "")
        for row in conn.execute(
            """
            SELECT reason
            FROM runtime_audit_entries
            WHERE source_event_id = ?
            ORDER BY timestamp_ms ASC
            """,
            (event_id,),
        ).fetchall()
    ]


def claim_was_available_at_dispatch(claim: sqlite3.Row, notice_ms: int) -> bool:
    consumed_at = claim["consumed_at_ms"]
    if consumed_at is None:
        return True
    try:
        return int(consumed_at) >= notice_ms
    except (TypeError, ValueError):
        return False


def classify_dispatch(conn: sqlite3.Connection, event: sqlite3.Row) -> dict:
    data = payload(event)
    notice_text = str(data.get("notice_text") or event["raw_text"] or "")
    notice_ms = int(event["received_at_ms"] or 0)
    group_id = str(event["group_id"] or "")
    dispatch_sender = str(event["sender_display_name"] or data.get("dispatcher") or "")
    audit_reasons = audit_reasons_for_event(conn, str(event["event_id"] or ""))

    counts_by_window: dict[str, int] = {}
    claims_5m = []
    for label, window_ms in WINDOWS_MS.items():
        rows = conn.execute(
            """
            SELECT *
            FROM runtime_claim_evidence
            WHERE group_id = ?
              AND claim_received_at_ms <= ?
              AND claim_received_at_ms >= ?
            ORDER BY claim_received_at_ms DESC
            """,
            (group_id, notice_ms, notice_ms - window_ms),
        ).fetchall()
        available_rows = [row for row in rows if claim_was_available_at_dispatch(row, notice_ms)]
        counts_by_window[label] = len(available_rows)
        if label == "5m":
            claims_5m = available_rows

    driver_matches = [
        claim for claim in claims_5m
        if score_driver_mention_match(str(claim["driver_display_name"] or ""), notice_text) > 0
    ]
    scoped_matches = [
        claim for claim in driver_matches
        if dispatcher_scope_ok(conn, claim, dispatch_sender)
    ]
    order_diagnostics = [
        diagnose_loose_claim_order_resolution(conn, event, claim, notice_ms)
        for claim in scoped_matches
    ]
    order_resolution_counts: dict[str, int] = {}
    for diagnostic in order_diagnostics:
        resolution = str(diagnostic.get("order_resolution") or "")
        order_resolution_counts[resolution] = order_resolution_counts.get(resolution, 0) + 1

    has_resolvable_order = any(
        str(diagnostic.get("order_resolution") or "").startswith("ORDER_RESOLVES")
        or str(diagnostic.get("order_resolution") or "") == "HAS_RUNTIME_ORDER_ID"
        for diagnostic in order_diagnostics
    )
    has_already_closed_scope_match = any(
        str(claim["status"] or "") in CLOSED_CLAIM_STATUSES
        for claim in scoped_matches
    ) or any(
        str(sample.get("state") or "") in CLOSED_RUNTIME_STATES
        for diagnostic in order_diagnostics
        for sample in diagnostic.get("candidate_samples", [])
    )

    if any(reason == "dispatch_mention_cancel_change_or_reminder" for reason in audit_reasons):
        category = "CANCEL_CHANGE_OR_REMINDER"
    elif any(reason == "dispatch_mention_invalid_sender_or_ui_noise" for reason in audit_reasons):
        category = "INVALID_SENDER_OR_UI_NOISE"
    elif any(reason == "dispatch_mention_non_dispatch_followup" for reason in audit_reasons):
        category = "NON_DISPATCH_FOLLOWUP"
    elif any(reason == "dispatch_mention_correlated_to_unique_claim" for reason in audit_reasons):
        category = "CORRELATED_AND_CONSUMED"
    elif any(reason.startswith("dispatch_mention_ambiguous_claims") for reason in audit_reasons):
        category = "AMBIGUOUS_AFTER_MATCH"
    elif any(reason == "dispatch_mention_matched_non_active_order" for reason in audit_reasons):
        category = "MATCHED_NON_ACTIVE_ORDER"
    elif counts_by_window["5m"] == 0:
        category = "NO_CLAIM_WITHIN_5M"
    elif not driver_matches:
        category = "CLAIM_WITHIN_5M_DRIVER_NOT_MENTIONED"
    elif not scoped_matches:
        category = "DRIVER_MATCHED_DISPATCHER_SCOPE_FAILED"
    elif has_already_closed_scope_match:
        category = "ALREADY_CLOSED_OR_CANCELLED"
    elif has_resolvable_order:
        category = "SCOPE_MATCHED_SHOULD_CONSUME"
    else:
        category = "SCOPE_MATCHED_ORDER_NOT_RESOLVED"

    nearest_claim = claims_5m[0] if claims_5m else None
    nearest_order_diagnostic = order_diagnostics[0] if order_diagnostics else {}
    return {
        "category": category,
        "event_id": event["event_id"],
        "group_name": event["group_name"],
        "dispatch_sender": dispatch_sender,
        "notice_ms": notice_ms,
        "notice_text": notice_text[:240],
        "claim_count_5m": counts_by_window["5m"],
        "claim_count_20m": counts_by_window["20m"],
        "claim_count_60m": counts_by_window["60m"],
        "driver_match_count_5m": len(driver_matches),
        "scope_match_count_5m": len(scoped_matches),
        "audit_reasons": audit_reasons,
        "order_resolution_counts": order_resolution_counts,
        "nearest_claim_driver": str(nearest_claim["driver_display_name"] or "") if nearest_claim else "",
        "nearest_claim_text": str(nearest_claim["reply_text"] or "")[:240] if nearest_claim else "",
        "nearest_claim_age_ms": notice_ms - int(nearest_claim["claim_received_at_ms"] or 0) if nearest_claim else None,
        "nearest_claim_status": str(nearest_claim["status"] or "") if nearest_claim else "",
        "nearest_claim_consumed_at_ms": nearest_claim["consumed_at_ms"] if nearest_claim else None,
        "nearest_order_resolution": nearest_order_diagnostic.get("order_resolution", ""),
        "nearest_claim_keyword": nearest_order_diagnostic.get("claim_keyword", ""),
        "nearest_candidate_count": nearest_order_diagnostic.get("candidate_count"),
        "nearest_source_scoped_count": nearest_order_diagnostic.get("source_scoped_count"),
        "nearest_keyword_match_count": nearest_order_diagnostic.get("keyword_match_count"),
        "nearest_recent_unique_count": nearest_order_diagnostic.get("recent_unique_count"),
        "nearest_candidate_samples": nearest_order_diagnostic.get("candidate_samples", []),
    }


def build_report(conn: sqlite3.Connection, limit: int, since_ms: int = 0, until_ms: int = 0) -> dict:
    time_clause = ""
    params: list[int] = []
    if since_ms:
        time_clause += " AND received_at_ms >= ?"
        params.append(since_ms)
    if until_ms:
        time_clause += " AND received_at_ms < ?"
        params.append(until_ms)
    dispatch_events = conn.execute(
        f"""
        SELECT *
        FROM runtime_events
        WHERE tag IN ('DISPATCH_MENTION_EVIDENCE', 'FOREGROUND_MESSAGE_EVIDENCE')
          AND (
              tag = 'DISPATCH_MENTION_EVIDENCE'
              OR payload_json LIKE '%FOREGROUND_DISPATCH_MENTION%'
          )
          {time_clause}
        ORDER BY received_at_ms ASC
        """,
        params,
    ).fetchall()
    classified = [classify_dispatch(conn, event) for event in dispatch_events]
    category_counts: dict[str, int] = {}
    for item in classified:
        category = item["category"]
        category_counts[category] = category_counts.get(category, 0) + 1

    samples_by_category: dict[str, list[dict]] = {}
    for item in classified:
        bucket = samples_by_category.setdefault(item["category"], [])
        if len(bucket) < limit:
            bucket.append(item)

    return {
        "range": {
            "since_ms": since_ms,
            "until_ms": until_ms,
        },
        "dispatch_event_count": len(dispatch_events),
        "category_counts": category_counts,
        "samples_by_category": samples_by_category,
    }


def write_json(path: str, report: dict) -> None:
    if not path:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def write_markdown(path: str, report: dict) -> None:
    if not path:
        return
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Replay Dispatch Matching Diagnosis",
        "",
        f"- dispatch_event_count: `{report['dispatch_event_count']}`",
        f"- since_ms: `{report.get('range', {}).get('since_ms', 0)}`",
        f"- until_ms: `{report.get('range', {}).get('until_ms', 0)}`",
        "",
        "## Category Counts",
        "",
        "| category | count |",
        "| --- | ---: |",
    ]
    for category, count in sorted(report["category_counts"].items(), key=lambda item: item[1], reverse=True):
        lines.append(f"| {category} | {count} |")
    lines.append("")

    for category, samples in report["samples_by_category"].items():
        lines.extend([f"## {category}", ""])
        for item in samples[:20]:
            lines.extend(
                [
                    "---",
                    f"- group: `{item['group_name']}`",
                    f"- dispatch_sender: `{item['dispatch_sender']}`",
                    f"- notice_ms: `{item['notice_ms']}`",
                    f"- claims 5m/20m/60m: `{item['claim_count_5m']}/{item['claim_count_20m']}/{item['claim_count_60m']}`",
                    f"- driver/scope matches 5m: `{item['driver_match_count_5m']}/{item['scope_match_count_5m']}`",
                    f"- audit_reasons: `{', '.join(item['audit_reasons'])}`",
                    f"- order_resolution_counts: `{json.dumps(item.get('order_resolution_counts', {}), ensure_ascii=False)}`",
                    f"- nearest_claim_age_ms: `{item['nearest_claim_age_ms']}`",
                    f"- nearest_claim_status: `{item['nearest_claim_status']}`",
                    f"- nearest_claim_consumed_at_ms: `{item['nearest_claim_consumed_at_ms']}`",
                    f"- nearest_claim_driver: `{item['nearest_claim_driver']}`",
                    f"- nearest_order_resolution: `{item.get('nearest_order_resolution', '')}`",
                    f"- nearest_claim_keyword: `{item.get('nearest_claim_keyword', '')}`",
                    f"- nearest_candidate_count: `{item.get('nearest_candidate_count')}`",
                    f"- nearest_source_scoped_count: `{item.get('nearest_source_scoped_count')}`",
                    f"- nearest_keyword_match_count: `{item.get('nearest_keyword_match_count')}`",
                    f"- nearest_recent_unique_count: `{item.get('nearest_recent_unique_count')}`",
                    f"- nearest_candidate_samples: `{json.dumps(item.get('nearest_candidate_samples', []), ensure_ascii=False)}`",
                    f"- nearest_claim_text: {item['nearest_claim_text']}",
                    f"- notice_text: {item['notice_text']}",
                ]
            )
        lines.append("")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    args = parse_args()
    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    try:
        report = build_report(conn, args.limit, args.since_ms, args.until_ms)
    finally:
        conn.close()
    print(json.dumps(
        {
            "dispatch_event_count": report["dispatch_event_count"],
            "category_counts": report["category_counts"],
        },
        ensure_ascii=False,
        indent=2,
    ))
    write_json(args.out_json, report)
    write_markdown(args.out_md, report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
