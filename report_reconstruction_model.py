import argparse
import json
import re
import sqlite3
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path


TPE = timezone(timedelta(hours=8))
UTC = timezone.utc

REPORT_TAGS = ("MANUAL_REPORT", "AUTO_REPORT")
ADDRESS_HINT_RE = re.compile(r"(市|縣|區|鄉|鎮|路|街|段|巷|弄|號|大道|車站|捷運站|機場|社區|校區|護專|大學|學校|門口|大樓|醫院|飯店|商旅|超商|全家|7-11)")
STRONG_ADDRESS_HINT_RE = re.compile(r"(路|街|段|巷|弄|號|大道|車站|捷運站|機場|社區|校區|護專|大學|學校|門口|大樓|醫院|飯店|商旅|超商|全家|7-11)")
TIME_RE = re.compile(r"(?:(?:預約|時間)[:：]?\s*)?(\d{1,2})[:：](\d{2})")
FARE_RE = re.compile(r"(\$?\d{2,5}\s*[／/]\s*\d{1,4}|固\s*\$?\d+|\$\s*\d+)")
P_TAG_RE = re.compile(r"(?:\[P_TAG\]|這裡上車|上車地點|上車地址|上車點|上車|乘車地點|出發地|起點|我要叫車|叫車|⬆️|⬆|🔼|▲|📍這裡上車)\s*[:：]?\s*")
D_TAG_RE = re.compile(r"(?:\[D_TAG\]|這裡下車|下車地點|下車地址|下車點|下車|下车|目的地|目的|目地|終點|⬇️|⬇|🔽|▼|📍這裡下車|(?<![客暫])下(?=\s|[\u4e00-\u9fffA-Za-z0-9]))\s*[:：]?\s*")
SENDER_PREFIX_RE = re.compile(r"^\s*[^:\n：]{1,24}\s*[:：]\s*")
DISTRICT_PREFIX_RE = re.compile(r"^(台北|北市|新北|桃園|基隆|三重|蘆洲|淡水|北投|士林|大同|中山|松山|信義|大安|萬華|中正|文山|內湖|南港|板橋|新莊|泰山|五股|林口|八里|汐止|中和|永和|土城|樹林|新店|三峽|龜山|蘆竹|中壢|平鎮|桃園區|機場)$")
CONTINUATION_PREFIX_RE = re.compile(r"^(旁|旁邊|附近|對面|門口|樓下|地下|社區|全家|7-11|便利商店|停|靠|近|內|外|隔壁)")
FIELD_LABEL_RE = re.compile(r"^(時間|日期|備註|名字|Line名字|乘客|人數|電話|車款|車牌|顏色|中停|中停地點|停靠|發送訂單對象|原因|風險|規則|來源|疑似通知截斷|通知欄位摘要)[:：]")
WEAK_PLACE_RE = re.compile(r"^.{1}$")
ORDER_HEADER_RE = re.compile(r"^(?:[A-Z]\s*)?(?:MW|V)?\s*(?:市區單|代駕服務|乘車單|訂單|機場預約單)$", re.I)
SEPARATOR_RE = re.compile(r"^[\-—─━_＝=]{3,}$")
ROUTE_CONTINUATION_RE = re.compile(r"^(先到|再到|中停|停靠)(.+)$")
LINE_CODE_PREFIX_RE = re.compile(r"^[A-Z]\s*(?=[\u4e00-\u9fff\d])", re.I)
LINE_CODE_TIME_PREFIX_RE = re.compile(r"^[A-Z]\s*(?:\d{4}|\d{1,2}[:：]\d{2})\s*(?=\S)", re.I)
RESERVATION_HEADER_ONLY_RE = re.compile(
    r"^(?:⏰)?(?:預約|叫車時間|時間)?(?:\d{1,2}/\d{1,2})?(?:\d{1,2}[:：]\d{2}|\d{4})(?:尚未到轉發時間)?$"
)
TIME_DISTRICT_FRAGMENT_RE = re.compile(r"^(?:\d{3,4}\s*)?(?:台北|北市|新北|桃園|基隆|三重|蘆洲|淡水|北投|士林|大同|中山|松山|信義|大安|萬華|中正|文山|內湖|南港|板橋|新莊|泰山|五股|林口|八里|汐止|中和|永和|土城|樹林|新店|三峽|龜山|蘆竹|中壢|平鎮)$")
SHORT_LINE_CODE_FRAGMENT_RE = re.compile(r"^[A-Z]\s*[\u4e00-\u9fff]{1,2}$")


