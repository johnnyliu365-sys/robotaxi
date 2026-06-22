from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def trim(value: object, limit: int) -> str:
    text = "" if value is None else str(value)
    text = text.replace("\r", " ").replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser()
    parser.add_argument("--json", required=True)
    parser.add_argument("--category", action="append", default=[])
    parser.add_argument("--limit", type=int, default=20)
    args = parser.parse_args()

    path = Path(args.json)
    data = json.loads(path.read_text(encoding="utf-8"))
    categories = args.category or list((data.get("samples_by_category") or {}).keys())

    print("# category_counts")
    for key, value in (data.get("category_counts") or {}).items():
        print(f"{key}: {value}")

    for category in categories:
        rows = (data.get("samples_by_category") or {}).get(category) or []
        print()
        print(f"# {category} count={len(rows)}")
        for index, row in enumerate(rows[: args.limit], 1):
            print(f"## {index}")
            print(f"time_ms: {row.get('notice_ms')}")
            print(f"group: {trim(row.get('group_name'), 80)}")
            print(f"dispatch_sender: {trim(row.get('dispatch_sender'), 60)}")
            print(f"claims 5m/20m/60m: {row.get('claim_count_5m')}/{row.get('claim_count_20m')}/{row.get('claim_count_60m')}")
            print(f"driver/scope 5m: {row.get('driver_match_count_5m')}/{row.get('scope_match_count_5m')}")
            print(f"audit: {', '.join(row.get('audit_reasons') or [])}")
            print(f"nearest_status: {row.get('nearest_claim_status')}")
            print(f"nearest_age_ms: {row.get('nearest_claim_age_ms')}")
            print(f"nearest_driver: {trim(row.get('nearest_claim_driver'), 60)}")
            print(f"nearest_text: {trim(row.get('nearest_claim_text'), 160)}")
            print(f"notice_text: {trim(row.get('notice_text'), 220)}")
            samples = row.get("nearest_candidate_samples") or []
            if samples:
                print("candidate_samples:")
                for sample in samples[:3]:
                    print(
                        "- "
                        f"state={sample.get('state')} "
                        f"pickup={trim(sample.get('pickup_text'), 70)} "
                        f"dropoff={trim(sample.get('dropoff_text'), 70)}"
                    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
