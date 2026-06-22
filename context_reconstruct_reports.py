import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

from report_reconstruction_model import (
    clean_text,
    extract_after_label,
    extract_labeled_spans,
    extract_pickup_candidates,
    has_strong_address_hint,
    local_to_epoch_ms,
    local_to_utc_text,
    normalize_for_compare,
    split_lines,
)


REPORT_TYPES_REQUIRING_CONTEXT = {
    "truncated_notification_context_reconstruction_needed",
    "dropoff_only_context_needed",
    "multi_pickup_revision_or_integrated_context_needed",
    "parser_missed_unlabeled_pickup_before_dropoff_tag",
    "line_code_fragment_needs_context",
    "time_district_fragment_needs_context",
    "dropoff_fragment_needs_context",
    "route_continuation_fragment_needs_context",
}

ORDER_LINE_PREFIX_RE = re.compile(r"^[A-Z]\s*(.+)$")
TIME_PREFIX_RE = re.compile(r"^(\d{3,4})\s+(.+)$")
DEST_ARROW_RE = re.compile(r"(.+?)(?:>|→|->|到|下)(.+)")
ROUTE_START_RE = re.compile(r"^(?:我要叫車|叫車)\s*$")
ROUTE_STOP_RE = re.compile(r"^(先到|再到|最後到|中停|停靠)(.+)$")
FIELD_LABEL_RE = re.compile(r"^(?:Line名字|時間|日期|備註|人數|電話|車款|車牌|顏色)[:：]")
VAN_REMARK_RE = re.compile(r"(七座\s*\+\s*\d+|七人座\s*\+\s*\d+)")
SENDER_PREFIX_RE = re.compile(r"^\s*(?P<sender>[^:：\n]{1,32})\s*[:：]\s*(?P<body>.+)$", re.S)
REPLY_QUOTE_RE = re.compile(
    r"回覆(?P<reply_to>.+?)的訊息[。\.]\s*"
    r"(?P<quote_sender>.+?)的原始訊息[:：](?P<quote>.+?)[。\.]\s*"
    r"回覆訊息[:：](?P<reply>.+?)(?:[。\.]|$)"
)
P_LINE_LABEL_RE = re.compile(
    r"^(?:\d+\s*)?(?:【\s*)?(?:\[P_TAG\]|上車地點|上車地|上車|乘車地點|出發地|起點|⬆️|⬆|🔼|▲)(?:\s*】)?[：:\s●]*"
)
D_LINE_LABEL_RE = re.compile(
    r"^(?:\d+\s*)?(?:【\s*)?(?:\[D_TAG\]|下車地點|下車地|下車|目的地|目地|終點|⬇️|⬇|🔽|▼)(?:\s*】)?[：:\s●]*"
)


def configure_stdout() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")


def extract_report_full_text(message: str) -> str:
    return extract_after_label(message or "", "原文全文")


def compact(text: str, max_len: int = 220) -> str:
    value = clean_text(text).replace("\n", " / ")
    return value if len(value) <= max_len else value[:max_len] + "..."


def clean_place(value: str) -> str:
    value = clean_text(value)
    value = re.sub(r"\s*解析片段[:：].*$", "", value, flags=re.S)
    value = re.sub(r"^\s*[A-Z]\s+", "", value)
    value = re.sub(r"^\s*\d{3,4}\s+", "", value)
    value = re.sub(r"^[\]】）)\s]*(?:地點|地|點)[\]】）)\s:：]*", "", value)
    value = re.sub(r"^[：:⬆️⬇️⬆⬇●\s]+", "", value)
    return value.strip()


def source_body(text: str) -> str:
    value = clean_text(text)
    value = re.split(r"\n解析片段[:：]|\s解析片段[:：]", value, maxsplit=1)[0]
    return value.strip()


