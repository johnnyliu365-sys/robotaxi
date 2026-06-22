from __future__ import annotations

import argparse
import json
import re
import sqlite3
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable


CANCEL_CHANGE_KEYWORDS = (
    "取消",
    "不用",
    "不用去",
    "不用去了",
    "作廢",
    "客取消",
    "改時間",
    "改地點",
    "改地址",
    "改行程",
    "更改時間",
    "更改地點",
    "更改行程",
    "提醒",
    "看群",
    "確認一下",
    "電話",
    "私訊",
)


@dataclass(frozen=True)
class OrderEvidence:
    order_id: str
    group: str
    dispatcher: str
    received_at_ms: int
    pickup: str
    dropoff: str


@dataclass(frozen=True)
class BidEvidence:
    order_id: str
    group: str
    reply_sender: str
    reply_text: str
    reply_received_at_ms: int
    order_received_at_ms: int
    pickup: str
    dropoff: str


@dataclass(frozen=True)
class MentionNotice:
    log_id: int
    timestamp: str
    tag: str
    group: str
    sender: str
    text: str
    received_at_ms: int | None


@dataclass(frozen=True)
class LogMessage:
    log_id: int
    timestamp: str
    tag: str
    group: str
    sender: str
    text: str
    received_at_ms: int | None


@dataclass(frozen=True)
class DispatchCandidate:
    status: str
    reason: str
    group: str
    sender: str
    driver: str
    order_id: str | None
    pickup: str
    dropoff: str
    bid_to_notice_ms: int | None
    notice_timestamp: str
    notice_text: str
    bid_text: str


@dataclass(frozen=True)
class DiagnosticSample:
    status: str
    group: str
    sender: str
    timestamp: str
    text: str
    nearest_bid_sender: str
    nearest_bid_delta_ms: int | None
    nearest_bid_text: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Analyze Robotaxi logs for dispatch/removal candidates without mutating the DB."
    )
    parser.add_argument("--db", default="robotaxi_monitor.db", help="Path to robotaxi_monitor.db")
    parser.add_argument("--since", default="2026-06-06 00:00:00", help="Inclusive local DB timestamp")
    parser.add_argument("--until", default="2026-06-07 00:00:00", help="Exclusive local DB timestamp")
    parser.add_argument("--mention-window-sec", type=int, default=300)
    parser.add_argument("--out-json", default="docs/dispatch_candidates_latest.json")
    parser.add_argument("--out-md", default="docs/dispatch_candidates_latest.md")
    parser.add_argument("--limit-samples", type=int, default=80)
    parser.add_argument("--diagnostic-samples", type=int, default=40)
    return parser.parse_args()


def parse_kv_message(message: str) -> dict[str, str]:
    text = str(message or "")
    result: dict[str, str] = {}

    for part in text.split("; "):
        if "=" in part and "\n" not in part:
            key, value = part.split("=", 1)
            result[key.strip()] = value.strip()

    current_key: str | None = None
    current_value: list[str] = []
    for line in text.splitlines():
        if "=" in line:
            if current_key:
                result[current_key] = "\n".join(current_value).strip()
            key, value = line.split("=", 1)
            current_key = key.strip()
            current_value = [value.strip()]
        elif current_key and not line.endswith(":"):
            current_value.append(line)
    if current_key:
        result[current_key] = "\n".join(current_value).strip()

    return result


def normalize(value: str | None) -> str:
    text = str(value or "").lower()
    text = re.sub(r"\s+", "", text)
    text = re.sub(r"[^\w\u4e00-\u9fff]", "", text)
    return text


def parse_ms(value: str | int | None) -> int | None:
    if value is None:
        return None
    match = re.search(r"-?\d+", str(value))
    return int(match.group(0)) if match else None


