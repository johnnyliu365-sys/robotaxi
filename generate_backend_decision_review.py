import csv
import html
import re
import sqlite3
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend_order_decision import resolve_notification


BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "robotaxi_monitor.db"
OUT_DIR = BASE_DIR / "runtime_exports"
OUT_DIR.mkdir(exist_ok=True)

TPE = timezone(timedelta(hours=8))
UTC = timezone.utc


def utc_text_to_tpe(value: str) -> str:
    try:
        return (
            datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
            .replace(tzinfo=UTC)
            .astimezone(TPE)
            .strftime("%m/%d %H:%M")
        )
    except Exception:
        return value


def extract_shadow_field(message: str, key: str) -> str:
    match = re.search(
        rf"(?m)^{re.escape(key)}=(.*?)(?=\n(?:[a-zA-Z_]+)=|\nnotification_fields:|\Z)",
        message or "",
        re.S,
    )
    return match.group(1).strip() if match else ""


def extract_report_raw(message: str) -> str:
    match = re.search(r"原文:\s*\n(.*?)(?=\n\n解析結果:|\n解析結果:|\Z)", message or "", re.S)
    if match:
        return match.group(1).strip()
    match = re.search(
        r"內容:\s*(.*?)(?=\n(?:發現符號|解析上車|解析下車|來源|原因|風險|規則):|\Z)",
        message or "",
        re.S,
    )
    return match.group(1).strip() if match else ""


def extract_report_group(message: str) -> str:
    match = re.search(r"群組:\s*(.*)", message or "")
    return match.group(1).strip() if match else ""


def compact_key(value: str) -> str:
    return re.sub(r"\s+", "", value or "")[:220]


def parse_range_tpe(day: str) -> tuple[str, str]:
    start = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=TPE)
    end = start + timedelta(days=1)
    return (
        start.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S"),
        end.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S"),
    )


def collect_items(conn: sqlite3.Connection, since_utc: str, until_utc: str) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()

    for row in conn.execute(
        """
        SELECT id, timestamp, tag, message FROM system_logs
        WHERE timestamp >= ? AND timestamp < ? AND tag='SHADOW_EVIDENCE'
        ORDER BY id
        """,
        (since_utc, until_utc),
    ):
        raw = extract_shadow_field(row["message"], "selected_raw")
        if not raw:
            continue
        key = compact_key(raw)
        if key in seen:
            continue
        seen.add(key)
        items.append(
            {
                "source": "SHADOW",
                "id": row["id"],
                "time": utc_text_to_tpe(row["timestamp"]),
                "group": extract_shadow_field(row["message"], "group"),
                "dispatcher": extract_shadow_field(row["message"], "dispatcher"),
                "raw": raw,
            }
        )

    for row in conn.execute(
        """
        SELECT id, timestamp, tag, message FROM system_logs
        WHERE timestamp >= ? AND timestamp < ?
          AND (message LIKE '%原文:%' OR message LIKE '%【自動報修】%' OR message LIKE '%【手動報修】%')
        ORDER BY id
        """,
        (since_utc, until_utc),
    ):
        raw = extract_report_raw(row["message"])
        if not raw:
            continue
        key = compact_key(raw)
        if key in seen:
            continue
        seen.add(key)
        items.append(
            {
                "source": "REPORT",
                "id": row["id"],
                "time": utc_text_to_tpe(row["timestamp"]),
                "group": extract_report_group(row["message"]),
                "dispatcher": "",
                "raw": raw,
            }
        )
    return items


def format_decision(raw: str, group: str, dispatcher: str) -> tuple[str, str]:
    decision = resolve_notification(raw, group, dispatcher)
    orders = decision.get("orders") or []
    if not orders:
        return "未判定訂單", "未判定"

    lines = []
    auto_any = False
    for index, order in enumerate(orders, start=1):
        auto = bool(order.get("can_auto_reply"))
        auto_any = auto_any or auto
        status = "可自動" if auto else "保守/不送"
        parts = [
            f"{index}. 上車：{order.get('pickup') or '(空)'}",
            f"下車：{order.get('dropoff') or '(空)'}",
        ]
        if order.get("order_time"):
            parts.append(f"時間：{order.get('order_time')}")
        if order.get("remarks"):
            parts.append(f"備註：{order.get('remarks')}")
        parts.append(f"狀態：{status}")
        lines.append(" / ".join(parts))
    return "\n".join(lines), ("可自動" if auto_any else "保守/不送")


def build_review(day: str = "2026-06-30") -> dict:
    since_utc, until_utc = parse_range_tpe(day)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    items = collect_items(conn, since_utc, until_utc)

    rows = []
    for index, item in enumerate(items, start=1):
        parsed, status = format_decision(item["raw"], item["group"], item["dispatcher"])
        rows.append(
            {
                "#": index,
                "時間": item["time"],
                "群組": item["group"],
                "原文": item["raw"],
                "解析完訂單": parsed,
                "狀態": status,
            }
        )

    csv_path = OUT_DIR / f"backend_order_decision_review_{day}_simple.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["#", "時間", "群組", "原文", "解析完訂單", "狀態"])
        writer.writeheader()
        writer.writerows(rows)

    html_path = OUT_DIR / f"backend_order_decision_review_{day}_simple.html"
    style = """
    <style>
    body{font-family:Arial,"Microsoft JhengHei",sans-serif;background:#101010;color:#eee}
    table{border-collapse:collapse;width:100%;font-size:14px}
    th,td{border:1px solid #444;padding:8px;vertical-align:top}
    th{position:sticky;top:0;background:#202020}
    .raw,.parsed{white-space:pre-wrap;max-width:620px}
    .ok{background:#102416}.hold{background:#2b2512}.bad{background:#2b1212}
    .meta{margin:8px 0;color:#bbb}
    </style>
    """
    parts = [
        f'<!doctype html><meta charset="utf-8">{style}',
        f"<h2>{day} 訂單解析 Review</h2>",
        f'<div class="meta">共 {len(rows)} 筆，時間為台灣時間。只看原文與後端解析結果。</div>',
        "<table><thead><tr><th>#</th><th>時間</th><th>群組</th><th>原文</th><th>解析完訂單</th><th>狀態</th></tr></thead><tbody>",
    ]
    for row in rows:
        cls = "ok" if row["狀態"] == "可自動" else ("bad" if row["狀態"] == "未判定" else "hold")
        parts.append(
            "<tr class='{cls}'><td>{no}</td><td>{time}</td><td>{group}</td>"
            "<td class='raw'>{raw}</td><td class='parsed'>{parsed}</td><td>{status}</td></tr>".format(
                cls=cls,
                no=row["#"],
                time=html.escape(row["時間"]),
                group=html.escape(row["群組"][:80]),
                raw=html.escape(row["原文"]),
                parsed=html.escape(row["解析完訂單"]),
                status=html.escape(row["狀態"]),
            )
        )
    parts.append("</tbody></table>")
    html_path.write_text("\n".join(parts), encoding="utf-8")

    status_counts = dict(Counter(row["狀態"] for row in rows))
    return {
        "day": day,
        "rows": len(rows),
        "status_counts": status_counts,
        "html": str(html_path),
        "csv": str(csv_path),
    }


if __name__ == "__main__":
    import argparse
    import json

    parser = argparse.ArgumentParser()
    parser.add_argument("--day", default="2026-06-30")
    args = parser.parse_args()
    print(json.dumps(build_review(args.day), ensure_ascii=False, indent=2))
