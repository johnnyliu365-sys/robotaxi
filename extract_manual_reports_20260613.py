import json
from pathlib import Path


src = Path("runtime_exports_from_a/manual_reports_20260613.json")
out = Path("runtime_exports_from_a/manual_reports_20260613_only_manual.md")
d = json.loads(src.read_text(encoding="utf-8"))

rows = [
    r for r in d["reports"]
    if "使用者手動報修" in (r.get("message") or "") or "手動報修" in (r.get("message") or "")
]

lines = ["# 2026-06-13 使用者手動報修", "", f"count: {len(rows)}", ""]
for i, r in enumerate(rows, 1):
    lines += [
        f"## #{i}",
        "",
        f"- timestamp: `{r.get('timestamp')}`",
        f"- tag: `{r.get('tag')}`",
        "",
        "```text",
        r.get("message") or "",
        "```",
        "",
        "### Nearby",
    ]
    for log in (r.get("nearby_system_logs") or [])[:12]:
        msg = (log.get("message") or "").replace("\r", " ").replace("\n", " ")
        lines.append(f"- `{log.get('timestamp')}` `{log.get('tag')}` {msg[:400]}")
    lines.append("")

out.write_text("\n".join(lines), encoding="utf-8")
print(str(out))
