from __future__ import annotations

import re

FIELD_ALIASES = {
    "ingest_sequence": "ingest_sequence",
    "notification_key": "notification_key",
    "order_id": "order_id",
    "received_at": "received_at",
    "group": "group",
    "dispatcher": "dispatcher",
    "source_quality": "source_quality",
    "selected_raw": "selected_raw",
    "parsed_source": "parsed_source",
    "cleaned_text": "cleaned_text",
    "pickup": "pickup",
    "dropoff": "dropoff",
    "time": "time",
    "remarks": "remarks",
    "risk_flags": "risk_flags",
    "parser_failure": "parser_failure",
    "likely_truncated": "likely_truncated",
    "can_auto_reply": "can_auto_reply",
    "review_reason": "review_reason",
    "final_decision": "final_decision",
    "final_action": "final_action",
    "c": "classification",
    "classification": "classification",
    "excerpt": "excerpt",
    "event": "event",
    "user_clicked_at_ms": "user_clicked_at_ms",
    "eta_text": "eta_text",
    "bid_keyword": "bid_keyword",
    "match_status": "match_status",
    "matched_order_id": "matched_order_id",
    "matched_pickup": "matched_pickup",
    "matched_dropoff": "matched_dropoff",
    "reply_sender": "reply_sender",
    "reply_text": "reply_text",
    "reply_received_at_ms": "reply_received_at_ms",
    "notice_text": "notice_text",
    "notice_received_at_ms": "notice_received_at_ms",
    "mentions_user_tag": "mentions_user_tag",
}


def parse_key_value_message(message: str) -> dict[str, str]:
    text = str(message or "")
    result: dict[str, str] = {}

    for part in text.split("; "):
        if "=" in part and "\n" not in part:
            key, value = part.split("=", 1)
            key = FIELD_ALIASES.get(key.strip(), key.strip())
            result[key] = value.strip()

    lines = text.splitlines()
    current_key: str | None = None
    current_value: list[str] = []
    for line in lines:
        if "; " in line and line.count("=") > 1:
            continue
        if "=" in line:
            if current_key:
                result[current_key] = "\n".join(current_value).strip()
            key, value = line.split("=", 1)
            current_key = FIELD_ALIASES.get(key.strip(), key.strip())
            current_value = [value.strip()]
        elif current_key and not line.endswith(":"):
            current_value.append(line)
    if current_key:
        result[current_key] = "\n".join(current_value).strip()

    return result


def is_truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in ("1", "true", "yes", "是")


def maybe_int(value: str | None) -> int | None:
    if value is None:
        return None
    match = re.search(r"-?\d+", str(value))
    return int(match.group(0)) if match else None
