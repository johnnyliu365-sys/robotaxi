from __future__ import annotations

import argparse
import csv
import html
import json
import re
from collections import Counter
from pathlib import Path

from backend_order_decision import resolve_notification
from report_reconstruction_model import ParserResult, reconstruct_from_content


DEFAULT_REVIEW_CSV = Path("runtime_exports") / "backend_order_decision_review_2026-06-30_simple.csv"


def compact(value: object) -> str:
    return re.sub(r"\s+", "", str(value or "")).lower()


def has_junk(value: str) -> bool:
    return bool(re.search(r"我要叫車|\[P_TAG\]|\[D_TAG\]|這裡上車|這裡下車|上車[:：]|下車[:：]", value or ""))


def first_parser_order(raw: str, group: str) -> dict:
    result = resolve_notification(raw, group, "")
    orders = result.get("orders") or []
    if not orders:
        return {}
    return orders[0]


def reconstruction_order(raw: str) -> dict:
    try:
        row = reconstruct_from_content(raw, ParserResult())
    except Exception as exc:
        return {"error": str(exc)}
    return {
        "is_order": row.is_order,
        "pickup": row.pickup,
        "dropoff": row.dropoff,
        "time_text": row.time_text,
        "remarks": row.remarks,
        "confidence": row.confidence,
        "order_type": row.order_type,
        "reason": row.reason,
        "parser_error_type": row.parser_error_type,
    }


def summarize(order: dict, model: bool = False) -> str:
    if not order:
        return "(無訂單)"
    pickup = order.get("pickup") or ""
    dropoff = order.get("dropoff") or ""
    time_text = order.get("time_text") if model else order.get("order_time")
    status = order.get("order_type") or ""
    conf = order.get("confidence")
    parts = [
        f"上車: {pickup or '-'}",
        f"下車: {dropoff or '-'}",
        f"時間: {time_text or '-'}",
        f"類型: {status or '-'}",
    ]
    if conf is not None:
        parts.append(f"信心: {conf}")
    return "\n".join(parts)


def classify(parser_order: dict, model_order: dict) -> str:
    pp = parser_order.get("pickup") or ""
    pd = parser_order.get("dropoff") or ""
    mp = model_order.get("pickup") or ""
    md = model_order.get("dropoff") or ""
    parser_has = bool(pp or pd)
    model_has = bool(mp or md)
    parser_complete = bool(pp and pd)
    model_complete = bool(mp and md)
    parser_junk = has_junk(pp) or has_junk(pd)
    model_junk = has_junk(mp) or has_junk(md)

    if parser_complete and model_complete and compact(pp) == compact(mp) and compact(pd) == compact(md):
        return "差異小"
    if model_complete and (not parser_complete or parser_junk) and not model_junk:
        return "模型可能較好"
    if parser_complete and (not model_complete or model_junk) and not parser_junk:
        return "Parser較好"
    if parser_has and not model_has:
        return "Parser較好"
    if model_has and not parser_has:
        return "模型可能較好"
    if parser_junk or model_junk or (parser_has and model_has):
        return "兩者需人工"
    return "差異小"


