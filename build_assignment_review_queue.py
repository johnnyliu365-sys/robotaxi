from __future__ import annotations

import argparse
import csv
import html
import json
from pathlib import Path


REVIEW_CATEGORIES = {
    "AMBIGUOUS": 1,
    "OTHER": 2,
    "NO_DISPATCHER_SCOPED_CLAIM": 3,
    "NO_RECENT_UNIQUE_CLAIM": 4,
}

CATEGORY_ZH = {
    "AMBIGUOUS": "多候選，無法唯一掛單",
    "OTHER": "其他未分類",
    "NO_DISPATCHER_SCOPED_CLAIM": "找不到同派單員搶單",
    "NO_RECENT_UNIQUE_CLAIM": "找不到近期唯一搶單",
    "CANCEL_CHANGE_OR_REMINDER": "取消/改單/提醒，非派出",
    "CORRELATED_AND_CONSUMED": "已成功掛單",
}

AUDIT_REASON_ZH = {
    "dispatch_mention_no_recent_unique_claim": "派單回標前找不到近期唯一搶單",
    "dispatch_mention_no_dispatcher_scoped_claim": "有搶單但派單員不一致",
    "dispatch_mention_cancel_change_or_reminder": "取消/改單/提醒訊息",
    "dispatch_mention_correlated_to_unique_claim": "已對上唯一搶單並掛單",
    "dispatch_mention_matched_non_active_order": "對到非 active 訂單",
    "dispatch_mention_user_tag_no_recent_claim_attempt": "標記使用者但沒有近期搶單",
    "dispatch_mention_user_tag_after_claim_attempt": "使用者搶單後被標記",
}

HUMAN_LABEL_HINT_ZH = "人工標記：真派出 / 搶單 / 客下車資 / 改單取消 / 聊天 / 需要上下文"
CONTEXT_EDGE_RISK_WINDOW_MS = 20 * 60_000


def main() -> int:
    parser = argparse.ArgumentParser(description="Build compact assignment review queue. No Markdown output.")
    parser.add_argument("--input-json", default="runtime_exports_from_a/assignment_success_20260614_v2.json")
    parser.add_argument("--out-json", default="runtime_exports_from_a/assignment_review_queue.json")
    parser.add_argument("--out-csv", default="runtime_exports_from_a/assignment_review_queue.csv")
    parser.add_argument("--out-html", default="runtime_exports_from_a/assignment_review_queue.html")
    parser.add_argument("--include-cancel", action="store_true")
    args = parser.parse_args()

    source = json.loads(Path(args.input_json).read_text(encoding="utf-8"))
    rows = annotate_edge_risk(
        build_rows(source, include_cancel=args.include_cancel),
        source.get("observation", {}) or {},
    )
    payload = {
        "source": args.input_json,
        "summary": {
            "requested_since_time_tpe": source.get("observation", {}).get("requested_since_time_tpe"),
            "requested_until_time_tpe": source.get("observation", {}).get("requested_until_time_tpe"),
            "observed_first_time_tpe": source.get("observation", {}).get("observed_first_time_tpe"),
            "observed_last_time_tpe": source.get("observation", {}).get("observed_last_time_tpe"),
            "active_observation_minutes": source.get("observation", {}).get("active_observation_minutes"),
            "coverage_ratio": source.get("observation", {}).get("coverage_ratio"),
            "left_truncation_risk": source.get("observation", {}).get("left_truncation_risk"),
            "right_truncation_risk": source.get("observation", {}).get("right_truncation_risk"),
            "left_gap_minutes": source.get("observation", {}).get("left_gap_minutes"),
            "right_gap_minutes": source.get("observation", {}).get("right_gap_minutes"),
            "raw_event_count": source.get("dedup_dispatch", {}).get("raw_event_count"),
            "unique_cluster_count": source.get("dedup_dispatch", {}).get("unique_cluster_count"),
            "success_cluster_count": source.get("dedup_dispatch", {}).get("success_cluster_count"),
            "unique_success_rate": source.get("dedup_dispatch", {}).get("unique_success_rate"),
            "category_counts": source.get("dedup_dispatch", {}).get("category_counts", {}),
            "review_row_count": len(rows),
        },
        "rows": rows,
    }
    write_json(args.out_json, payload)
    write_csv(args.out_csv, rows)
    write_html(args.out_html, payload)
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))
    return 0