def extract_line_labeled_spans(text: str) -> tuple[list[str], str]:
    pickups = []
    dropoffs = []
    pending_unlabeled_address = ""
    current = ""
    for raw_line in split_lines(source_body(text)):
        line = raw_line.strip()
        if not line:
            continue
        if FIELD_LABEL_RE.search(line):
            current = ""
            continue
        p_match = P_LINE_LABEL_RE.search(line)
        d_match = D_LINE_LABEL_RE.search(line)
        if p_match and d_match and p_match.start() < d_match.start():
            pickup = clean_place(line[p_match.end() : d_match.start()])
            dropoff = clean_place(line[d_match.end() :])
            if pickup:
                pickups.append(pickup)
            if dropoff:
                dropoffs.append(dropoff)
            current = ""
            continue
        if p_match:
            pickup = clean_place(line[p_match.end() :])
            if pickup:
                pickups.append(pickup)
            current = "pickup"
            continue
        if d_match:
            if not pickups and pending_unlabeled_address:
                pickups.append(pending_unlabeled_address)
            dropoff = clean_place(line[d_match.end() :])
            if dropoff:
                dropoffs.append(dropoff)
            current = "dropoff"
            continue
        if current == "pickup" and has_strong_address_hint(line):
            pickups.append(clean_place(line))
        elif current == "dropoff" and has_strong_address_hint(line):
            dropoffs.append(clean_place(line))
        elif has_strong_address_hint(line):
            pending_unlabeled_address = clean_place(line)
    return pickups, (dropoffs[0] if dropoffs else "")


def extract_context_remarks(text: str) -> str:
    body = source_body(text)
    remarks = []
    for match in VAN_REMARK_RE.finditer(body):
        remarks.append(re.sub(r"\s+", "", match.group(1)))
    return " ".join(dict.fromkeys(remarks))


def extract_sender(text: str) -> str:
    match = SENDER_PREFIX_RE.match(clean_text(text))
    return clean_text(match.group("sender")) if match else ""


def strip_dropoff_marker(text: str) -> str:
    value = clean_place(text)
    value = D_LINE_LABEL_RE.sub("", value)
    return clean_place(value)


def sender_compatible(current_sender: str, quote_sender: str) -> bool:
    current = normalize_for_compare(current_sender)
    quote = normalize_for_compare(quote_sender)
    if not current or not quote:
        return True
    return current in quote or quote in current


def resolve_reply_dropoff_by_quote(content: str, dropoff: str, context_candidates: list[dict]) -> dict:
    current_sender = extract_sender(content)
    target_dropoff = normalize_for_compare(dropoff)
    for candidate in sorted(context_candidates, key=lambda x: x.get("log_id") or 0):
        text = candidate.get("text", "")
        for match in REPLY_QUOTE_RE.finditer(text):
            quote_sender = clean_text(match.group("quote_sender"))
            quote_text = clean_place(match.group("quote"))
            reply_text = clean_text(match.group("reply"))
            reply_dropoff = strip_dropoff_marker(reply_text)
            if not quote_text or not has_strong_address_hint(quote_text):
                continue
            if target_dropoff and target_dropoff not in normalize_for_compare(reply_dropoff):
                continue
            if not sender_compatible(current_sender, quote_sender):
                continue
            return {
                "order_type": "reply_merged_order",
                "pickup": quote_text,
                "dropoff": dropoff,
                "reply_sender": current_sender,
                "quote_sender": quote_sender,
                "quote_text": quote_text,
                "reply_text": reply_text,
                "source": {
                    "log_id": candidate.get("log_id"),
                    "tag": candidate.get("tag"),
                    "label": candidate.get("label"),
                },
            }
    return {}


def quality_warnings(pickup: str, dropoff: str, full_text: str) -> list[str]:
    warnings = []
    if dropoff and re.search(r"(路|街|巷|弄|段)\d+$", dropoff):
        warnings.append("dropoff_may_be_truncated")
    if pickup and re.search(r"(路|街|巷|弄|段)\d+$", pickup):
        warnings.append("pickup_may_be_truncated")
    if "解析片段" in (full_text or "") and not dropoff:
        warnings.append("source_contains_parser_fragment_only")
    return warnings