@dataclass
class ParserResult:
    pickup: str = ""
    dropoff: str = ""
    reason: str = ""
    risk: str = ""
    source_group: str = ""


@dataclass
class Reconstruction:
    is_order: bool
    order_type: str
    pickup: str
    dropoff: str
    time_text: str
    remarks: str
    confidence: float
    parser_error_type: str
    reason: str


def parse_local_time(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=TPE)


def local_to_utc_text(value: str) -> str:
    return parse_local_time(value).astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")


def local_to_epoch_ms(value: str) -> int:
    return int(parse_local_time(value).timestamp() * 1000)


def clean_text(text: str) -> str:
    text = (text or "").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def normalize_for_compare(text: str) -> str:
    return re.sub(r"[\s,，。:：()（）\[\]【】]+", "", text or "").lower()


def extract_after_label(report_message: str, label: str) -> str:
    pattern = re.compile(rf"{re.escape(label)}:\s*(.*?)(?=\n(?:內容|發現符號|解析上車|解析下車|發送訂單對象|來源|原因|風險|規則|疑似通知截斷|通知欄位摘要):|\Z)", re.S)
    match = pattern.search(report_message or "")
    return clean_text(match.group(1)) if match else ""


def parse_report_message(message: str) -> tuple[str, ParserResult]:
    content = extract_after_label(message, "內容")
    parser = ParserResult(
        pickup=extract_after_label(message, "解析上車"),
        dropoff=extract_after_label(message, "解析下車"),
        reason=extract_after_label(message, "原因"),
        risk=extract_after_label(message, "風險"),
        source_group=extract_after_label(message, "來源"),
    )
    if parser.pickup.startswith("發送訂單對象"):
        parser.pickup = ""
    if parser.dropoff.startswith("發送訂單對象"):
        parser.dropoff = ""
    return content, parser


def strip_sender(line: str) -> str:
    return SENDER_PREFIX_RE.sub("", line or "").strip()


def strip_line_code_prefix(line: str) -> str:
    value = (line or "").strip()
    if value.upper().startswith("MW"):
        return value
    value = LINE_CODE_TIME_PREFIX_RE.sub("", value, count=1).strip()
    return LINE_CODE_PREFIX_RE.sub("", value, count=1).strip()


def is_reservation_header_only_line(line: str) -> bool:
    compact = re.sub(r"\s+", "", line or "").strip("()（）")
    if compact in {"尚未到轉發時間", "未到轉發時間"}:
        return True
    return bool(RESERVATION_HEADER_ONLY_RE.fullmatch(compact))


def is_template_or_noise_line(line: str) -> bool:
    value = strip_line_code_prefix(strip_sender(line)).strip()
    if not value:
        return True
    if is_reservation_header_only_line(value):
        return True
    if ORDER_HEADER_RE.fullmatch(value):
        return True
    if SEPARATOR_RE.fullmatch(value):
        return True
    if FIELD_LABEL_RE.search(value):
        return True
    if P_TAG_RE.fullmatch(value) or D_TAG_RE.fullmatch(value):
        return True
    if TIME_RE.fullmatch(value):
        return True
    return False


def split_lines(text: str) -> list[str]:
    raw = re.split(r"\n+| {2,}", clean_text(text))
    return [x.strip(" —\t") for x in raw if x.strip(" —\t")]


def has_address_hint(text: str) -> bool:
    return bool(ADDRESS_HINT_RE.search(text or ""))


def has_strong_address_hint(text: str) -> bool:
    return bool(STRONG_ADDRESS_HINT_RE.search(text or ""))


def clean_place_candidate(value: str) -> str:
    value = strip_line_code_prefix(strip_sender(value or "")).strip()
    value = re.sub(r"\[(?:P|D)_TAG\]", "", value)
    value = re.sub(r"^(?:我要叫車|叫車|這裡上車|這裡下車)\s*", "", value).strip()
    value = re.sub(r"^[\]】）)\s]*(?:地點|地|點)[\]】）)\s:：]*", "", value).strip()
    if is_reservation_header_only_line(value):
        return ""
    value = value.strip("：: ●")
    return value


def extract_time(text: str) -> str:
    match = TIME_RE.search(text or "")
    if not match:
        return ""
    return f"{int(match.group(1)):02d}:{match.group(2)}"


