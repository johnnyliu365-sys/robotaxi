from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path


KEY_STAGES = [
    "line_event_accepted",
    "line_input_found",
    "mention_trigger_inserted",
    "mention_menu_seen",
    "mention_candidate_found",
    "mention_candidate_clicked",
    "mention_completed",
    "mention_skipped_mw",
    "road_pasted",
    "eta_wait_started",
    "eta_pasted",
    "send_clicked",
    "line_input_timeout",
    "mention_retry_started",
    "mention_retry_failed_hold",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Extract clicked Robotaxi claim timing from system_logs JSON.")
    parser.add_argument("--logs", default="docs/system_logs_latest_raw.json")
    parser.add_argument("--out-md", default="docs/my_claim_timing_latest.md")
    parser.add_argument("--out-json", default="docs/my_claim_timing_latest.json")
    return parser.parse_args()


def parse_kv(message: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for part in re.split(r";\s*", str(message or "")):
        if "=" not in part:
            continue
        key, value = part.split("=", 1)
        result[key.strip()] = value.strip()
    return result


def to_int(value: object, default: int = -1) -> int:
    try:
        text = str(value).strip()
        if not text or text == "none":
            return default
        return int(float(text))
    except Exception:
        return default


def fmt_ms(value: int) -> str:
    if value < 0:
        return ""
    return f"{value / 1000:.2f}s"


def short(value: str, limit: int = 70) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def read_logs(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    rows = data.get("data") or []
    return sorted(rows, key=lambda row: int(row.get("id") or 0))


def build_clicked_attempts(rows: list[dict]) -> list[dict]:
    attempts: dict[str, dict] = {}
    stages: dict[str, list[dict]] = defaultdict(list)
    shadow: dict[str, dict] = {}

    for row in rows:
        tag = str(row.get("tag") or "")
        if tag not in {"ATTEMPT_RECORD", "AUTOMATION_TIMING", "SHADOW_EVIDENCE"}:
            continue
        kv = parse_kv(row.get("message") or "")

        if tag == "ATTEMPT_RECORD":
            attempt_id = kv.get("attempt_id") or ""
            if not attempt_id:
                continue
            record = attempts.setdefault(
                attempt_id,
                {
                    "attempt_id": attempt_id,
                    "events": [],
                    "first_log_id": int(row.get("id") or 0),
                    "last_log_id": int(row.get("id") or 0),
                    "timestamp": row.get("timestamp") or "",
                    "order_id": "",
                    "group": "",
                    "received_at_ms": -1,
                    "grid_shown_at_ms": -1,
                    "user_clicked_at_ms": -1,
                    "eta_ready_at_ms": -1,
                    "notification_to_grid_ms": -1,
                    "notification_to_click_ms": -1,
                    "grid_to_click_ms": -1,
                    "click_to_eta_ready_ms": -1,
                    "send_result": "",
                    "hold_reason": "",
                    "fallback": "",
                    "eta_source": "",
                },
            )
            record["events"].append(kv.get("event") or "")
            record["last_log_id"] = int(row.get("id") or record["last_log_id"])
            record["timestamp"] = row.get("timestamp") or record["timestamp"]
            for field in ("order_id", "group", "send_result", "hold_reason", "fallback", "eta_source"):
                if kv.get(field) and kv.get(field) != "none":
                    record[field] = kv[field]
            for field in (
                "received_at_ms",
                "grid_shown_at_ms",
                "user_clicked_at_ms",
                "eta_ready_at_ms",
                "notification_to_grid_ms",
                "notification_to_click_ms",
                "grid_to_click_ms",
                "click_to_eta_ready_ms",
            ):
                value = to_int(kv.get(field))
                if value >= 0:
                    record[field] = value

        elif tag == "AUTOMATION_TIMING":
            attempt_id = kv.get("attempt_id") or ""
            order_id = kv.get("order_id") or ""
            key = attempt_id or order_id
            if not key:
                continue
            stages[key].append(
                {
                    "log_id": int(row.get("id") or 0),
                    "timestamp": row.get("timestamp") or "",
                    "stage": kv.get("stage") or "",
                    "click_to_stage_ms": to_int(kv.get("click_to_stage_ms")),
                    "grid_to_stage_ms": to_int(kv.get("grid_to_stage_ms")),
                    "detail": kv.get("detail") or "",
                }
            )

        elif tag == "SHADOW_EVIDENCE":
            order_id = kv.get("order_id") or ""
            if order_id:
                shadow[order_id] = {
                    "pickup": kv.get("pickup") or "",
                    "dropoff": kv.get("dropoff") or "",
                    "selected_raw": kv.get("selected_raw") or "",
                }

    for attempt_id, record in attempts.items():
        if attempt_id not in stages and record.get("order_id") in stages:
            stages[attempt_id] = stages[record["order_id"]]

    clicked: list[dict] = []
    for record in attempts.values():
        if record["user_clicked_at_ms"] <= 0 and not stages.get(record["attempt_id"]) and not record.get("send_result"):
            continue

        if record["notification_to_grid_ms"] < 0 and record["received_at_ms"] > 0 and record["grid_shown_at_ms"] > 0:
            record["notification_to_grid_ms"] = record["grid_shown_at_ms"] - record["received_at_ms"]
        if record["notification_to_click_ms"] < 0 and record["received_at_ms"] > 0 and record["user_clicked_at_ms"] > 0:
            record["notification_to_click_ms"] = record["user_clicked_at_ms"] - record["received_at_ms"]
        if record["grid_to_click_ms"] < 0 and record["grid_shown_at_ms"] > 0 and record["user_clicked_at_ms"] > 0:
            record["grid_to_click_ms"] = record["user_clicked_at_ms"] - record["grid_shown_at_ms"]
        if record["click_to_eta_ready_ms"] < 0 and record["user_clicked_at_ms"] > 0 and record["eta_ready_at_ms"] > 0:
            record["click_to_eta_ready_ms"] = record["eta_ready_at_ms"] - record["user_clicked_at_ms"]

        stage_rows = sorted(stages.get(record["attempt_id"], []), key=lambda item: item["log_id"])
        first_stage: dict[str, dict] = {}
        for stage in stage_rows:
            first_stage.setdefault(stage["stage"], stage)
        record["stages"] = stage_rows
        record["key_stage_ms"] = {
            name: first_stage.get(name, {}).get("click_to_stage_ms", -1)
            for name in KEY_STAGES
        }
        evidence = shadow.get(record.get("order_id", ""), {})
        record["pickup"] = evidence.get("pickup", "")
        record["dropoff"] = evidence.get("dropoff", "")
        record["raw_excerpt"] = short(evidence.get("selected_raw", ""), 160)
        clicked.append(record)

    return sorted(
        clicked,
        key=lambda item: (
            item["user_clicked_at_ms"] if item["user_clicked_at_ms"] > 0 else 10**18,
            item["first_log_id"],
        ),
    )


def render_markdown(clicked: list[dict], source: str) -> str:
    lines = [
        "# My Claim Timing",
        "",
        f"- Source logs: `{source}`",
        f"- Clicked / action attempts: {len(clicked)}",
        "",
        "## Summary Table",
        "",
        "| # | Time | Group | Pickup -> Dropoff | Grid | Grid->Click | Click->Input | Click->Mention | Click->Road | Click->ETA Paste | Click->Send | Result | Hold |",
        "|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for index, record in enumerate(clicked, 1):
        key = record["key_stage_ms"]
        mention_ms = key.get("mention_completed", -1)
        if mention_ms < 0:
            mention_ms = key.get("mention_skipped_mw", -1)
        trip = f"{record.get('pickup', '')} -> {record.get('dropoff', '')}"
        lines.append(
            "| {index} | {time} | {group} | {trip} | {grid} | {grid_click} | {input_ms} | {mention} | {road} | {eta} | {send} | {result} | {hold} |".format(
                index=index,
                time=record.get("timestamp", ""),
                group=short(record.get("group", ""), 24),
                trip=short(trip, 48),
                grid=fmt_ms(record["notification_to_grid_ms"]),
                grid_click=fmt_ms(record["grid_to_click_ms"]),
                input_ms=fmt_ms(key.get("line_input_found", -1)),
                mention=fmt_ms(mention_ms),
                road=fmt_ms(key.get("road_pasted", -1)),
                eta=fmt_ms(key.get("eta_pasted", -1)),
                send=fmt_ms(key.get("send_clicked", -1)),
                result=record.get("send_result", ""),
                hold=record.get("hold_reason", ""),
            )
        )

    lines.extend(["", "## Per Attempt Detail", ""])
    for index, record in enumerate(clicked, 1):
        lines.extend(
            [
                f"### #{index} {record.get('timestamp', '')}",
                "",
                f"- Attempt: `{record['attempt_id']}`",
                f"- Order: `{record.get('order_id', '')}`",
                f"- Group: `{record.get('group', '')}`",
                f"- Trip: `{record.get('pickup', '')}` -> `{record.get('dropoff', '')}`",
                f"- Final: `{record.get('send_result', '')}` / hold `{record.get('hold_reason', '')}` / ETA `{record.get('eta_source', '')}`",
                "",
                "| Stage | click_to_stage | detail |",
                "|---|---:|---|",
            ]
        )
        for stage in record["stages"]:
            lines.append(
                f"| {stage['stage']} | {fmt_ms(stage['click_to_stage_ms'])} | {short(stage['detail'], 100)} |"
            )
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    args = parse_args()
    logs_path = Path(args.logs)
    clicked = build_clicked_attempts(read_logs(logs_path))

    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(
        json.dumps({"source": str(logs_path), "count": len(clicked), "attempts": clicked}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    out_md = Path(args.out_md)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text(render_markdown(clicked, str(logs_path)), encoding="utf-8")

    print(json.dumps({"count": len(clicked), "md": str(out_md), "json": str(out_json)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