def build_payload(review_csv: Path, limit: int) -> dict:
    rows = []
    with review_csv.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        for source in reader:
            if len(source) < 6:
                continue
            index, time_text, group, raw, previous_parsed, previous_status = source[:6]
            parser_order = first_parser_order(raw, group)
            model_order = reconstruction_order(raw)
            category = classify(parser_order, model_order)
            rows.append(
                {
                    "index": index,
                    "time": time_text,
                    "group": group,
                    "raw": raw,
                    "previous_parsed": previous_parsed,
                    "previous_status": previous_status,
                    "parser": parser_order,
                    "model": model_order,
                    "parser_summary": summarize(parser_order),
                    "model_summary": summarize(model_order, model=True),
                    "category": category,
                }
            )
    counts = Counter(row["category"] for row in rows)
    interesting = [
        row
        for row in rows
        if row["category"] in {"模型可能較好", "兩者需人工"}
        or has_junk((row["parser"] or {}).get("pickup", ""))
        or has_junk((row["parser"] or {}).get("dropoff", ""))
    ]
    return {
        "source": str(review_csv),
        "total": len(rows),
        "category_counts": dict(counts),
        "interesting_count": len(interesting),
        "rows": interesting[:limit],
    }


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_csv(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["index", "time", "category", "group", "raw", "parser_summary", "model_summary"]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for row in payload["rows"]:
            writer.writerow({field: row.get(field, "") for field in fields})


def write_html(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cards = []
    for row in payload["rows"]:
        cards.append(
            f"""
            <tr class="{html.escape(row['category'])}">
              <td>{html.escape(str(row['index']))}</td>
              <td>{html.escape(str(row['time']))}</td>
              <td>{html.escape(str(row['category']))}</td>
              <td><pre>{html.escape(str(row['raw']))}</pre></td>
              <td><pre>{html.escape(str(row['parser_summary']))}</pre></td>
              <td><pre>{html.escape(str(row['model_summary']))}</pre></td>
            </tr>
            """
        )
    count_rows = "".join(
        f"<span class=\"pill\">{html.escape(k)}: {v}</span>"
        for k, v in payload["category_counts"].items()
    )
    page = f"""<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <title>Parser vs Reconstruction Review</title>
  <style>
    body {{ font-family: system-ui, "Microsoft JhengHei", sans-serif; margin: 20px; background: #f7f7f4; color: #111827; }}
    header {{ position: sticky; top: 0; background: #f7f7f4; padding-bottom: 12px; border-bottom: 1px solid #ddd; }}
    .pill {{ display: inline-block; margin: 4px 6px 4px 0; padding: 6px 9px; border: 1px solid #d1d5db; background: #fff; border-radius: 6px; }}
    table {{ border-collapse: collapse; width: 100%; margin-top: 14px; table-layout: fixed; }}
    th, td {{ border: 1px solid #d1d5db; vertical-align: top; padding: 8px; }}
    th {{ background: #111827; color: #fff; position: sticky; top: 92px; }}
    td:nth-child(1) {{ width: 56px; }}
    td:nth-child(2) {{ width: 96px; }}
    td:nth-child(3) {{ width: 120px; font-weight: 700; }}
    pre {{ white-space: pre-wrap; word-break: break-word; margin: 0; line-height: 1.45; font-family: inherit; }}
    tr.模型可能較好 td:nth-child(3) {{ background: #dcfce7; }}
    tr.Parser較好 td:nth-child(3) {{ background: #e0f2fe; }}
    tr.兩者需人工 td:nth-child(3) {{ background: #fee2e2; }}
  </style>
</head>
<body>
  <header>
    <h1>Parser vs Reconstruction Review</h1>
    <div class="pill">總筆數: {payload['total']}</div>
    <div class="pill">需看筆數: {payload['interesting_count']}</div>
    {count_rows}
  </header>
  <table>
    <thead>
      <tr><th>#</th><th>時間</th><th>判斷</th><th>原文</th><th>Parser</th><th>重建模型</th></tr>
    </thead>
    <tbody>{''.join(cards)}</tbody>
  </table>
</body>
</html>
"""
    path.write_text(page, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--review-csv", default=str(DEFAULT_REVIEW_CSV))
    parser.add_argument("--out-html", default="runtime_exports/parser_model_compare_2026-06-30.html")
    parser.add_argument("--out-csv", default="runtime_exports/parser_model_compare_2026-06-30.csv")
    parser.add_argument("--out-json", default="runtime_exports/parser_model_compare_2026-06-30.json")
    parser.add_argument("--limit", type=int, default=220)
    args = parser.parse_args()

    payload = build_payload(Path(args.review_csv), args.limit)
    write_json(Path(args.out_json), payload)
    write_csv(Path(args.out_csv), payload)
    write_html(Path(args.out_html), payload)
    print(json.dumps({k: payload[k] for k in ("total", "category_counts", "interesting_count")}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
