from __future__ import annotations

import argparse
import csv
import html
import json
import re
from pathlib import Path

from backend_order_decision import resolve_notification
from order_extraction_model_v2 import DEFAULT_CORRECTIONS, OrderExtractionModelV2, read_jsonl, orders_to_dicts


def norm(value: object) -> str:
    return re.sub(r"\s+", "", str(value or "")).lower()


def normalize_orders(orders: list[dict]) -> list[dict]:
    result = []
    for order in orders:
        result.append(
            {
                "pickup": norm(order.get("pickup")),
                "dropoff": norm(order.get("dropoff")),
                "time": norm(order.get("time") or order.get("order_time")),
            }
        )
    return result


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


def score(predicted: list[dict], expected: list[dict]) -> dict:
    pred = normalize_orders(predicted)
    exp = normalize_orders(expected)
    exact = pred == exp
    expected_fields = 0
    matched_fields = 0
    for i, expected_order in enumerate(exp):
        predicted_order = pred[i] if i < len(pred) else {}
        for field in ("pickup", "dropoff", "time"):
            if expected_order.get(field):
                expected_fields += 1
                if predicted_order.get(field) == expected_order.get(field):
                    matched_fields += 1
    return {
        "exact": exact,
        "expected_fields": expected_fields,
        "matched_fields": matched_fields,
        "field_rate": matched_fields / max(expected_fields, 1),
    }


def display_orders(orders: list[dict]) -> str:
    if not orders:
        return "(無)"
    lines = []
    for index, order in enumerate(orders, 1):
        lines.append(
            f"{index}. 上車:{order.get('pickup') or '-'} / 下車:{order.get('dropoff') or '-'} / 時間:{order.get('time') or order.get('order_time') or '-'}"
        )
    return "\n".join(lines)


def evaluate(corrections_path: Path, use_memory: bool = True) -> dict:
    rows = read_jsonl(corrections_path)
    model = OrderExtractionModelV2(corrections_path, use_memory=use_memory)
    results = []
    parser_exact = 0
    model_exact = 0
    parser_field_total = 0
    parser_field_matched = 0
    model_field_total = 0
    model_field_matched = 0

    for row in rows:
        raw = row.get("raw") or ""
        expected = row.get("expected_orders") or []
        group = row.get("group") or ""
        parser_pred = parser_orders(raw, group)
        model_pred = orders_to_dicts(model.extract(raw, group))
        parser_score = score(parser_pred, expected)
        model_score = score(model_pred, expected)

        parser_exact += int(parser_score["exact"])
        model_exact += int(model_score["exact"])
        parser_field_total += parser_score["expected_fields"]
        parser_field_matched += parser_score["matched_fields"]
        model_field_total += model_score["expected_fields"]
        model_field_matched += model_score["matched_fields"]

        results.append(
            {
                "id": row.get("id"),
                "row_index": row.get("row_index"),
                "time": row.get("time"),
                "raw": raw,
                "expected": expected,
                "parser": parser_pred,
                "model": model_pred,
                "parser_score": parser_score,
                "model_score": model_score,
                "winner": winner(parser_score, model_score),
            }
        )

    total = len(rows)
    return {
        "corrections": str(corrections_path),
        "use_memory": use_memory,
        "total": total,
        "parser_exact": parser_exact,
        "model_exact": model_exact,
        "parser_exact_rate": parser_exact / max(total, 1),
        "model_exact_rate": model_exact / max(total, 1),
        "parser_field_rate": parser_field_matched / max(parser_field_total, 1),
        "model_field_rate": model_field_matched / max(model_field_total, 1),
        "results": results,
    }


