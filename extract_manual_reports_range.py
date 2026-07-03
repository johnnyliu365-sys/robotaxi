import argparse
import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path


def parse_utc_text(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")


def local_text_from_utc(value: str) -> str:
    return (parse_utc_text(value) + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M:%S")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="robotaxi_monitor.db")
    parser.add_argument("--since-local", required=True)
    parser.add_argument("--until-local", required=True)
    parser.add_argument("--out-dir", default="runtime_exports")
    args = parser.parse_args()

    since_local = datetime.strptime(args.since_local, "%Y-%m-%d %H:%M:%S")
    until_local = datetime.strptime(args.until_local, "%Y-%m-%d %H:%M:%S")
    since_utc = since_local - timedelta(hours=8)
    until_utc = until_local - timedelta(hours=8)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row

    rows = [
        dict(r)
        for r in conn.execute(
            """
            SELECT id, auth_code, device_uid, tag, message, timestamp
            FROM system_logs
            WHERE timestamp >= ?
              AND timestamp <= ?
              AND tag IN ('MANUAL_REPORT', 'L11')
            ORDER BY timestamp ASC, id ASC
            """,
            (
                since_utc.strftime("%Y-%m-%d %H:%M:%S"),
                until_utc.strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )
    ]

    normalized = []
    for row in rows:
        item = dict(row)
        item["local_time"] = local_text_from_utc(row["timestamp"])
        normalized.append(item)

    counts = {}
    by_auth = {}
    for item in normalized:
        day = item["local_time"][:10]
        counts[day] = counts.get(day, 0) + 1
        auth = item.get("auth_code") or ""
        by_auth[auth] = by_auth.get(auth, 0) + 1

    payload = {
        "range": {
            "since_local": args.since_local,
            "until_local": args.until_local,
            "since_utc": since_utc.strftime("%Y-%m-%d %H:%M:%S"),
            "until_utc": until_utc.strftime("%Y-%m-%d %H:%M:%S"),
        },
        "count": len(normalized),
        "counts_by_local_day": counts,
        "counts_by_auth_code": by_auth,
        "rows": normalized,
    }

    json_path = out_dir / "manual_reports_20260628_20260630_1136.json"
    txt_path = out_dir / "manual_reports_20260628_20260630_1136.txt"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "Manual reports",
        f"Local range: {args.since_local} -> {args.until_local}",
        f"UTC range: {payload['range']['since_utc']} -> {payload['range']['until_utc']}",
        f"Total: {len(normalized)}",
        "",
        "Counts by local day:",
    ]
    for day, count in sorted(counts.items()):
        lines.append(f"- {day}: {count}")
    lines += ["", "Counts by auth_code:"]
    for auth, count in sorted(by_auth.items()):
        lines.append(f"- {auth or '(blank)'}: {count}")
    lines.append("")

    for idx, item in enumerate(normalized, 1):
        lines.extend(
            [
                f"## {idx}",
                f"id: {item['id']}",
                f"local_time: {item['local_time']}",
                f"utc_time: {item['timestamp']}",
                f"auth_code: {item.get('auth_code') or ''}",
                f"device_uid: {item.get('device_uid') or ''}",
                "message:",
                str(item.get("message") or ""),
                "-" * 40,
            ]
        )
    txt_path.write_text("\n".join(lines), encoding="utf-8")

    print(json.dumps({k: payload[k] for k in ("range", "count", "counts_by_local_day", "counts_by_auth_code")}, ensure_ascii=False, indent=2))
    print(f"json={json_path}")
    print(f"txt={txt_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