def remove_time_and_fare_noise(text: str) -> tuple[str, str]:
    remarks = []
    for m in FARE_RE.finditer(text or ""):
        remarks.append(m.group(0).strip())
    cleaned = FARE_RE.sub(" ", text or "")
    cleaned = TIME_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned, " ".join(dict.fromkeys(remarks))


def extract_labeled_spans(text: str) -> tuple[str, str]:
    normalized = clean_text(text)
    pickup = ""
    dropoff = ""

    # Prefer line-aware extraction when labels are line based. This prevents
    # unrelated fields such as time/date/remarks from being absorbed into
    # pickup or dropoff.
    lines = split_lines(normalized)
    current = None
    pickup_parts = []
    dropoff_parts = []
    pending_unlabeled_address = ""
    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        normalized_line = strip_line_code_prefix(strip_sender(line))
        if is_template_or_noise_line(normalized_line):
            current = None
            continue
        p_inline = P_TAG_RE.search(line)
        d_inline = D_TAG_RE.search(line)
        if p_inline and d_inline and p_inline.start() < d_inline.start():
            p_value = clean_place_candidate(line[p_inline.end():d_inline.start()])
            d_value = clean_place_candidate(line[d_inline.end():])
            if p_value:
                pickup_parts.append(p_value)
            if d_value:
                dropoff_parts.append(d_value)
            current = None
            continue
        if p_inline:
            value = clean_place_candidate(line[p_inline.end():])
            if value:
                pickup_parts.append(value)
            current = "pickup"
            continue
        if d_inline:
            if not pickup_parts and pending_unlabeled_address:
                pickup_parts.append(pending_unlabeled_address)
            value = clean_place_candidate(line[d_inline.end():])
            if value:
                dropoff_parts.append(value)
            current = "dropoff"
            continue
        if FIELD_LABEL_RE.search(line):
            current = None
            continue
        if current == "pickup" and (has_address_hint(line) or CONTINUATION_PREFIX_RE.search(line)):
            pickup_parts.append(strip_line_code_prefix(line))
        elif current == "dropoff" and (has_address_hint(line) or CONTINUATION_PREFIX_RE.search(line)):
            dropoff_parts.append(strip_line_code_prefix(line))
        elif has_strong_address_hint(normalized_line):
            pending_unlabeled_address = normalized_line

    if pickup_parts or dropoff_parts:
        pickup = " ".join(pickup_parts)
        dropoff = " ".join(dropoff_parts)
        pickup, _ = remove_time_and_fare_noise(pickup)
        dropoff, _ = remove_time_and_fare_noise(dropoff)
        return pickup.strip("：: ●"), dropoff.strip("：: ●")

    p_match = P_TAG_RE.search(normalized)
    d_match = D_TAG_RE.search(normalized)
    if p_match and d_match and p_match.start() < d_match.start():
        pickup = normalized[p_match.end():d_match.start()].strip()
        tail = normalized[d_match.end():].strip()
        next_p = P_TAG_RE.search(tail)
        if next_p:
            tail = tail[:next_p.start()].strip()
        dropoff = tail
    elif p_match:
        pickup = normalized[p_match.end():].strip()
    elif d_match:
        dropoff = normalized[d_match.end():].strip()

    pickup, _ = remove_time_and_fare_noise(pickup)
    dropoff, _ = remove_time_and_fare_noise(dropoff)
    return pickup.strip("：: "), dropoff.strip("：: ")


def has_multiple_pickup_markers(text: str) -> bool:
    return len(P_TAG_RE.findall(text or "")) >= 2


def extract_pickup_candidates(text: str) -> list[str]:
    candidates = []
    for raw_line in split_lines(text):
        p_inline = P_TAG_RE.search(raw_line)
        if not p_inline:
            continue
        tail = raw_line[p_inline.end():]
        d_inline = D_TAG_RE.search(tail)
        if d_inline:
            tail = tail[:d_inline.start()]
        value = clean_place_candidate(tail)
        if value:
            candidates.append(value)
    return candidates


