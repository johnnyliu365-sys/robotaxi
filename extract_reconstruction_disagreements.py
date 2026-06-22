import json
from pathlib import Path


src = Path("runtime_exports_from_a/report_reconstruction_20260614_1400_2359_v7.json")
out = Path("runtime_exports_from_a/report_reconstruction_20260614_1400_2359_v7_disagreements.md")

d = json.loads(src.read_text(encoding="utf-8"))
items = [
    item for item in d["items"]
    if item["reconstructed"]["parser_error_type"] != "parser_matches_model"
]

counts = {}
for item in items:
    key = (item["tag"], item["reconstructed"]["parser_error_type"])
    counts[key] = counts.get(key, 0) + 1

lines = [
    "# Reconstruction Disagreements - 2026-06-14 14:00-23:59",
    "",
    f"- total reports: `{d['report_count']}`",
    f"- disagreements: `{len(items)}`",
    "",
    "## Counts",
]
for (tag, err), count in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
    lines.append(f"- {tag} / {err}: {count}")

lines += ["", "## Items"]

for idx, item in enumerate(items, 1):
    rec = item["reconstructed"]
    pr = item["parser_result"]
    lines += [
        "",
        f"### #{idx} `{item['tag']}` `{item['timestamp_local']}` id=`{item['id']}`",
        "",
        f"- confidence: `{rec['confidence']}`",
        f"- parser_error_type: `{rec['parser_error_type']}`",
        f"- order_type: `{rec['order_type']}`",
        f"- reason: {rec['reason']}",
        "",
        "| field | parser | reconstructed |",
        "| --- | --- | --- |",
        f"| pickup | {pr['pickup']} | {rec['pickup']} |",
        f"| dropoff | {pr['dropoff']} | {rec['dropoff']} |",
        f"| time |  | {rec['time_text']} |",
        f"| remarks/risk | {pr['risk']} | {rec['remarks']} |",
        "",
        "```text",
        item["content"],
        "```",
    ]

out.write_text("\n".join(lines), encoding="utf-8")
print(str(out))