def annotate_edge_risk(rows: list[dict], observation: dict) -> list[dict]:
    observed_first_ms = observation.get("observed_first_ms")
    observed_last_ms = observation.get("observed_last_ms")
    for row in rows:
        first_ms = to_int(row.get("first_ms"))
        risks = []
        if observed_first_ms and first_ms and first_ms <= int(observed_first_ms) + CONTEXT_EDGE_RISK_WINDOW_MS:
            risks.append("左截斷風險：前面可能有搶單/訂單上下文未收進來")
        if observed_last_ms and first_ms and first_ms >= int(observed_last_ms) - CONTEXT_EDGE_RISK_WINDOW_MS:
            risks.append("右截斷風險：後續確認/取消可能未收進來")
        row["context_edge_risk_zh"] = "；".join(risks) if risks else "無"
        row["context_edge_risk"] = ",".join(
            [
                "LEFT" if risk.startswith("左") else "RIGHT"
                for risk in risks
            ]
        )
    return rows


def to_int(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def build_rows(source: dict, include_cancel: bool) -> list[dict]:
    samples = source.get("dedup_dispatch", {}).get("samples_by_category", {}) or {}
    rows = []
    for category, items in samples.items():
        if category == "CORRELATED_AND_CONSUMED":
            continue
        if category == "CANCEL_CHANGE_OR_REMINDER" and not include_cancel:
            continue
        if category not in REVIEW_CATEGORIES and category != "CANCEL_CHANGE_OR_REMINDER":
            priority = 9
        else:
            priority = REVIEW_CATEGORIES.get(category, 8)
        for item in items:
            rows.append(
                {
                    "priority": priority,
                    "category": category,
                    "category_zh": CATEGORY_ZH.get(category, category),
                    "first_time_tpe": item.get("first_time_tpe", ""),
                    "last_time_tpe": item.get("last_time_tpe", ""),
                    "first_ms": item.get("first_ms", ""),
                    "last_ms": item.get("last_ms", ""),
                    "group_name": item.get("group_name", ""),
                    "dispatcher": item.get("sender_display_name", ""),
                    "notice_text": item.get("notice_text", ""),
                    "duplicate_count": item.get("count", 1),
                    "audit_reasons": ", ".join(item.get("audit_reasons") or []),
                    "audit_reasons_zh": translate_audit_reasons(item.get("audit_reasons") or []),
                    "human_label": "",
                    "human_notes": "",
                }
            )
    rows.sort(key=lambda row: (row["priority"], row["category"], row["group_name"], row["dispatcher"], row["notice_text"]))
    return rows


def write_json(path: str, payload: dict) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_csv(path: str, rows: list[dict]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "priority",
        "category_zh",
        "category",
        "first_time_tpe",
        "last_time_tpe",
        "first_ms",
        "last_ms",
        "context_edge_risk_zh",
        "context_edge_risk",
        "group_name",
        "dispatcher",
        "notice_text",
        "duplicate_count",
        "audit_reasons_zh",
        "audit_reasons",
        "human_label",
        "human_notes",
    ]
    with target.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def write_html(path: str, payload: dict) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    cards = []
    for index, row in enumerate(payload["rows"], start=1):
        notice = html.escape(str(row["notice_text"]))
        cards.append(
            f"""
            <article class="card p{row['priority']}">
              <div class="top"><strong>#{index} P{row['priority']} {html.escape(row['category_zh'])}</strong><span>重複={html.escape(str(row['duplicate_count']))}</span></div>
              <div class="time">時間={html.escape(str(row.get('first_time_tpe') or ''))}　ms={html.escape(str(row.get('first_ms') or ''))}</div>
              <div class="risk">截斷={html.escape(str(row.get('context_edge_risk_zh') or '無'))}</div>
              <div class="meta">原分類={html.escape(str(row['category']))}</div>
              <div class="meta">group={html.escape(str(row['group_name']))}</div>
              <div class="meta">派單員={html.escape(str(row['dispatcher']))}</div>
              <div class="meta">原因={html.escape(str(row['audit_reasons_zh']))}</div>
              <div class="meta">audit={html.escape(str(row['audit_reasons']))}</div>
              <pre>{notice}</pre>
              <div class="hint">{HUMAN_LABEL_HINT_ZH}</div>
            </article>
            """
        )
    summary = payload["summary"]
    left_risk = "有" if summary.get("left_truncation_risk") else "無"
    right_risk = "有" if summary.get("right_truncation_risk") else "無"
    page = f"""<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <title>Robotaxi Assignment Review Queue</title>
  <style>
    body {{ font-family: system-ui, "Microsoft JhengHei", sans-serif; margin: 24px; background: #f7f7f4; color: #1f2933; }}
    header {{ position: sticky; top: 0; background: #f7f7f4; border-bottom: 1px solid #ddd; padding-bottom: 12px; }}
    .stats {{ display: flex; flex-wrap: wrap; gap: 10px; }}
    .pill {{ background: #fff; border: 1px solid #ddd; border-radius: 6px; padding: 8px 10px; }}
    .card {{ background: #fff; border: 1px solid #d8d8d8; border-left: 6px solid #999; border-radius: 6px; padding: 12px; margin: 12px 0; }}
    .p1 {{ border-left-color: #b91c1c; }}
    .p2 {{ border-left-color: #c2410c; }}
    .p3 {{ border-left-color: #a16207; }}
    .p4 {{ border-left-color: #2563eb; }}
    .top {{ display: flex; justify-content: space-between; gap: 12px; }}
    .time {{ margin-top: 6px; font-weight: 700; }}
    .risk {{ margin-top: 6px; color: #9a3412; font-weight: 700; }}
    .meta, .hint {{ color: #52616f; font-size: 13px; margin-top: 5px; }}
    pre {{ white-space: pre-wrap; word-break: break-word; background: #fafafa; border: 1px solid #eee; padding: 10px; border-radius: 4px; line-height: 1.5; }}
  </style>
</head>
<body>
  <header>
    <h1>Assignment Review Queue</h1>
    <div class="stats">
      <div class="pill">unique clusters: {summary.get('unique_cluster_count')}</div>
      <div class="pill">成功掛單: {summary.get('success_cluster_count')}</div>
      <div class="pill">成功率: {float(summary.get('unique_success_rate') or 0):.4f}</div>
      <div class="pill">需審核: {summary.get('review_row_count')}</div>
      <div class="pill">有效觀測: {summary.get('active_observation_minutes')} 分鐘</div>
      <div class="pill">查詢起: {html.escape(str(summary.get('requested_since_time_tpe') or ''))}</div>
      <div class="pill">查詢迄: {html.escape(str(summary.get('requested_until_time_tpe') or ''))}</div>
      <div class="pill">起: {html.escape(str(summary.get('observed_first_time_tpe') or ''))}</div>
      <div class="pill">迄: {html.escape(str(summary.get('observed_last_time_tpe') or ''))}</div>
      <div class="pill">左截斷: {left_risk} / gap={summary.get('left_gap_minutes')}</div>
      <div class="pill">右截斷: {right_risk} / gap={summary.get('right_gap_minutes')}</div>
    </div>
  </header>
  <main>{''.join(cards)}</main>
</body>
</html>
"""
    target.write_text(page, encoding="utf-8")


def translate_audit_reasons(reasons: list[str]) -> str:
    translated = []
    for reason in reasons:
        value = str(reason or "")
        if value.startswith("dispatch_mention_ambiguous_claims"):
            translated.append("多筆搶單候選，無法唯一確認")
        elif value.startswith("dispatch_mention_unique_recent_order_ambiguous"):
            translated.append("近期訂單候選過多")
        else:
            translated.append(AUDIT_REASON_ZH.get(value, value))
    return "；".join(dict.fromkeys(translated))


if __name__ == "__main__":
    raise SystemExit(main())
