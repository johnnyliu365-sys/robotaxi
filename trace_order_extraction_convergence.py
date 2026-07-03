from __future__ import annotations

import argparse
import html
import json
from pathlib import Path

from backend_order_decision import resolve_notification
from evaluate_order_extraction_model_v2 import score
from order_extraction_model_v2 import DEFAULT_CORRECTIONS, OrderExtractionModelV2, orders_to_dicts, read_jsonl
from order_extraction_rules import get_order_extraction_rules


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


def matched_no_order_rules(raw: str) -> list[str]:
    rules = get_order_extraction_rules(force_reload=True)
    value = str(raw or "")
    return [rule.id for rule in rules.no_order_patterns if rule.compiled.search(value)]


def display_orders(orders: list[dict]) -> str:
    if not orders:
        return "(無)"
    lines = []
    for index, order in enumerate(orders, 1):
        lines.append(
            f"{index}. 上車:{order.get('pickup') or '-'} / 下車:{order.get('dropoff') or '-'} / 時間:{order.get('time') or order.get('order_time') or '-'} / 來源:{order.get('source') or '-'}"
        )
    return "\n".join(lines)


def classify(row: dict, parser_score: dict, rules_score: dict, memory_score: dict, rules_pred: list[dict], memory_pred: list[dict]) -> str:
    raw = row.get("raw") or ""
    if not row.get("expected_orders") and matched_no_order_rules(raw):
        return "資料規則:no_order"
    memory_sources = {str(order.get("source") or "") for order in memory_pred}
    if "manual_correction_memory" in memory_sources and memory_score["exact"] and not rules_score["exact"]:
        return "人工記憶:correction"
    rules_sources = {str(order.get("source") or "") for order in rules_pred}
    if "data_rules" in rules_sources and rules_score["exact"]:
        return "資料規則:field_rules"
    if parser_score["exact"]:
        return "Parser已收斂"
    if memory_score["exact"]:
        return "人工記憶:correction"
    return "未收斂"