def winner(parser_score: dict, model_score: dict) -> str:
    if model_score["exact"] and not parser_score["exact"]:
        return "模型較好"
    if parser_score["exact"] and not model_score["exact"]:
        return "Parser較好"
    if model_score["field_rate"] > parser_score["field_rate"]:
        return "模型較好"
    if parser_score["field_rate"] > model_score["field_rate"]:
        return "Parser較好"
    return "相同"


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_csv(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["row_index", "time", "winner", "raw", "expected", "parser", "model"],
        )
        writer.writeheader()
        for row in payload["results"]:
            writer.writerow(
                {
                    "row_index": row["row_index"],
                    "time": row["time"],
                    "winner": row["winner"],
                    "raw": row["raw"],
                    "expected": display_orders(row["expected"]),
                    "parser": display_orders(row["parser"]),
                    "model": display_orders(row["model"]),
                }
            )


def write_html(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for row in payload["results"]:
        rows.append(
            f"""
            <tr class="{html.escape(row['winner'])}">
              <td>{html.escape(str(row['row_index']))}</td>
              <td>{html.escape(str(row['time']))}</td>
              <td>{html.escape(row['winner'])}</td>
              <td><pre>{html.escape(row['raw'])}</pre></td>
              <td><pre>{html.escape(display_orders(row['expected']))}</pre></td>
              <td><pre>{html.escape(display_orders(row['parser']))}</pre></td>
              <td><pre>{html.escape(display_orders(row['model']))}</pre></td>
            </tr>
            """
        )
    page = f"""<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <title>Order Extraction Model v2 Evaluation</title>
  <style>
    body {{ font-family: system-ui, "Microsoft JhengHei", sans-serif; margin: 20px; background: #f7f7f4; color: #111827; }}
    .pill {{ display: inline-block; margin: 4px 8px 4px 0; padding: 6px 9px; border: 1px solid #d1d5db; border-radius: 6px; background: white; }}
    table {{ border-collapse: collapse; width: 100%; table-layout: fixed; margin-top: 14px; }}
    th, td {{ border: 1px solid #d1d5db; padding: 8px; vertical-align: top; }}
    th {{ background: #111827; color: white; }}
    pre {{ white-space: pre-wrap; word-break: break-word; font-family: inherit; margin: 0; line-height: 1.45; }}
    tr.模型較好 td:nth-child(3) {{ background: #dcfce7; font-weight: 700; }}
    tr.Parser較好 td:nth-child(3) {{ background: #fee2e2; font-weight: 700; }}
    tr.相同 td:nth-child(3) {{ background: #e5e7eb; }}
  </style>
</head>
<body>
  <h1>Order Extraction Model v2 Evaluation</h1>
  <div class="pill">total: {payload['total']}</div>
  <div class="pill">parser exact: {payload['parser_exact']} ({payload['parser_exact_rate']:.3f})</div>
  <div class="pill">model exact: {payload['model_exact']} ({payload['model_exact_rate']:.3f})</div>
  <div class="pill">parser field: {payload['parser_field_rate']:.3f}</div>
  <div class="pill">model field: {payload['model_field_rate']:.3f}</div>
  <table>
    <thead><tr><th>#</th><th>時間</th><th>勝出</th><th>原文</th><th>標準答案</th><th>Parser</th><th>Model v2</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
</body>
</html>"""
    path.write_text(page, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corrections", default=str(DEFAULT_CORRECTIONS))
    parser.add_argument("--out-json", default="runtime_exports/order_extraction_model_v2_eval.json")
    parser.add_argument("--out-csv", default="runtime_exports/order_extraction_model_v2_eval.csv")
    parser.add_argument("--out-html", default="runtime_exports/order_extraction_model_v2_eval.html")
    parser.add_argument("--no-memory", action="store_true", help="Disable exact manual correction memory and evaluate template/fallback behavior.")
    args = parser.parse_args()

    payload = evaluate(Path(args.corrections), use_memory=not args.no_memory)
    write_json(Path(args.out_json), payload)
    write_csv(Path(args.out_csv), payload)
    write_html(Path(args.out_html), payload)
    print(
        json.dumps(
            {
                "total": payload["total"],
                "parser_exact_rate": payload["parser_exact_rate"],
                "model_exact_rate": payload["model_exact_rate"],
                "parser_field_rate": payload["parser_field_rate"],
                "model_field_rate": payload["model_field_rate"],
                "out_html": args.out_html,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