def reconstruct_from_content(content: str, parser: ParserResult) -> Reconstruction:
    text = clean_text(content)
    time_text = extract_time(text)
    labeled_pickup, labeled_dropoff = extract_labeled_spans(text)
    _, fare_remarks = remove_time_and_fare_noise(text)
    reasons = []
    confidence = 0.55
    multiple_pickups = has_multiple_pickup_markers(text)

    if labeled_pickup or labeled_dropoff:
        pickup = labeled_pickup
        dropoff = labeled_dropoff
        if multiple_pickups:
            pickup_candidates = extract_pickup_candidates(text)
            if pickup_candidates:
                pickup = pickup_candidates[-1]
                reasons.append("multiple pickup markers detected; latest pickup candidate selected, older pickup kept as context")
            order_type = "multi_pickup_revision_context_needed"
        else:
            order_type = "complete_order" if pickup and dropoff else ("pickup_only" if pickup else "dropoff_only")
        confidence = 0.86 if pickup else 0.68
        reasons.append("explicit pickup/dropoff marker detected")
        if multiple_pickups:
            confidence = 0.78
            reasons.append("requires context to decide old order vs revised pickup vs integrated split")
    else:
        lines = split_lines(text)
        stripped = [strip_line_code_prefix(strip_sender(line)) for line in lines]
        stripped = [
            line for line in stripped
            if line and not FARE_RE.fullmatch(line) and not is_template_or_noise_line(line)
        ]
        pickup = ""
        dropoff = ""

        route_continuations = []
        for line in stripped:
            match = ROUTE_CONTINUATION_RE.match(line)
            if match and has_address_hint(match.group(2)):
                route_continuations.append(match.group(2).strip())

        if len(lines) == 1 and SHORT_LINE_CODE_FRAGMENT_RE.fullmatch(strip_sender(lines[0]).strip()):
            pickup = ""
            dropoff = ""
            order_type = "line_code_fragment_context_needed"
            confidence = 0.62
            reasons.append("line-code fragment requires nearby order context")
        elif route_continuations and len(route_continuations) == len(stripped):
            pickup = ""
            dropoff = " ".join(route_continuations)
            order_type = "route_continuation_context_needed"
            confidence = 0.72
            reasons.append("route continuation fragment requires parent order context")
        elif len(stripped) >= 2 and DISTRICT_PREFIX_RE.fullmatch(stripped[0]) and has_address_hint(stripped[1]):
            pickup = stripped[0] + stripped[1]
            order_type = "pickup_only"
            confidence = 0.82
            reasons.append("district prefix followed by road address treated as pickup-only")
        elif len(stripped) >= 1 and TIME_DISTRICT_FRAGMENT_RE.fullmatch(stripped[0]):
            pickup = ""
            dropoff = ""
            order_type = "time_district_fragment_context_needed"
            confidence = 0.66
            reasons.append("time/district fragment requires parent order context")
        elif len(stripped) >= 1 and has_strong_address_hint(stripped[0]):
            pickup = stripped[0]
            order_type = "pickup_only"
            confidence = 0.70
            reasons.append("single address-like line treated as pickup-only")
        else:
            pickup = parser.pickup if parser.pickup and parser.pickup != "地址解析中..." else ""
            dropoff = parser.dropoff
            order_type = "unknown"
            confidence = 0.35
            reasons.append("insufficient text evidence, fallback to parser")

        if not pickup and not dropoff and any(ORDER_HEADER_RE.fullmatch(strip_line_code_prefix(strip_sender(line))) for line in lines):
            order_type = "truncated_template_missing_address"
            confidence = 0.78
            reasons.append("template/header has no address payload")

    # Repair common parser split: continuation phrase was promoted into dropoff.
    if pickup and dropoff and CONTINUATION_PREFIX_RE.search(dropoff) and not D_TAG_RE.search(text):
        pickup = f"{pickup}{dropoff}"
        dropoff = ""
        order_type = "pickup_only"
        confidence = max(confidence, 0.84)
        reasons.append("dropoff looked like pickup continuation phrase")

    # If parser split a district prefix into dropoff but content shows pickup-only shape, correct it.
    if (
        parser.dropoff
        and DISTRICT_PREFIX_RE.fullmatch(parser.dropoff)
        and parser.pickup
        and not labeled_dropoff
        and has_address_hint(parser.pickup)
    ):
        pickup = parser.dropoff + parser.pickup
        dropoff = ""
        order_type = "pickup_only"
        confidence = max(confidence, 0.86)
        reasons.append("parser dropoff is district prefix; merged into pickup")

    if dropoff and WEAK_PLACE_RE.fullmatch(dropoff):
        dropoff = ""
        if multiple_pickups:
            order_type = "integrated_multi_pickup"
        else:
            order_type = "pickup_only" if pickup else "noise_or_unknown"
        confidence = min(confidence, 0.62)
        reasons.append("dropoff was a one-character weak fragment and was removed")

    if not pickup and dropoff and (DISTRICT_PREFIX_RE.fullmatch(dropoff) or (not has_strong_address_hint(dropoff) and len(dropoff) <= 4)):
        order_type = "dropoff_fragment_context_needed"
        confidence = min(confidence, 0.62)
        reasons.append("dropoff fragment requires parent order context")

    is_order = bool(pickup or dropoff)
    if not is_order and order_type not in {
        "truncated_template_missing_address",
        "time_district_fragment_context_needed",
        "line_code_fragment_context_needed",
    }:
        order_type = "noise_or_unknown"

    parser_error_type = classify_parser_error(parser, pickup, dropoff, order_type)
    return Reconstruction(
        is_order=is_order,
        order_type=order_type,
        pickup=pickup,
        dropoff=dropoff,
        time_text=time_text,
        remarks=fare_remarks,
        confidence=round(confidence, 2),
        parser_error_type=parser_error_type,
        reason="; ".join(reasons),
    )