def build_payload(corrections_path: Path, source_filter: str = "") -> dict:
    rows = []
    parser_exact = 0
    rules_exact = 0
    memory_exact = 0
    model_rules = OrderExtractionModelV2(corrections_path, use_memory=False)
    model_memory = OrderExtractionModelV2(corrections_path, use_memory=True)

    for row in read_jsonl(corrections_path):
        if source_filter and source_filter not in str(row.get("source") or "") and source_filter not in str(row.get("id") or ""):
            continue
        raw = row.get("raw") or ""
        group = row.get("group") or ""
        expected = row.get("expected_orders") or []
        parser_pred = parser_orders(raw, group)
        rules_pred = orders_to_dicts(model_rules.extract(raw, group))
        memory_pred = orders_to_dicts(model_memory.extract(raw, group))
        parser_score = score(parser_pred, expected)
        rules_score = score(rules_pred, expected)
        memory_score = score(memory_pred, expected)
        parser_exact += int(parser_score["exact"])
        rules_exact += int(rules_score["exact"])
        memory_exact += int(memory_score["exact"])
        rows.append(
            {
                "id": row.get("id"),
                "source": row.get("source"),
                "time": row.get("time"),
                "group": row.get("group"),
                "raw": raw,
                "expected": expected,
                "no_order_rule_ids": matched_no_order_rules(raw),
                "parser": parser_pred,
                "rules_model": rules_pred,
                "memory_model": memory_pred,
                "parser_score": parser_score,
                "rules_score": rules_score,
                "memory_score": memory_score,
                "convergence": classify(row, parser_score, rules_score, memory_score, rules_pred, memory_pred),
            }
        )

    counts: dict[str, int] = {}
    for row in rows:
        counts[row["convergence"]] = counts.get(row["convergence"], 0) + 1

    total = len(rows)
    return {
        "corrections": str(corrections_path),
        "source_filter": source_filter,
        "total": total,
        "parser_exact": parser_exact,
        "rules_exact": rules_exact,
        "memory_exact": memory_exact,
        "parser_exact_rate": parser_exact / max(total, 1),
        "rules_exact_rate": rules_exact / max(total, 1),
        "memory_exact_rate": memory_exact / max(total, 1),
        "convergence_counts": counts,
        "rows": rows,
    }


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def write_html(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    count_badges = "".join(
        f'<span class="pill">{html.escape(k)}: {v}</span>'
        for k, v in payload["convergence_counts"].items()
    )
    body = []
    for row in payload["rows"]:
        body.append(
            f"""
            <tr>
              <td>{html.escape(str(row.get('time') or ''))}</td>
              <td>{html.escape(str(row.get('convergence') or ''))}</td>
              <td>{html.escape(str(row.get('id') or ''))}</td>
              <td><pre>{html.escape(str(row.get('raw') or ''))}</pre></td>
              <td><pre>{html.escape(display_orders(row.get('expected') or []))}</pre></td>
              <td><pre>{html.escape(display_orders(row.get('parser') or []))}</pre></td>
              <td><pre>{html.escape(display_orders(row.get('rules_model') or []))}</pre></td>
              <td><pre>{html.escape(', '.join(row.get('no_order_rule_ids') or []))}</pre></td>
            </tr>
            """
        )
    page = f"""<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <title>Order Extraction Convergence Trace</title>
  <style>
    body {{ font-family: system-ui, "Microsoft JhengHei", sans-serif; margin: 20px; background: #f7f7f4; color: #111827; }}
    .pill {{ display: inline-block; margin: 4px 8px 4px 0; padding: 6px 9px; border: 1px solid #d1d5db; border-radius: 6px; background: white; }}
    table {{ border-collapse: collapse; width: 100%; table-layout: fixed; margin-top: 14px; }}
    th, td {{ border: 1px solid #d1d5db; padding: 8px; vertical-align: top; }}
    th {{ background: #111827; color: white; position: sticky; top: 0; }}
    pre {{ white-space: pre-wrap; word-break: break-word; font-family: inherit; margin: 0; line-height: 1.45; }}
    td:nth-child(1) {{ width: 120px; }}
    td:nth-child(2) {{ width: 140px; font-weight: 700; }}
    td:nth-child(3) {{ width: 170px; }}
  </style>
</head>
<body>
  <h1>Order Extraction Convergence Trace</h1>
  <div class="pill">total: {payload['total']}</div>
  <div class="pill">parser exact: {payload['parser_exact']} ({payload['parser_exact_rate']:.3f})</div>
  <div class="pill">data-rules exact: {payload['rules_exact']} ({payload['rules_exact_rate']:.3f})</div>
  <div class="pill">memory exact: {payload['memory_exact']} ({payload['memory_exact_rate']:.3f})</div>
  {count_badges}
  <table>
    <thead><tr><th>時間</th><th>收斂方式</th><th>ID</th><th>原文</th><th>期望</th><th>Parser</th><th>資料規則模型</th><th>命中 no-order</th></tr></thead>
    <tbody>{''.join(body)}</tbody>
  </table>
</body>
</html>"""
    path.write_text(page, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corrections", default=str(DEFAULT_CORRECTIONS))
    parser.add_argument("--source-filter", default="")
    parser.add_argument("--out-json", default="runtime_exports/order_extraction_convergence_trace.json")
    parser.add_argument("--out-html", default="runtime_exports/order_extraction_convergence_trace.html")
    args = parser.parse_args()

    payload = build_payload(Path(args.corrections), args.source_filter)
    write_json(Path(args.out_json), payload)
    write_html(Path(args.out_html), payload)
    print(
        json.dumps(
            {
                "total": payload["total"],
                "parser_exact_rate": payload["parser_exact_rate"],
                "rules_exact_rate": payload["rules_exact_rate"],
                "memory_exact_rate": payload["memory_exact_rate"],
                "convergence_counts": payload["convergence_counts"],
                "out_json": args.out_json,
                "out_html": args.out_html,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
