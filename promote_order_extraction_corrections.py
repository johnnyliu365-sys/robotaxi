from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


DEFAULT_CANDIDATES = Path("runtime_exports") / "manual_reports_20260703_correction_candidates.json"
DEFAULT_CORRECTIONS = Path("data") / "order_extraction" / "corrections_20260630_user_review.jsonl"


def normalize_text(value: object) -> str:
    return re.sub(r"\s+", "", str(value or "")).lower()


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def load_candidates(path: Path) -> list[dict]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, dict):
        rows = payload.get("rows") or payload.get("candidates") or []
    else:
        rows = payload
    if not isinstance(rows, list):
        raise ValueError(f"candidate payload must be a list: {path}")
    return [row for row in rows if isinstance(row, dict)]


def normalize_candidate(row: dict) -> dict:
    raw = str(row.get("raw") or "")
    expected_orders = row.get("expected_orders")
    expected_label = str(row.get("expected_label") or "")
    if expected_orders is None and expected_label == "not_order":
        expected_orders = []
    if not isinstance(expected_orders, list):
        raise ValueError(f"candidate missing expected_orders list: {row.get('id') or row.get('row_index')}")

    result = {
        "id": str(row.get("id") or f"manual-correction-{row.get('row_index') or normalize_text(raw)[:32]}"),
        "source": str(row.get("source") or "manual_report_correction_candidate"),
        "row_index": str(row.get("row_index") or row.get("id") or ""),
        "time": str(row.get("time") or row.get("local_time") or ""),
        "group": str(row.get("group") or ""),
        "raw": raw,
        "expected_orders": expected_orders,
        "notes": str(row.get("notes") or row.get("root_cause") or ""),
    }
    if expected_label:
        result["expected_label"] = expected_label
    return result


def promote(candidates_path: Path, corrections_path: Path, dry_run: bool = False) -> dict:
    existing = read_jsonl(corrections_path)
    existing_ids = {str(row.get("id") or "") for row in existing}
    existing_raw_keys = {normalize_text(row.get("raw")) for row in existing if row.get("raw")}

    added: list[dict] = []
    skipped: list[dict] = []
    for source_row in load_candidates(candidates_path):
        row = normalize_candidate(source_row)
        raw_key = normalize_text(row.get("raw"))
        if row["id"] in existing_ids or raw_key in existing_raw_keys:
            skipped.append({"id": row["id"], "reason": "duplicate"})
            continue
        added.append(row)
        existing_ids.add(row["id"])
        existing_raw_keys.add(raw_key)

    if added and not dry_run:
        write_jsonl(corrections_path, existing + added)

    return {
        "candidates": str(candidates_path),
        "corrections": str(corrections_path),
        "dry_run": dry_run,
        "existing_before": len(existing),
        "added": len(added),
        "skipped": len(skipped),
        "added_ids": [row["id"] for row in added],
        "skipped_samples": skipped[:20],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidates", default=str(DEFAULT_CANDIDATES))
    parser.add_argument("--corrections", default=str(DEFAULT_CORRECTIONS))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    payload = promote(Path(args.candidates), Path(args.corrections), dry_run=args.dry_run)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