def classify_parser_error(parser: ParserResult, pickup: str, dropoff: str, order_type: str) -> str:
    p0 = normalize_for_compare(parser.pickup)
    d0 = normalize_for_compare(parser.dropoff)
    p1 = normalize_for_compare(pickup)
    d1 = normalize_for_compare(dropoff)
    if p0 == p1 and d0 == d1:
        return "parser_matches_model"
    if order_type == "multi_pickup_revision_context_needed":
        return "multi_pickup_revision_or_integrated_context_needed"
    if order_type == "route_continuation_context_needed":
        return "route_continuation_fragment_needs_context"
    if order_type == "truncated_template_missing_address":
        return "truncated_notification_context_reconstruction_needed"
    if order_type == "time_district_fragment_context_needed":
        return "time_district_fragment_needs_context"
    if order_type == "dropoff_fragment_context_needed":
        return "dropoff_fragment_needs_context"
    if order_type == "line_code_fragment_context_needed":
        return "line_code_fragment_needs_context"
    if order_type == "noise_or_unknown" and not pickup and not dropoff:
        return "insufficient_fragment_or_noise"
    if not pickup and dropoff and has_strong_address_hint(dropoff):
        return "dropoff_only_context_needed"
    if parser.pickup in ("", "地址解析中...") and pickup and dropoff:
        return "parser_missed_unlabeled_pickup_before_dropoff_tag"
    if d0 and d1 and d1 in d0 and d0 != d1:
        return "label_artifact_cleaned_from_dropoff"
    if parser.dropoff and not dropoff and DISTRICT_PREFIX_RE.fullmatch(parser.dropoff):
        return "district_prefix_misclassified_as_dropoff"
    if parser.dropoff and not dropoff and CONTINUATION_PREFIX_RE.search(parser.dropoff):
        return "continuation_phrase_misclassified_as_dropoff"
    if order_type == "pickup_only" and parser.dropoff:
        return "pickup_only_misread_as_complete_order"
    if parser.pickup and pickup and normalize_for_compare(parser.pickup) in p1 and not parser.dropoff and not dropoff:
        return "parser_partial_pickup"
    return "parser_model_disagreement"


def fetch_reports(conn: sqlite3.Connection, since_utc: str, until_utc: str) -> list[sqlite3.Row]:
    tags_sql = ",".join("?" for _ in REPORT_TAGS)
    return conn.execute(
        f"""
        SELECT id, timestamp, tag, message
        FROM system_logs
        WHERE timestamp >= ? AND timestamp < ?
          AND tag IN ({tags_sql})
        ORDER BY timestamp ASC, id ASC
        """,
        (since_utc, until_utc, *REPORT_TAGS),
    ).fetchall()