def extract_mw_structured(full_text: str) -> dict:
    pickup = ""
    dropoff = ""
    time_text = ""
    for line in split_lines(source_body(full_text)):
        if line.startswith("時間"):
            time_text = line.split("：", 1)[-1].split(":", 1)[-1].strip()
        if "上車" in line:
            pickup = clean_place(re.split(r"上車[：:●]?", line, maxsplit=1)[-1])
        if "目地" in line or "目的地" in line or "下車" in line:
            dropoff = clean_place(re.split(r"(?:目地|目的地|下車)[：:]?", line, maxsplit=1)[-1])
    return {"pickup": pickup, "dropoff": dropoff, "time_text": time_text}


def parse_parent_lines(full_text: str) -> list[dict]:
    candidates = []
    lines = [line for line in split_lines(source_body(full_text)) if not FIELD_LABEL_RE.search(line)]
    for idx, line in enumerate(lines):
        raw = clean_text(line)
        if not raw:
            continue
        if raw.startswith("解析片段"):
            continue
        if ROUTE_START_RE.match(raw):
            continue

        route_match = ROUTE_STOP_RE.match(raw)
        if route_match and has_strong_address_hint(route_match.group(2)):
            candidates.append(
                {
                    "kind": "route_stop",
                    "index": idx,
                    "prefix": route_match.group(1),
                    "text": clean_place(route_match.group(2)),
                    "raw": raw,
                }
            )
            continue

        arrow_match = DEST_ARROW_RE.match(raw)
        if arrow_match:
            left = clean_place(arrow_match.group(1))
            right = clean_place(arrow_match.group(2))
            if has_strong_address_hint(left) or has_strong_address_hint(right):
                candidates.append(
                    {
                        "kind": "direct_pair",
                        "index": idx,
                        "pickup": left,
                        "dropoff": right,
                        "raw": raw,
                    }
                )
                continue

        prefix_match = ORDER_LINE_PREFIX_RE.match(raw)
        value = clean_place(prefix_match.group(1) if prefix_match else raw)
        time_match = TIME_PREFIX_RE.match(value)
        if time_match:
            value = clean_place(time_match.group(2))
        if has_strong_address_hint(value):
            candidates.append(
                {
                    "kind": "order_line",
                    "index": idx,
                    "text": value,
                    "raw": raw,
                }
            )
    return candidates


def build_route_from_full_text(full_text: str) -> dict:
    lines = split_lines(source_body(full_text))
    if not any(ROUTE_START_RE.match(line) for line in lines):
        return {}
    pickup = ""
    stops = []
    final = ""
    seen_start = False
    for line in lines:
        if ROUTE_START_RE.match(line):
            seen_start = True
            continue
        if not seen_start:
            continue
        stop = ROUTE_STOP_RE.match(line)
        if stop:
            label = stop.group(1)
            place = clean_place(stop.group(2))
            if label == "最後到":
                final = place
            else:
                stops.append(place)
            continue
        if not pickup and has_strong_address_hint(line):
            pickup = clean_place(line)
    if pickup and (stops or final):
        return {"pickup": pickup, "stops": stops, "final_dropoff": final}
    return {}


def route_quality(route: dict) -> int:
    if not route:
        return 0
    return int(bool(route.get("pickup"))) * 2 + len(route.get("stops") or []) + int(bool(route.get("final_dropoff"))) * 3


def choose_best_route(full_text: str, context_candidates: list[dict]) -> tuple[dict, dict]:
    best_route = build_route_from_full_text(full_text)
    best_context = {"label": "原文全文", "text": full_text, "score": route_quality(best_route)}
    for candidate in context_candidates:
        route = build_route_from_full_text(candidate.get("text", ""))
        score = route_quality(route)
        if score > route_quality(best_route):
            best_route = route
            best_context = {**candidate, "score": score}
    return best_route, best_context


