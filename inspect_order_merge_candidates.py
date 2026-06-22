import argparse
import json
import sqlite3
from collections import defaultdict
from pathlib import Path

from backend_runtime_context.normalization import normalize_order_match_text


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--out-json", default="")
    parser.add_argument("--limit", type=int, default=80)
    return parser.parse_args()


def compatible_dropoff(left: str, right: str) -> bool:
    lkey = normalize_order_match_text(left)
    rkey = normalize_order_match_text(right)
    if not lkey or not rkey:
        return True
    return lkey == rkey or lkey in rkey or rkey in lkey


def main():
    args = parse_args()
    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT order_id, group_name, group_id, pickup_text, dropoff_text, state,
               first_seen_at_ms, last_updated_at_ms, source_event_ids_json
        FROM runtime_order_states
        ORDER BY group_id, first_seen_at_ms
        """
    ).fetchall()
    conn.close()

    buckets = defaultdict(list)
    for row in rows:
        pickup_key = normalize_order_match_text(row["pickup_text"])
        if not pickup_key:
            continue
        buckets[(row["group_id"], pickup_key)].append(dict(row))

    candidates = []
    for (group_id, pickup_key), bucket in buckets.items():
        if len(bucket) < 2:
            continue
        bucket = sorted(bucket, key=lambda item: int(item["first_seen_at_ms"] or 0))
        compatible_pairs = []
        for idx, left in enumerate(bucket):
            for right in bucket[idx + 1:]:
                if abs(int(right["first_seen_at_ms"] or 0) - int(left["first_seen_at_ms"] or 0)) > 20 * 60_000:
                    continue
                if compatible_dropoff(str(left.get("dropoff_text") or ""), str(right.get("dropoff_text") or "")):
                    compatible_pairs.append([left["order_id"], right["order_id"]])
        if compatible_pairs:
            candidates.append(
                {
                    "group_id": group_id,
                    "group_name": bucket[0]["group_name"],
                    "pickup_key": pickup_key,
                    "count": len(bucket),
                    "compatible_pairs": compatible_pairs[:10],
                    "orders": [
                        {
                            "order_id": item["order_id"],
                            "state": item["state"],
                            "pickup": item["pickup_text"],
                            "dropoff": item["dropoff_text"],
                            "first_seen_at_ms": item["first_seen_at_ms"],
                            "last_updated_at_ms": item["last_updated_at_ms"],
                        }
                        for item in bucket[:10]
                    ],
                }
            )

    candidates.sort(key=lambda item: item["count"], reverse=True)
    payload = {"candidate_count": len(candidates), "candidates": candidates[: args.limit]}
    if args.out_json:
        target = Path(args.out_json)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"candidate_count": len(candidates), "limited": min(len(candidates), args.limit)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