def timestamp_to_ms(timestamp: str) -> int | None:
    try:
        dt = datetime.strptime(timestamp, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return int(dt.timestamp() * 1000)


def load_rows(conn: sqlite3.Connection, since: str, until: str) -> list[sqlite3.Row]:
    return conn.execute(
        """
        SELECT id, timestamp, tag, message
        FROM system_logs
        WHERE timestamp >= ? AND timestamp < ?
        ORDER BY timestamp ASC, id ASC
        """,
        (since, until),
    ).fetchall()


def build_evidence(rows: Iterable[sqlite3.Row]) -> tuple[dict[str, OrderEvidence], list[BidEvidence], list[MentionNotice], list[LogMessage]]:
    orders: dict[str, OrderEvidence] = {}
    bids: list[BidEvidence] = []
    mentions: list[MentionNotice] = []
    messages: list[LogMessage] = []

    for row in rows:
        tag = str(row["tag"] or "")
        message = str(row["message"] or "")
        payload = parse_kv_message(message)
        text = (
            payload.get("selected_raw")
            or payload.get("excerpt")
            or payload.get("reply_text")
            or payload.get("notice_text")
            or message
        )
        group, sender = extract_group_sender(payload, message)
        received_at_ms = (
            parse_ms(payload.get("received_at"))
            or parse_ms(payload.get("reply_received_at_ms"))
            or parse_ms(payload.get("notice_received_at_ms"))
            or timestamp_to_ms(row["timestamp"])
        )
        messages.append(
            LogMessage(
                log_id=int(row["id"]),
                timestamp=str(row["timestamp"]),
                tag=tag,
                group=group,
                sender=sender,
                text=text,
                received_at_ms=received_at_ms,
            )
        )

        if tag == "SHADOW_EVIDENCE":
            order_id = payload.get("order_id") or ""
            pickup = payload.get("pickup") or ""
            if order_id and pickup:
                orders[order_id] = OrderEvidence(
                    order_id=order_id,
                    group=payload.get("group") or "",
                    dispatcher=payload.get("dispatcher") or "",
                    received_at_ms=parse_ms(payload.get("received_at")) or timestamp_to_ms(row["timestamp"]) or 0,
                    pickup=pickup,
                    dropoff=payload.get("dropoff") or "",
                )
            continue

        if tag == "COMPETITION_AUDIT":
            order_id = payload.get("order_id") or ""
            reply_sender = payload.get("reply_sender") or ""
            if order_id and reply_sender:
                bids.append(
                    BidEvidence(
                        order_id=order_id,
                        group=payload.get("group") or "",
                        reply_sender=reply_sender,
                        reply_text=payload.get("reply_text") or "",
                        reply_received_at_ms=parse_ms(payload.get("reply_received_at_ms")) or timestamp_to_ms(row["timestamp"]) or 0,
                        order_received_at_ms=parse_ms(payload.get("order_received_at_ms")) or 0,
                        pickup=payload.get("pickup") or "",
                        dropoff=payload.get("dropoff") or "",
                    )
                )
            continue

        if tag == "CLAIM_REPLY_EVIDENCE":
            order_id = payload.get("matched_order_id") or ""
            reply_sender = payload.get("reply_sender") or ""
            if (payload.get("match_status") or "").startswith("UNIQUE_") and order_id and reply_sender:
                bids.append(
                    BidEvidence(
                        order_id=order_id,
                        group=payload.get("group") or "",
                        reply_sender=reply_sender,
                        reply_text=payload.get("reply_text") or "",
                        reply_received_at_ms=parse_ms(payload.get("reply_received_at_ms")) or timestamp_to_ms(row["timestamp"]) or 0,
                        order_received_at_ms=parse_ms(payload.get("matched_order_received_at_ms")) or 0,
                        pickup=payload.get("matched_pickup") or "",
                        dropoff=payload.get("matched_dropoff") or "",
                    )
                )
            continue

        if "@" not in text:
            continue
        mentions.append(
            MentionNotice(
                log_id=int(row["id"]),
                timestamp=str(row["timestamp"]),
                tag=tag,
                group=group,
                sender=sender,
                text=text,
                received_at_ms=received_at_ms,
            )
        )

    return orders, bids, mentions, messages


def extract_group_sender(payload: dict[str, str], message: str) -> tuple[str, str]:
    group = (
        payload.get("group")
        or payload.get("subText")
        or payload.get("conversationTitle")
        or extract_arrow_value(message, "android.subText")
        or extract_arrow_value(message, "android.conversationTitle")
        or extract_arrow_value(message, "android.hiddenConversationTitle")
        or ""
    )
    sender = payload.get("dispatcher") or payload.get("sender") or payload.get("reply_sender") or ""

    title = (
        payload.get("title")
        or extract_arrow_value(message, "android.title")
        or extract_line_value(message, "title")
        or ""
    )
    if title:
        inferred_group, inferred_sender = split_notification_title(title, group)
        group = group or inferred_group
        sender = sender or inferred_sender

    if not sender:
        sender = extract_message_sender(message) or ""
    return group.strip(), sender.strip()


def extract_line_value(message: str, key: str) -> str | None:
    pattern = re.compile(rf"^{re.escape(key)}=(.+)$", re.MULTILINE)
    match = pattern.search(message or "")
    return match.group(1).strip() if match else None


def extract_arrow_value(message: str, key: str) -> str | None:
    pattern = re.compile(rf"^{re.escape(key)}\s*-\>\s*(.+)$", re.MULTILINE)
    match = pattern.search(message or "")
    if not match:
        return None
    value = match.group(1).strip()
    if value.lower() in {"null", "none"}:
        return None
    return value


def split_notification_title(title: str, known_group: str = "") -> tuple[str, str]:
    text = str(title or "").strip()
    if not text:
        return "", ""
    for sep in ("：", ":"):
        if sep not in text:
            continue
        left, right = text.rsplit(sep, 1)
        left = left.strip()
        right = right.strip()
        if known_group and normalize(left) == normalize(known_group):
            return known_group, right
        if known_group and normalize(known_group) in normalize(left):
            return known_group, right
        return left, right
    return known_group, ""


def extract_message_sender(message: str) -> str | None:
    # Android Notification.MessagingStyle dumps often contain sender=Name inside android.messages.
    match = re.search(r"\bsender=([^,}\]]+)", message or "")
    if not match:
        return None
    sender = match.group(1).strip()
    if sender.lower() in {"null", "none"}:
        return None
    return sender


def infer_bid_candidates_from_messages(
    messages: list[LogMessage],
    orders: dict[str, OrderEvidence],
) -> tuple[list[BidEvidence], Counter]:
    order_by_group: dict[str, list[OrderEvidence]] = {}
    for order in orders.values():
        order_by_group.setdefault(normalize(order.group), []).append(order)

    inferred: list[BidEvidence] = []
    stats: Counter = Counter()
    for message in messages:
        if message.tag in {"CLAIM_REPLY_EVIDENCE", "COMPETITION_AUDIT"}:
            stats["already_structured_bid_log"] += 1
            continue
        if message.received_at_ms is None:
            stats["missing_time"] += 1
            continue
        if not message.group or not message.sender:
            stats["missing_group_or_sender"] += 1
            continue
        if has_cancel_or_change(message.text):
            stats["cancel_change_or_reminder"] += 1
            continue
        text = message.text.strip()
        if "@" in text:
            stats["contains_at"] += 1
            continue
        if not looks_like_bid_text(text):
            stats["not_bid_text"] += 1
            continue
        stats["candidate_bid_text"] += 1
        group_orders = [
            order
            for order in order_by_group.get(normalize(message.group), [])
            if 0 <= message.received_at_ms - order.received_at_ms <= 10_000
        ]
        if len(group_orders) != 1:
            if group_orders:
                stats["ambiguous_recent_orders"] += 1
            else:
                stats["no_recent_order"] += 1
            continue
        order = group_orders[0]
        inferred.append(
            BidEvidence(
                order_id=order.order_id,
                group=order.group,
                reply_sender=message.sender,
                reply_text=text,
                reply_received_at_ms=message.received_at_ms,
                order_received_at_ms=order.received_at_ms,
                pickup=order.pickup,
                dropoff=order.dropoff,
            )
        )
        stats["inferred"] += 1
    return inferred, stats


def looks_like_bid_text(text: str) -> bool:
    compact = normalize(text)
    if compact in {"準", "5", "10", "15", "20"}:
        return True
    if re.fullmatch(r".{1,12}(5|10|15|20|準)", compact):
        return True
    return False


def has_cancel_or_change(text: str) -> bool:
    compact = normalize(text)
    return any(normalize(keyword) in compact for keyword in CANCEL_CHANGE_KEYWORDS)


def looks_like_bid_text(text: str) -> bool:
    compact = normalize_bid_text(text)
    if compact in {"\u6e96", "5", "10", "15", "20"}:
        return True
    if has_bid_exclusion_cue(compact):
        return False
    return bool(re.fullmatch(r"[\w\u4e00-\u9fff]{1,24}(5|10|15|20|\u6e96)", compact))


def normalize_bid_text(text: str) -> str:
    value = str(text or "").strip()
    value = re.sub(r"^.{1,32}\s*[:\uFF1A]\s*", "", value)
    value = re.sub(r"^(@\S+\s*)+", "", value)
    value = value.translate(str.maketrans("０１２３４５６７８９", "0123456789"))
    return re.sub(r"\s+", "", value)


def has_bid_exclusion_cue(text: str) -> bool:
    if not text:
        return True
    if "/" in text:
        return True
    cues = (
        "P_TAG",
        "D_TAG",
        "\u4e0a\u8eca",
        "\u4e0b\u8eca",
        "\u76ee\u5730",
        "\u76ee\u7684",
        "\u6642\u9593",
        "\u65e5\u671f",
        "\u5099\u8a3b",
        "\u4e2d\u9014",
        "\u53eb\u8eca",
        "\u4e58\u8eca",
        "\u822a\u73ed",
        "\u7de8\u865f",
        "\u8eca\u6b3e",
        "\u8eca\u578b",
        "\u8eca\u724c",
        "\u8eca\u8272",
        "\u99d5\u99db",
        "\u540d\u7a31",
        "\u540d\u5b57",
    )
    if any(cue.lower() in text.lower() for cue in cues):
        return True
    return bool(re.search(r"(\u8def|\u8857|\u5927\u9053|\u6bb5|\u5df7|\u5f04|\u865f|\u53f7).*\d", text[:-1]))


def match_dispatch_candidates(
    orders: dict[str, OrderEvidence],
    bids: list[BidEvidence],
    mentions: list[MentionNotice],
    mention_window_ms: int,
) -> list[DispatchCandidate]:
    candidates: list[DispatchCandidate] = []

    for notice in mentions:
        if not notice.group or not notice.sender or notice.received_at_ms is None:
            candidates.append(
                DispatchCandidate(
                    status="MENTION_INSUFFICIENT_CONTEXT",
                    reason="missing_group_sender_or_time",
                    group=notice.group,
                    sender=notice.sender,
                    driver="",
                    order_id=None,
                    pickup="",
                    dropoff="",
                    bid_to_notice_ms=None,
                    notice_timestamp=notice.timestamp,
                    notice_text=shorten(notice.text),
                    bid_text="",
                )
            )
            continue

        matching_bids: list[tuple[BidEvidence, int]] = []
        notice_norm = normalize(notice.text)
        for bid in bids:
            driver_norm = normalize(bid.reply_sender)
            if not driver_norm or driver_norm not in notice_norm:
                continue
            if normalize(bid.group) != normalize(notice.group):
                continue
            delta = notice.received_at_ms - bid.reply_received_at_ms
            if delta < 0 or delta > mention_window_ms:
                continue
            order = orders.get(bid.order_id)
            if order and order.dispatcher and normalize(order.dispatcher) != normalize(notice.sender):
                continue
            matching_bids.append((bid, delta))

        if not matching_bids:
            candidates.append(
                DispatchCandidate(
                    status="MENTION_NO_RECENT_BID",
                    reason="no_bid_by_mentioned_driver_in_window",
                    group=notice.group,
                    sender=notice.sender,
                    driver="",
                    order_id=None,
                    pickup="",
                    dropoff="",
                    bid_to_notice_ms=None,
                    notice_timestamp=notice.timestamp,
                    notice_text=shorten(notice.text),
                    bid_text="",
                )
            )
            continue

        unique_order_ids = {bid.order_id for bid, _ in matching_bids}
        best_bid, best_delta = sorted(matching_bids, key=lambda item: item[1])[0]
        order = orders.get(best_bid.order_id)
        status = "DISPATCH_CANDIDATE"
        reason = "recent_bid_and_dispatcher_mention"
        if has_cancel_or_change(notice.text):
            status = "NOT_DISPATCH_CANCEL_CHANGE_REMINDER"
            reason = "cancel_change_or_reminder_keyword"
        elif len(unique_order_ids) > 1:
            status = "AMBIGUOUS_MENTION"
            reason = f"matched_multiple_orders:{len(unique_order_ids)}"

        candidates.append(
            DispatchCandidate(
                status=status,
                reason=reason,
                group=notice.group,
                sender=notice.sender,
                driver=best_bid.reply_sender,
                order_id=best_bid.order_id if len(unique_order_ids) == 1 else None,
                pickup=(order.pickup if order else best_bid.pickup),
                dropoff=(order.dropoff if order else best_bid.dropoff),
                bid_to_notice_ms=best_delta,
                notice_timestamp=notice.timestamp,
                notice_text=shorten(notice.text),
                bid_text=shorten(best_bid.reply_text),
            )
        )

    return candidates


def build_diagnostics(
    mentions: list[MentionNotice],
    bids: list[BidEvidence],
    candidates: list[DispatchCandidate],
    limit: int,
) -> list[DiagnosticSample]:
    non_dispatch = [
        item
        for item in candidates
        if item.status in {"MENTION_NO_RECENT_BID", "MENTION_INSUFFICIENT_CONTEXT", "AMBIGUOUS_MENTION"}
    ][:limit]
    samples: list[DiagnosticSample] = []
    for item in non_dispatch:
        mention = next(
            (
                notice
                for notice in mentions
                if notice.timestamp == item.notice_timestamp and shorten(notice.text) == item.notice_text
            ),
            None,
        )
        nearest_bid, nearest_delta = nearest_bid_for_group(mention, bids) if mention else (None, None)
        samples.append(
            DiagnosticSample(
                status=item.status,
                group=item.group,
                sender=item.sender,
                timestamp=item.notice_timestamp,
                text=item.notice_text,
                nearest_bid_sender=nearest_bid.reply_sender if nearest_bid else "",
                nearest_bid_delta_ms=nearest_delta,
                nearest_bid_text=shorten(nearest_bid.reply_text) if nearest_bid else "",
            )
        )
    return samples


def nearest_bid_for_group(notice: MentionNotice, bids: list[BidEvidence]) -> tuple[BidEvidence | None, int | None]:
    if notice.received_at_ms is None:
        return None, None
    same_group = [
        (bid, abs(notice.received_at_ms - bid.reply_received_at_ms))
        for bid in bids
        if normalize(bid.group) == normalize(notice.group)
    ]
    if not same_group:
        return None, None
    return sorted(same_group, key=lambda item: item[1])[0]


def shorten(text: str, limit: int = 280) -> str:
    normalized = re.sub(r"\s+", " ", str(text or "")).strip()
    return normalized[:limit]


def write_outputs(args: argparse.Namespace, rows_count: int, orders, bids, inferred_bids, bid_inference_stats, mentions, candidates) -> None:
    diagnostics = build_diagnostics(mentions, bids + inferred_bids, candidates, args.diagnostic_samples)
    out = {
        "range": {"since": args.since, "until": args.until},
        "rows_scanned": rows_count,
        "orders": len(orders),
        "bids": len(bids),
        "inferred_bids": len(inferred_bids),
        "bid_inference_stats": dict(bid_inference_stats),
        "mention_notices": len(mentions),
        "status_counts": dict(Counter(item.status for item in candidates)),
        "candidates": [asdict(item) for item in candidates],
        "diagnostic_samples": [asdict(item) for item in diagnostics],
    }

    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    sample_limit = int(args.limit_samples)
    lines = [
        "# Dispatch Candidate Analysis",
        "",
        f"- Range: `{args.since}` -> `{args.until}`",
        f"- Rows scanned: {rows_count}",
        f"- Orders: {len(orders)}",
        f"- Bids: {len(bids)}",
        f"- Inferred bids: {len(inferred_bids)}",
        f"- Mention notices: {len(mentions)}",
        "",
        "## Bid Inference Funnel",
        "",
    ]
    for status, count in bid_inference_stats.most_common():
        lines.append(f"- {status}: {count}")
    lines.extend([
        "",
        "## Status Counts",
        "",
    ])
    for status, count in Counter(item.status for item in candidates).most_common():
        lines.append(f"- {status}: {count}")
    lines.extend(["", "## Candidate Samples", ""])
    for item in candidates[:sample_limit]:
        lines.extend(
            [
                f"### {item.status}",
                "",
                f"- Reason: `{item.reason}`",
                f"- Time: `{item.notice_timestamp}`",
                f"- Group: `{item.group}`",
                f"- Sender: `{item.sender}`",
                f"- Driver: `{item.driver}`",
                f"- Order: `{item.order_id or ''}`",
                f"- Pickup: `{item.pickup}`",
                f"- Dropoff: `{item.dropoff}`",
                f"- Bid -> notice: `{item.bid_to_notice_ms}` ms",
                f"- Bid text: {item.bid_text}",
                f"- Notice text: {item.notice_text}",
                "",
            ]
        )

    lines.extend(["", "## Diagnostic Samples", ""])
    for item in diagnostics:
        lines.extend(
            [
                f"### {item.status}",
                "",
                f"- Time: `{item.timestamp}`",
                f"- Group: `{item.group}`",
                f"- Sender: `{item.sender}`",
                f"- Nearest bid sender: `{item.nearest_bid_sender}`",
                f"- Nearest bid delta: `{item.nearest_bid_delta_ms}` ms",
                f"- Nearest bid text: {item.nearest_bid_text}",
                f"- Mention text: {item.text}",
                "",
            ]
        )

    out_md = Path(args.out_md)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(lines), encoding="utf-8")

    print(json.dumps({k: out[k] for k in ("range", "rows_scanned", "orders", "bids", "inferred_bids", "bid_inference_stats", "mention_notices", "status_counts")}, ensure_ascii=False, indent=2))
    print(f"Wrote {out_json}")
    print(f"Wrote {out_md}")


def main() -> int:
    args = parse_args()
    db_path = Path(args.db)
    if not db_path.exists():
        raise SystemExit(f"DB not found: {db_path}")

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        rows = load_rows(conn, args.since, args.until)
    finally:
        conn.close()

    orders, bids, mentions, messages = build_evidence(rows)
    inferred_bids, bid_inference_stats = infer_bid_candidates_from_messages(messages, orders)
    candidates = match_dispatch_candidates(
        orders,
        bids + inferred_bids,
        mentions,
        mention_window_ms=args.mention_window_sec * 1000,
    )
    write_outputs(args, len(rows), orders, bids, inferred_bids, bid_inference_stats, mentions, candidates)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
