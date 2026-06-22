import argparse
import csv
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path


ACTIONABLE = [
    "SCOPE_MATCHED_SHOULD_CONSUME",
    "SCOPE_MATCHED_ORDER_NOT_RESOLVED",
    "DRIVER_MATCHED_DISPATCHER_SCOPE_FAILED",
    "MATCHED_NON_ACTIVE_ORDER",
    "AMBIGUOUS_AFTER_MATCH",
]

CATEGORY_ZH = {
    "SCOPE_MATCHED_SHOULD_CONSUME": "派單員/司機已對上但未掛單",
    "SCOPE_MATCHED_ORDER_NOT_RESOLVED": "派單員/司機已對上但訂單沒解析到",
    "DRIVER_MATCHED_DISPATCHER_SCOPE_FAILED": "司機對上但派單員範圍失敗",
    "MATCHED_NON_ACTIVE_ORDER": "對到非可用訂單",
    "AMBIGUOUS_AFTER_MATCH": "對上後仍多候選",
}


def local_time_from_ms(value):
    if value is None:
        return ""
    try:
        return datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc).astimezone(
            timezone(timedelta(hours=8))
        ).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return ""


def clean(value):
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value).replace("\r", " ").replace("\n", " ").strip()


def pick(row, key, default=""):
    return row.get(key, default)


def flatten(row):
    samples = pick(row, "nearest_candidate_samples", []) or []
    sample_text = ""
    if samples:
        sample_text = " | ".join(
            f"{clean(s.get('pickup_text'))}->{clean(s.get('dropoff_text'))}({clean(s.get('state'))})"
            for s in samples[:3]
            if isinstance(s, dict)
        )
    return {
        "分類": CATEGORY_ZH.get(pick(row, "category"), pick(row, "category")),
        "分類代碼": pick(row, "category"),
        "時間": local_time_from_ms(pick(row, "notice_ms")),
        "群組": clean(pick(row, "group_name")),
        "派單員": clean(pick(row, "dispatch_sender")),
        "派單訊息": clean(pick(row, "notice_text")),
        "5分claim數": pick(row, "claim_count_5m", 0),
        "5分司機命中": pick(row, "driver_match_count_5m", 0),
        "5分scope命中": pick(row, "scope_match_count_5m", 0),
        "audit": clean(pick(row, "audit_reasons", [])),
        "最近claim司機": clean(pick(row, "nearest_claim_driver")),
        "最近claim年齡ms": pick(row, "nearest_claim_age_ms"),
        "最近claim狀態": clean(pick(row, "nearest_claim_status")),
        "最近claim消耗ms": pick(row, "nearest_claim_consumed_at_ms"),
        "最近claim文字": clean(pick(row, "nearest_claim_text")),
        "order_resolution": clean(pick(row, "nearest_order_resolution")),
        "claim_keyword": clean(pick(row, "nearest_claim_keyword")),
        "candidate_count": pick(row, "nearest_candidate_count"),
        "source_scoped_count": pick(row, "nearest_source_scoped_count"),
        "keyword_match_count": pick(row, "nearest_keyword_match_count"),
        "recent_unique_count": pick(row, "nearest_recent_unique_count"),
        "候選訂單樣本": sample_text,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", required=True)
    parser.add_argument("--out-json", required=True)
    parser.add_argument("--out-csv", required=True)
    parser.add_argument("--limit", type=int, default=80)
    args = parser.parse_args()

    data = json.loads(Path(args.json).read_text(encoding="utf-8"))
    samples_by_category = data.get("samples_by_category", {})
    rows = []
    for category in ACTIONABLE:
        for row in samples_by_category.get(category, [])[: args.limit]:
            rows.append(flatten(row))

    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    out_csv = Path(args.out_csv)
    fieldnames = list(rows[0].keys()) if rows else []
    with out_csv.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(
        json.dumps(
            {
                "rows": len(rows),
                "out_json": str(out_json),
                "out_csv": str(out_csv),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