def score_text_match(needle: str, haystack: str) -> float:
    n = normalize_for_compare(needle)
    h = normalize_for_compare(haystack)
    if not n or not h:
        return 0.0
    if n in h:
        return min(1.0, max(0.55, len(n) / max(len(h), 1) + 0.35))
    grams = {n[i : i + 2] for i in range(max(len(n) - 1, 0))}
    if not grams:
        return 0.0
    hit = sum(1 for gram in grams if gram in h)
    return hit / len(grams)


def fetch_nearby_logs(conn: sqlite3.Connection, report_id: int, radius: int) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT id, timestamp, tag, message
        FROM system_logs
        WHERE id BETWEEN ? AND ?
        ORDER BY id
        """,
        (report_id - radius, report_id + radius),
    ).fetchall()


def extract_context_candidates(rows: list[sqlite3.Row]) -> list[dict]:
    candidates = []
    for row in rows:
        msg = row["message"] or ""
        if row["tag"] not in {"SHADOW_EVIDENCE", "FOREGROUND_MESSAGE_EVIDENCE", "NOTIF_DROPPED", "AUTO_REPORT"}:
            continue
        for label in ("selected_raw", "parsed_source", "excerpt", "原文全文"):
            value = ""
            if label == "原文全文":
                value = extract_report_full_text(msg)
            else:
                m = re.search(rf"{re.escape(label)}=(.*?)(?=\n[a-zA-Z_]+[=:]|\nnotification_fields:|\nSelected candidates:|\Z)", msg, re.S)
                if m:
                    value = clean_text(m.group(1))
            if value:
                candidates.append(
                    {
                        "log_id": row["id"],
                        "timestamp": row["timestamp"],
                        "tag": row["tag"],
                        "label": label,
                        "text": value,
                    }
                )
    return candidates


def choose_best_context(content: str, full_text: str, candidates: list[dict]) -> dict:
    best = None
    for cand in candidates:
        score = max(score_text_match(content, cand["text"]), score_text_match(full_text, cand["text"]))
        if best is None or score > best["score"]:
            best = {**cand, "score": round(score, 3)}
    return best or {}


def reconstruct_item(conn: sqlite3.Connection, item: dict, radius: int) -> dict:
    report_id = int(item["id"])
    rec = item["reconstructed"]
    err = rec["parser_error_type"]
    rows = fetch_nearby_logs(conn, report_id, radius)
    report_row = next((row for row in rows if row["id"] == report_id), None)
    report_message = report_row["message"] if report_row else ""
    full_text = extract_report_full_text(report_message)
    content = item["content"]
    context_candidates = extract_context_candidates(rows)
    best_context = choose_best_context(content, full_text, context_candidates)

    result = {
        "report_id": report_id,
        "timestamp_local": item["timestamp_local"],
        "error_type": err,
        "content": content,
        "full_text": full_text,
        "status": "needs_manual_review",
        "action": "manual_review",
        "confidence": 0.0,
        "reconstructed": {},
        "evidence": {
            "best_context": {
                "log_id": best_context.get("log_id"),
                "tag": best_context.get("tag"),
                "label": best_context.get("label"),
                "score": best_context.get("score"),
                "text": compact(best_context.get("text", "")),
            }
        },
    }

    route, route_context = choose_best_route(full_text, context_candidates)
    if route:
        result["evidence"]["route_context"] = {
            "log_id": route_context.get("log_id"),
            "tag": route_context.get("tag"),
            "label": route_context.get("label"),
            "score": route_context.get("score"),
            "text": compact(route_context.get("text", "")),
        }
        result.update(
            {
                "status": "reconstructed",
                "action": "merge_route_fragments_into_parent_order",
                "confidence": 0.92,
                "reconstructed": {
                    "order_type": "multi_stop_order",
                    **route,
                },
            }
        )
        return result

    if err == "multi_pickup_revision_or_integrated_context_needed":
        pickups, dropoff = extract_line_labeled_spans(full_text or content)
        if not pickups:
            pickups = extract_pickup_candidates(source_body(full_text or content))
        if pickups and dropoff:
            remarks = extract_context_remarks(full_text or content)
            result.update(
                {
                    "status": "reconstructed",
                    "action": "use_latest_pickup_candidate_and_keep_old_pickups_as_context",
                    "confidence": 0.86,
                    "reconstructed": {
                        "order_type": "revised_or_integrated_order",
                        "pickup": pickups[-1],
                        "dropoff": dropoff,
                        "previous_pickups": pickups[:-1],
                        "remarks": remarks,
                        "quality_warnings": quality_warnings(pickups[-1], dropoff, full_text or content),
                    },
                }
            )
            return result

    if err == "parser_missed_unlabeled_pickup_before_dropoff_tag":
        pickups, dropoff = extract_line_labeled_spans(content)
        if not (pickups and dropoff):
            pickups, dropoff = extract_line_labeled_spans(full_text or content)
        pickup = pickups[-1] if pickups else ""
        if pickup and dropoff:
            result.update(
                {
                    "status": "reconstructed",
                    "action": "recover_unlabeled_pickup_before_dropoff_tag",
                    "confidence": 0.9,
                    "reconstructed": {
                        "order_type": "complete_order",
                        "pickup": pickup,
                        "dropoff": dropoff,
                        "quality_warnings": quality_warnings(pickup, dropoff, full_text or content),
                    },
                }
            )
            return result

    if err == "dropoff_only_context_needed":
        structured = extract_mw_structured(full_text)
        if structured["pickup"] and structured["dropoff"]:
            result.update(
                {
                    "status": "reconstructed",
                    "action": "recover_full_text_labeled_pickup_dropoff",
                    "confidence": 0.9,
                    "reconstructed": {
                        "order_type": "complete_order",
                        **structured,
                        "quality_warnings": quality_warnings(
                            structured["pickup"],
                            structured["dropoff"],
                            full_text,
                        ),
                    },
                }
            )
            return result
        pickups, dropoff = extract_line_labeled_spans(full_text)
        pickup = pickups[-1] if pickups else ""
        if pickup and dropoff:
            result.update(
                {
                    "status": "reconstructed",
                    "action": "recover_full_text_labeled_pickup_dropoff",
                    "confidence": 0.9,
                    "reconstructed": {
                        "order_type": "complete_order",
                        "pickup": pickup,
                        "dropoff": dropoff,
                        "quality_warnings": quality_warnings(pickup, dropoff, full_text),
                    },
                }
            )
            return result

    if err in {"line_code_fragment_needs_context", "time_district_fragment_needs_context"}:
        parent_lines = parse_parent_lines(full_text)
        result.update(
            {
                "status": "context_parent_found" if parent_lines else "cannot_reconstruct_from_available_log",
                "action": "split_parent_order_lines_or_foreground_scan_required",
                "confidence": 0.76 if parent_lines else 0.35,
                "reconstructed": {
                    "order_type": "integrated_or_batch_parent",
                    "parent_candidates": parent_lines,
                },
            }
        )
        return result

    if err == "dropoff_fragment_needs_context":
        reply_merged = resolve_reply_dropoff_by_quote(content, rec.get("dropoff", ""), context_candidates)
        if reply_merged:
            result.update(
                {
                    "status": "reconstructed",
                    "action": "reply_dropoff_merged_by_quote",
                    "confidence": 0.9,
                    "reconstructed": {
                        **reply_merged,
                        "quality_warnings": quality_warnings(
                            reply_merged.get("pickup", ""),
                            reply_merged.get("dropoff", ""),
                            reply_merged.get("quote_text", ""),
                        ),
                    },
                }
            )
            return result
        parent_lines = parse_parent_lines(full_text)
        if parent_lines:
            result.update(
                {
                    "status": "context_parent_found",
                    "action": "merge_dropoff_fragment_into_parent_or_conversation_context",
                    "confidence": 0.72,
                    "reconstructed": {
                        "order_type": "dropoff_fragment",
                        "dropoff": rec.get("dropoff", ""),
                        "parent_candidates": parent_lines,
                    },
                }
            )
        else:
            result.update(
                {
                    "status": "cannot_reconstruct_from_available_log",
                    "action": "foreground_scan_required",
                    "confidence": 0.3,
                    "reconstructed": {"dropoff": rec.get("dropoff", "")},
                }
            )
        return result

    if err == "truncated_notification_context_reconstruction_needed":
        structured = extract_mw_structured(full_text)
        if structured["pickup"] and structured["dropoff"]:
            result.update(
                {
                    "status": "reconstructed",
                    "action": "recover_from_full_notification_text",
                    "confidence": 0.9,
                    "reconstructed": {
                        "order_type": "complete_order",
                        **structured,
                    },
                }
            )
        else:
            result.update(
                {
                    "status": "cannot_reconstruct_from_available_log",
                    "action": "foreground_or_later_notification_scan_required",
                    "confidence": 0.28,
                    "reconstructed": {"order_type": "truncated_notification"},
                }
            )
        return result

    return result


def write_markdown(payload: dict, out_path: Path) -> None:
    lines = [
        "# Context Reconstruction Report",
        "",
        f"- source: `{payload['source_json']}`",
        f"- total_context_items: `{payload['total']}`",
        "",
        "## Status Counts",
    ]
    for key, count in sorted(payload["status_counts"].items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"- {key}: {count}")
    lines += ["", "## Items"]

    for idx, item in enumerate(payload["items"], 1):
        rec = item["reconstructed"]
        lines += [
            "",
            f"### #{idx} id=`{item['report_id']}` `{item['timestamp_local']}`",
            "",
            f"- error_type: `{item['error_type']}`",
            f"- status: `{item['status']}`",
            f"- action: `{item['action']}`",
            f"- confidence: `{item['confidence']}`",
            "",
            "Reconstructed:",
            "",
            "```json",
            json.dumps(rec, ensure_ascii=False, indent=2),
            "```",
            "",
            "Content:",
            "",
            "```text",
            item["content"],
            "```",
        ]
        full = item.get("full_text", "")
        if full and full != item["content"]:
            lines += [
                "",
                "Full Text:",
                "",
                "```text",
                full,
                "```",
            ]
        best = item["evidence"].get("best_context", {})
        if best.get("text"):
            lines += [
                "",
                f"Best context: log_id=`{best.get('log_id')}` tag=`{best.get('tag')}` label=`{best.get('label')}` score=`{best.get('score')}`",
                "",
                "```text",
                best["text"],
                "```",
            ]

    out_path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    configure_stdout()
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--source-json", required=True)
    parser.add_argument("--out-json", required=True)
    parser.add_argument("--out-md", required=True)
    parser.add_argument("--radius", type=int, default=600)
    args = parser.parse_args()

    source = json.loads(Path(args.source_json).read_text(encoding="utf-8"))
    items = [
        item
        for item in source["items"]
        if item["reconstructed"]["parser_error_type"] in REPORT_TYPES_REQUIRING_CONTEXT
    ]

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    reconstructed = [reconstruct_item(conn, item, args.radius) for item in items]
    conn.close()

    status_counts = {}
    action_counts = {}
    for item in reconstructed:
        status_counts[item["status"]] = status_counts.get(item["status"], 0) + 1
        action_counts[item["action"]] = action_counts.get(item["action"], 0) + 1

    payload = {
        "source_json": args.source_json,
        "db": args.db,
        "total": len(reconstructed),
        "status_counts": status_counts,
        "action_counts": action_counts,
        "items": reconstructed,
    }
    Path(args.out_json).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(payload, Path(args.out_md))
    print(json.dumps({"total": len(reconstructed), "status_counts": status_counts, "action_counts": action_counts}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
