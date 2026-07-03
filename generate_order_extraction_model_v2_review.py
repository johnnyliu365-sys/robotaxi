from __future__ import annotations

import argparse
import csv
import html
import json
import re
from pathlib import Path

from backend_order_decision import resolve_notification
from order_extraction_model_v2 import DEFAULT_CORRECTIONS, OrderExtractionModelV2, orders_to_dicts


DEFAULT_REVIEW_CSV = Path("runtime_exports") / "backend_order_decision_review_2026-06-30_simple.csv"


def norm(value: object) -> str:
    return re.sub(r"\s+", "", str(value or "")).lower()


def comparable_orders(orders: list[dict]) -> list[dict]:
    return [
        {
            "pickup": norm(order.get("pickup")),
            "dropoff": norm(order.get("dropoff")),
            "time": norm(order.get("time") or order.get("order_time")),
        }
        for order in orders
    ]


def parser_orders(raw: str, group: str) -> list[dict]:
    result = resolve_notification(raw, group, "")
    rows = []
    for order in result.get("orders") or []:
        rows.append(
            {
                "pickup": order.get("pickup") or "",
                "dropoff": order.get("dropoff") or "",
                "time": order.get("order_time") or "",
                "confidence": order.get("confidence"),
                "source": "parser",
            }
        )
    return rows


def display_orders(orders: list[dict]) -> str:
    if not orders:
        return "(無)"
    lines = []
    for index, order in enumerate(orders, 1):
        lines.append(
            f"{index}. 上車:{order.get('pickup') or '-'} / 下車:{order.get('dropoff') or '-'} / 時間:{order.get('time') or order.get('order_time') or '-'} / 來源:{order.get('source') or '-'}"
        )
    return "\n".join(lines)


def classify(parser_pred: list[dict], model_pred: list[dict]) -> str:
    model_sources = {str(order.get("source") or "") for order in model_pred}
    if "manual_correction_memory" in model_sources:
        return "人工校正"
    if comparable_orders(parser_pred) != comparable_orders(model_pred):
        return "模型差異"
    return "相同"


def build_rows(review_csv: Path, corrections_path: Path) -> list[dict]:
    model = OrderExtractionModelV2(corrections_path)
    rows = []
    with review_csv.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for source in reader:
            raw = source.get("原文") or ""
            group = source.get("群組") or ""
            parser_pred = parser_orders(raw, group)
            model_pred = orders_to_dicts(model.extract(raw, group))
            rows.append(
                {
                    "row_index": source.get("#") or "",
                    "time": source.get("時間") or "",
                    "group": group,
                    "raw": raw,
                    "parser_status": source.get("狀態") or "",
                    "parser": parser_pred,
                    "model": model_pred,
                    "category": classify(parser_pred, model_pred),
                }
            )
    return rows


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["row_index", "time", "category", "group", "raw", "parser", "model"],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "row_index": row["row_index"],
                    "time": row["time"],
                    "category": row["category"],
                    "group": row["group"],
                    "raw": row["raw"],
                    "parser": display_orders(row["parser"]),
                    "model": display_orders(row["model"]),
                }
            )


def write_html(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    counts = {}
    for row in rows:
        counts[row["category"]] = counts.get(row["category"], 0) + 1
    body_rows = []
    for row in rows:
        body_rows.append(
            f"""
            <tr class="{html.escape(row['category'])}">
              <td>{html.escape(str(row['row_index']))}</td>
              <td>{html.escape(str(row['time']))}</td>
              <td>{html.escape(row['category'])}</td>
              <td>{html.escape(row['group'])}</td>
              <td><pre>{html.escape(row['raw'])}</pre></td>
              <td><pre>{html.escape(display_orders(row['parser']))}</pre></td>
              <td><pre>{html.escape(display_orders(row['model']))}</pre></td>
            </tr>
            """
        )
    badges = "".join(f'<span class="pill">{html.escape(k)}: {v}</span>' for k, v in counts.items())
    page = f"""<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <title>Order Extraction Model v2 Review</title>
  <style>
    body {{ font-family: system-ui, "Microsoft JhengHei", sans-serif; margin: 20px; background: #f7f7f4; color: #111827; }}
    .pill {{ display: inline-block; margin: 4px 8px 4px 0; padding: 6px 9px; border: 1px solid #d1d5db; border-radius: 6px; background: white; }}
    table {{ border-collapse: collapse; width: 100%; table-layout: fixed; margin-top: 14px; }}
    th, td {{ border: 1px solid #d1d5db; padding: 8px; vertical-align: top; }}
    th {{ background: #111827; color: white; position: sticky; top: 0; }}
    pre {{ white-space: pre-wrap; word-break: break-word; font-family: inherit; margin: 0; line-height: 1.45; }}
    tr.人工校正 td:nth-child(3) {{ background: #dcfce7; font-weight: 700; }}
    tr.模型差異 td:nth-child(3) {{ background: #fef3c7; font-weight: 700; }}
    tr.相同 td:nth-child(3) {{ background: #e5e7eb; }}
  </style>
</head>
<body>
  <h1>Order Extraction Model v2 Review</h1>
  <div class="pill">total: {len(rows)}</div>
  {badges}
  <table>
    <thead><tr><th>#</th><th>時間</th><th>分類</th><th>群組</th><th>原文</th><th>Parser</th><th>Model v2</th></tr></thead>
    <tbody>{''.join(body_rows)}</tbody>
  </table>
</body>
</html>"""
    path.write_text(page, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--review-csv", default=str(DEFAULT_REVIEW_CSV))
    parser.add_argument("--corrections", default=str(DEFAULT_CORRECTIONS))
    parser.add_argument("--out-json", default="runtime_exports/order_extraction_model_v2_review.json")
    parser.add_argument("--out-csv", default="runtime_exports/order_extraction_model_v2_review.csv")
    parser.add_argument("--out-html", default="runtime_exports/order_extraction_model_v2_review.html")
    args = parser.parse_args()

    rows = build_rows(Path(args.review_csv), Path(args.corrections))
    Path(args.out_json).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out_json).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    write_csv(Path(args.out_csv), rows)
    write_html(Path(args.out_html), rows)
    counts = {}
    for row in rows:
        counts[row["category"]] = counts.get(row["category"], 0) + 1
    print(json.dumps({"total": len(rows), "counts": counts, "out_html": args.out_html}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