def fetch_nearby(conn: sqlite3.Connection, timestamp_utc: str, limit: int = 8) -> list[dict]:
    return [
        dict(r)
        for r in conn.execute(
            """
            SELECT id, timestamp, tag, message
            FROM system_logs
            WHERE timestamp >= datetime(?, '-180 seconds')
              AND timestamp <= datetime(?, '+180 seconds')
              AND tag IN ('SHADOW_EVIDENCE','ATTEMPT_RECORD','NOTIF_DROPPED','NOTIF_SUPPRESSED','INGEST_UPDATE_TIMING')
            ORDER BY ABS(strftime('%s', timestamp) - strftime('%s', ?)) ASC, id DESC
            LIMIT ?
            """,
            (timestamp_utc, timestamp_utc, timestamp_utc, limit),
        )
    ]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--since-local", required=True)
    parser.add_argument("--until-local", required=True)
    parser.add_argument("--out-json", required=True)
    parser.add_argument("--out-md", required=True)
    args = parser.parse_args()

    since_utc = local_to_utc_text(args.since_local)
    until_utc = local_to_utc_text(args.until_local)
    since_ms = local_to_epoch_ms(args.since_local)
    until_ms = local_to_epoch_ms(args.until_local)

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row

    reports = fetch_reports(conn, since_utc, until_utc)
    results = []
    for row in reports:
        content, parser_result = parse_report_message(row["message"] or "")
        reconstruction = reconstruct_from_content(content, parser_result)
        results.append(
            {
                "id": row["id"],
                "timestamp_utc": row["timestamp"],
                "timestamp_local": (
                    datetime.strptime(row["timestamp"], "%Y-%m-%d %H:%M:%S")
                    .replace(tzinfo=UTC)
                    .astimezone(TPE)
                    .strftime("%Y-%m-%d %H:%M:%S")
                ),
                "tag": row["tag"],
                "content": content,
                "parser_result": asdict(parser_result),
                "reconstructed": asdict(reconstruction),
                "nearby": fetch_nearby(conn, row["timestamp"]),
            }
        )

    counts = {}
    for item in results:
        key = item["reconstructed"]["parser_error_type"]
        counts[key] = counts.get(key, 0) + 1

    runtime_counts = {
        "runtime_events": [
            dict(r)
            for r in conn.execute(
                """
                SELECT tag, COUNT(*) AS count
                FROM runtime_events
                WHERE received_at_ms >= ? AND received_at_ms < ?
                GROUP BY tag
                ORDER BY count DESC
                """,
                (since_ms, until_ms),
            )
        ],
        "audit_reasons": [
            dict(r)
            for r in conn.execute(
                """
                SELECT reason, COUNT(*) AS count
                FROM runtime_audit_entries
                WHERE timestamp_ms >= ? AND timestamp_ms < ?
                GROUP BY reason
                ORDER BY count DESC
                LIMIT 40
                """,
                (since_ms, until_ms),
            )
        ],
    }

    payload = {
        "range": {
            "since_local": args.since_local,
            "until_local": args.until_local,
            "since_utc": since_utc,
            "until_utc": until_utc,
            "since_ms": since_ms,
            "until_ms": until_ms,
        },
        "report_count": len(results),
        "parser_error_type_counts": counts,
        "runtime_counts": runtime_counts,
        "items": results,
    }

    Path(args.out_json).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# Report Reconstruction Model v0",
        "",
        f"- DB: `{Path(args.db).resolve()}`",
        f"- local range: `{args.since_local}` to `< {args.until_local}`",
        f"- utc range: `{since_utc}` to `< {until_utc}`",
        f"- report_count: `{len(results)}`",
        "",
        "## Parser Error Type Counts",
    ]
    for key, value in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"- {key}: {value}")

    lines += ["", "## Items"]
    for idx, item in enumerate(results, 1):
        rec = item["reconstructed"]
        pr = item["parser_result"]
        lines += [
            "",
            f"### #{idx} `{item['tag']}` `{item['timestamp_local']}`",
            "",
            f"- id: `{item['id']}`",
            f"- confidence: `{rec['confidence']}`",
            f"- parser_error_type: `{rec['parser_error_type']}`",
            f"- order_type: `{rec['order_type']}`",
            "",
            "| field | parser | reconstructed |",
            "| --- | --- | --- |",
            f"| pickup | {pr['pickup']} | {rec['pickup']} |",
            f"| dropoff | {pr['dropoff']} | {rec['dropoff']} |",
            f"| time |  | {rec['time_text']} |",
            f"| remarks | {pr['risk']} | {rec['remarks']} |",
            "",
            "Reason:",
            "",
            f"> {rec['reason']}",
            "",
            "Raw content:",
            "",
            "```text",
            item["content"],
            "```",
        ]
    Path(args.out_md).write_text("\n".join(lines), encoding="utf-8")

    print(json.dumps({
        "report_count": len(results),
        "parser_error_type_counts": counts,
        "out_json": args.out_json,
        "out_md": args.out_md,
    }, ensure_ascii=False, indent=2))
    conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
