import re
import sqlite3
import sys
from pathlib import Path


def clean(value: str) -> str:
    value = (value or "").replace("\r", "\n")
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def field(message: str, key: str) -> str:
    match = re.search(rf"^{re.escape(key)}=(.*?)(?=\n[a-zA-Z_]+[=:]|\n[A-Z][A-Z_]+:|\Z)", message or "", re.S | re.M)
    return clean(match.group(1)) if match else ""


def report_field(message: str, label: str) -> str:
    match = re.search(rf"{re.escape(label)}:\s*(.*?)(?=\n(?:內容|原文全文|解析上車|解析下車|來源|原因|風險|規則):|\Z)", message or "", re.S)
    return clean(match.group(1)) if match else ""


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    db = Path(r"C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication\runtime_exports_from_a\robotaxi_monitor_A_20260613.db")
    out = Path(r"C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication\runtime_exports_from_a\reply_context_probe.txt")
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    lines = []
    for rid in (274401, 274405):
        lines.append(f"========== REPORT {rid} ==========")
        report = conn.execute("SELECT id,timestamp,tag,message FROM system_logs WHERE id=?", (rid,)).fetchone()
        lines.append(f"{report['timestamp']} {report['tag']}")
        lines.append("content=" + report_field(report["message"], "內容"))
        lines.append("full=" + report_field(report["message"], "原文全文"))
        lines.append("pickup=" + report_field(report["message"], "解析上車"))
        lines.append("dropoff=" + report_field(report["message"], "解析下車"))
        rows = conn.execute(
            """
            SELECT id,timestamp,tag,message
            FROM system_logs
            WHERE id BETWEEN ? AND ?
              AND tag IN ('AUTO_REPORT','SHADOW_EVIDENCE','FOREGROUND_MESSAGE_EVIDENCE','NOTIF_DROPPED','DUPLICATE_CLASSIFICATION')
            ORDER BY id
            """,
            (rid - 260, rid + 120),
        ).fetchall()
        for row in rows:
            msg = row["message"] or ""
            if not any(token in msg for token in ("南京東路", "新莊", "Winnie", "Wi", "虹橋", "芝蘭", "雨結", "楊承勳")):
                continue
            selected = field(msg, "selected_raw")
            parsed = field(msg, "parsed_source")
            text = field(msg, "text")
            messages = field(msg, "messages")
            excerpt = field(msg, "excerpt")
            full = report_field(msg, "原文全文")
            content = report_field(msg, "內容")
            lines.append("")
            lines.append(f"--- {row['id']} {row['timestamp']} {row['tag']}")
            for label, value in (
                ("classification", field(msg, "classification")),
                ("group", field(msg, "group")),
                ("dispatcher", field(msg, "dispatcher")),
                ("pickup", field(msg, "pickup")),
                ("dropoff", field(msg, "dropoff")),
                ("selected_raw", selected),
                ("parsed_source", parsed),
                ("text", text),
                ("messages", messages),
                ("excerpt", excerpt),
                ("content", content),
                ("full", full),
            ):
                if value:
                    lines.append(f"{label}={value[:700]}")
        lines.append("")
    out.write_text("\n".join(lines), encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
