from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path


DEFAULT_REVIEW_CSV = Path("runtime_exports") / "backend_order_decision_review_2026-06-30_simple.csv"
DEFAULT_OUT = Path("data") / "order_extraction" / "corrections_20260630_user_review.jsonl"


# These are user-reviewed corrections from the 2026-06-30 review table.
# Keep this file compact and explicit: it is the first ground-truth set for
# measuring field extraction, not a generic parser rule list.
EXPECTED_BY_ROW = {
    "3": [
        {"pickup": "蘆洲區信義路30巷106號", "dropoff": "三重好樂迪", "time": "00:15"},
    ],
    "6": [
        {"pickup": "汐止林森街31號", "dropoff": "汐止區秀峰里福安街10號1樓"},
    ],
    "8": [
        {"pickup": "中壢火車站", "dropoff": "龍潭運動公園", "time": "00:30"},
    ],
    "10": [
        {"pickup": "板橋區後埔里實踐路36號", "dropoff": "中和和新店"},
    ],
    "11": [
        {"pickup": "新北市新莊區後港一路175號", "dropoff": "220", "time": "現在"},
    ],
    "23": [
        {"pickup": "光復南路626號", "dropoff": "永和成", "time": "現在"},
    ],
    "149": [
        {"pickup": "106臺北市大安區敦煌里信義路四段307號", "dropoff": "板橋區莒光路49號", "time": "03:00"},
    ],
    "160": [
        {"pickup": "Sogo錢櫃", "dropoff": "土城延吉街170號"},
    ],
    "171": [
        {"pickup": "汐止區吉祥街11巷9號3-1", "dropoff": "", "remarks": "陪聊天1小時400  會台語的優先"},
    ],
    "176": [
        {"pickup": "萊爾富 文山景興店", "dropoff": "中山區"},
    ],
    "200": [
        {"pickup": "淡水商工後門", "dropoff": "", "time": "12:00", "order_type": "reservation"},
    ],
    "368": [
        {"pickup": "大忠街133號", "dropoff": "淡水", "time": "15:45"},
    ],
    "372": [
        {
            "pickup": "桃機T1 22出口",
            "dropoff": "桃園高鐵",
            "remarks_contains": ["兩位兩行李", "高鐵票", "客下匯款", "$600"],
        },
        {"pickup": "蘆洲民義街71巷18號", "dropoff": "", "time": "16:30"},
    ],
    "395": [
        {"pickup": "中山區南京東路三段8號洛基大飯店", "dropoff": "桃園"},
    ],
    "430": [
        {"pickup": "W hotel", "dropoff": ""},
    ],
}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--review-csv", default=str(DEFAULT_REVIEW_CSV))
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args()

    rows = {}
    with Path(args.review_csv).open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        next(reader)
        for row in reader:
            if len(row) >= 6:
                rows[row[0]] = row

    out_rows = []
    missing = []
    for row_id, expected_orders in EXPECTED_BY_ROW.items():
        source = rows.get(row_id)
        if not source:
            missing.append(row_id)
            continue
        out_rows.append(
            {
                "id": f"manual-20260630-row-{row_id}",
                "source": "backend_order_decision_review_2026-06-30_simple",
                "row_index": row_id,
                "time": source[1],
                "group": source[2],
                "raw": source[3],
                "expected_orders": expected_orders,
                "notes": "user_reviewed",
            }
        )

    target = Path(args.out)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="\n") as handle:
        for row in out_rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")

    print(json.dumps({"written": len(out_rows), "missing": missing, "out": str(target)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
