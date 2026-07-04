import hashlib
import re
from dataclasses import asdict, dataclass

try:
    from report_reconstruction_model import (
        ParserResult,
        clean_text,
        has_address_hint,
        reconstruct_from_content,
        split_lines,
    )
except Exception:
    ParserResult = None


BACKEND_DECISION_VERSION = "backend-decision-20260701-3"

CAR_CARD_RE = re.compile(r"(?:車號|車牌|車型|車款|車色|駕駛|司機|禁菸|禁煙)\s*[：:]")
ORDER_CUE_RE = re.compile(
    r"(\[P_TAG\]|\[D_TAG\]|上車|下車|下车|目的地|目的|目地|這裡上車|這裡下車|乘車單|市區單|代駕服務|我要叫車|叫車|⬆|⬇|📍)"
)
NO_ORDER_TEXT_RE = re.compile(
    r"(?:"
    r"以\s*下\s*重\s*整|"
    r"以\s*上\s*全\s*派\s*出|全\s*派\s*出|已\s*全\s*派\s*出|"
    r"離開空趟|申請空趟|未回報\s*視同放棄|司機編號\s*不懂|"
    r"你還在路上的話報時就好|稍等一下|學生說買吃的|搓湯圓|"
    r"@\S+\s*⬇️?\s*\d{1,3}\s+\d{2,4}$"
    r")",
    re.I,
)
COLON_TIME_RE = re.compile(r"(?<!\d)([01]?\d|2[0-3])[:：]([0-5]\d)(?!\d)")
FOUR_DIGIT_TIME_RE = re.compile(r"(?<!\d)([01]\d|2[0-3])([0-5]\d)(?!\d)")
NOW_TIME_RE = re.compile(r"(?:現在|即時|馬上|ASAP)")
P_LABEL_RE = re.compile(r"(?:\[P_TAG\]|這裡上車|上車地點|上車地址|上車點|上車|乘車地點|出發地|起點|我要叫車|☝️|☝|⬆️|⬆|📍這裡上車)\s*[:：●•．.]?\s*")
D_LABEL_RE = re.compile(r"(?:\[D_TAG\]|這裡下車|下車地點|下車地址|下車點|下車|下车|目的地|目的|目地|終點|⬇️|⬇|📍這裡下車|(?<![客暫])下(?=\s|[\u4e00-\u9fffA-Za-z0-9]))\s*[:：●•．.]?\s*")
FIELD_STOP_RE = re.compile(r"^(?:時間|日期|備註|人數|電話|Line名字|名字|車款|車牌|車色|車號|費用|金額|⚠️|👪|⏰)")
NOISE_LINE_RE = re.compile(r"^(?:[-—_=]{3,}|[♡➖─━]+|禁菸|禁煙|禁食|路線導航為準|未指定)")
TEMPLATE_LINE_RE = re.compile(r"^(?:MW市區單|MW代駕服務|V市區單|TR優質共乘|.*派車單.*|.*叫車格式.*)$", re.I)
TEMPLATE_PICKUP_ONLY_RE = re.compile(r"^(?:[【\[]?.{0,40}(?:叫車|派車單|叫車格式|市區單|代駕服務).{0,20}[】\]]?)$", re.I)
MW_TEMPLATE_RE = re.compile(r"(?:MW市區單|Line名字|上車[：:●•]|目地|目的)", re.I)
ROUTE_CODE_RE = re.compile(r"^[KMDGVＫＭＤＧＶ]\s*(?=[\u4e00-\u9fffA-Za-z0-9])", re.I)
LEADING_TIME_RE = re.compile(r"^(?:[KMDGVＫＭＤＧＶ]\s*)?(?:[01]\d|2[0-3])[:：]?[0-5]\d\s*")
TIME_ONLY_RE = re.compile(r"^(?:[KMDGVＫＭＤＧＶ]\s*)?(?:[01]?\d|2[0-3])[:：]?[0-5]\d$")
COMPLETE_ADDRESS_RE = re.compile(r"(?:路|街|巷|弄|大道|段).{0,24}\d+(?:號|之\d+|弄|巷)|\d+號")
PLACE_HINT_RE = re.compile(
    r"(?:區|市|縣|路|街|巷|弄|號|段|站|機場|桃機|T1|T2|高鐵|醫院|診所|商工|學校|飯店|hotel|Hotel|HOTEL|KTV|好樂迪|錢櫃|SOGO|sogo|捷運|7-11|萊爾富|全家|統一|百貨|廣場|公園)"
)
REMARK_RE = re.compile(r"(?:費用|金額|客下|暫下|匯款|轉帳|平台|陪聊天|行李|代墊|買票|高鐵票|備註|優惠|乘車券|最短里程|現金|\$\s*\d+|\d+\s*[／/]\s*\d+)")
PASSENGER_OR_CARGO_RE = re.compile(r"(?:\d+\s*(?:人|位)|人數|行李|嬰兒|兒童|輪椅|寵物|盆栽|立放|貨物|物件)")
ROUTE_TO_RE = re.compile(r"^(?:先到|再到|到|至)\s*(.+)$")
ADDRESS_CONTINUATION_RE = re.compile(
    r"^(?:[一二三四五六七八九十\d]+段)?\s*\d+(?:之\d+)?(?:號|号|巷|弄)"
    r"|^\d+(?:之\d+)?號"
)
ROUTE_STOP_PREFIX_RE = re.compile(r"^(?:先到|再到|最後到|接著到|然後到|先去|再去|最後去)\s*")
ROUTE_STOP_SEPARATOR_RE = re.compile(
    r"\s*[，,、]\s*(?:先到|再到|最後到|接著到|然後到|先去|再去|最後去)\s*"
)


@dataclass
class BackendOrderDecision:
    is_order: bool
    pickup: str = ""
    dropoff: str = ""
    remarks: str = ""
    order_time: str = ""
    order_time_type: str = "unknown"
    confidence: float = 0.0
    can_auto_reply: bool = False
    likely_truncated: bool = False
    risk_flags: tuple[str, ...] = ()
    matched_rules: tuple[str, ...] = ()
    failure_reason: str = ""
    order_type: str = "unknown"


def normalize_space(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "").replace("\r", "\n")).strip()


def strip_sender_prefix(value: str) -> str:
    return re.sub(r"^\s*[^：:\n]{1,28}\s*[：:]\s*", "", value or "").strip()


def strip_route_code_prefix(value: str) -> str:
    if re.match(r"^\s*MW\b|^\s*MW市區單", value or "", re.I):
        return (value or "").strip()
    return ROUTE_CODE_RE.sub("", value or "", count=1).strip()


def strip_leading_time(value: str) -> str:
    return LEADING_TIME_RE.sub("", value or "", count=1).strip()


def clean_field_value(value: str) -> str:
    value = strip_sender_prefix(value)
    value = ROUTE_STOP_PREFIX_RE.sub("", value).strip()
    value = ROUTE_STOP_SEPARATOR_RE.sub(" / ", value).strip()
    value = re.sub(r"\[(?:P|D)_TAG\]", "", value)
    value = re.sub(r"^(?:我要叫車|叫車|這裡上車|這裡下車)\s*", "", value).strip()
    value = strip_leading_time(value)
    value = strip_route_code_prefix(value)
    value = re.sub(r"^[：:●\s]+", "", value).strip()
    value = re.sub(r"^\s*\d+\s*[\.．、)]\s*", "", value).strip()
    value = re.sub(r"(?:日期|人數|備註|電話|Line名字|名字)\s*[：:].*$", "", value).strip()
    value = re.sub(r"(?:\d{2,5}\s*[／/]\s*\d{1,4}|優惠卷|優惠券|乾淨|現金|轉帳).*$", "", value).strip()
    return value.strip("：:，,。 ")


def is_mw_template_block(value: str) -> bool:
    return bool(MW_TEMPLATE_RE.search(value or ""))


def remove_embedded_dropoff_from_pickup(pickup: str, dropoff: str) -> str:
    pickup = (pickup or "").strip()
    dropoff = (dropoff or "").strip()
    if not pickup or not dropoff:
        return pickup
    pickup_key = re.sub(r"\s+", "", pickup)
    dropoff_key = re.sub(r"\s+", "", dropoff)
    if not dropoff_key or len(pickup_key) <= len(dropoff_key) + 2:
        return pickup
    if pickup_key.endswith(dropoff_key):
        cleaned = re.sub(r"\s*" + re.escape(dropoff) + r"\s*$", "", pickup).strip()
        if cleaned and cleaned != pickup:
            return cleaned
    return pickup


def extract_time_text(text: str) -> tuple[str, str]:
    compact = normalize_space(text)
    if re.search(r"(?:時間|時段)\s*[：:]\s*(?:現在|即時)", compact) or re.search(r"(?:\b現在\b|即時|ASAP)", compact, re.I):
        return "現在", "immediate"
    labelled = re.search(r"(?:預約|叫車時間|時間)\s*[：:]\s*([0-2]?\d[:：]?[0-5]\d|[0-2]?\d\s*點)", compact)
    if labelled:
        raw = labelled.group(1).replace("：", ":").replace(" ", "")
        if raw.endswith("點"):
            return f"{int(raw[:-1]):02d}:00", "reservation"
        match = COLON_TIME_RE.search(raw) or FOUR_DIGIT_TIME_RE.search(raw)
        if match:
            return f"{int(match.group(1)):02d}:{match.group(2)}", "reservation"
    match = FOUR_DIGIT_TIME_RE.search(compact)
    if match:
        return f"{int(match.group(1)):02d}:{match.group(2)}", "reservation"
    if NOW_TIME_RE.search(compact):
        return "現在", "immediate"
    return "", "unknown"


def line_has_address(value: str) -> bool:
    if ParserResult is not None:
        try:
            return bool(has_address_hint(value))
        except Exception:
            pass
    return bool(re.search(r"(市|縣|區|鄉|鎮|路|街|段|巷|弄|號|大道|車站|捷運|機場|醫院|飯店|社區|大樓|學校)", value or ""))


def has_complete_pickup(value: str) -> bool:
    return bool(COMPLETE_ADDRESS_RE.search(value or ""))


def looks_like_address_continuation(value: str) -> bool:
    text = clean_field_value(value)
    if not text:
        return False
    if re.search(r"(市|縣|區|路|街|大道|站|機場|高鐵|飯店|hotel|HOTEL)", text, re.I):
        return False
    return bool(ADDRESS_CONTINUATION_RE.search(text))


def merge_location_continuation(base: str, continuation: str) -> str:
    left = clean_field_value(base)
    right = clean_field_value(continuation)
    if not left:
        return right
    if not right:
        return left
    if left.endswith(right) or right in left:
        return left
    return f"{left}{right}"


def line_has_place_hint(value: str) -> bool:
    original = value or ""
    if TEMPLATE_LINE_RE.fullmatch(original.strip()):
        return False
    value = clean_field_value(value)
    if not value or TIME_ONLY_RE.fullmatch(value):
        return False
    if TEMPLATE_LINE_RE.fullmatch(value) or FIELD_STOP_RE.search(value) or NOISE_LINE_RE.search(value):
        return False
    if CAR_CARD_RE.search(value):
        return False
    if len(value) < 2:
        return False
    return bool(line_has_address(value) or PLACE_HINT_RE.search(value))


def is_bad_location_value(value: str) -> bool:
    value = clean_field_value(value)
    if not value:
        return True
    if TEMPLATE_LINE_RE.fullmatch(value) or NOISE_LINE_RE.search(value):
        return True
    if re.search(r"(?:未指定|最短路線|主動私回金|加入主群|徵司機|回金|月費|價差|跑帳不負責)", value):
        return True
    if REMARK_RE.search(value) and not line_has_place_hint(value):
        return True
    return False


def split_inline_dropoff(value: str) -> tuple[str, str]:
    if REMARK_RE.search(value or ""):
        return "", ""
    normalized = clean_field_value(value)
    match = re.match(r"(.{2,60}?)(?:下車|下车|下|到|至)(.{1,70})$", normalized)
    if not match:
        return "", ""
    pickup = clean_field_value(match.group(1))
    dropoff = clean_field_value(match.group(2))
    if pickup and dropoff and line_has_place_hint(pickup) and looks_like_route_endpoint(dropoff):
        return pickup, dropoff
    return "", ""


def looks_like_route_endpoint(value: str) -> bool:
    text = clean_field_value(value)
    if not text or len(text) < 2:
        return False
    if TEMPLATE_LINE_RE.fullmatch(text) or NOISE_LINE_RE.search(text):
        return False
    if line_has_place_hint(text):
        return True
    return bool(re.search(r"[\u4e00-\u9fff]{2,}", text))


def extract_remarks(text: str) -> str:
    remarks: list[str] = []
    for raw in re.split(r"\n+| {2,}", clean_text(text) if ParserResult is not None else text):
        line = strip_sender_prefix(raw.strip())
        if not line:
            continue
        if re.match(r"^[+＋]?\s*(?:時間|日期|上車時間|叫車時間)\s*[：:]", line):
            continue
        if re.fullmatch(r"\d{1,2}/\d{1,2}\s*(?:[01]?\d|2[0-3])[:：]?[0-5]\d", line):
            continue
        if REMARK_RE.search(line) or PASSENGER_OR_CARGO_RE.search(line):
            cleaned = line.strip()
            if cleaned and cleaned not in remarks:
                remarks.append(cleaned)
    return " / ".join(remarks)


def split_candidate_blocks(text: str) -> list[str]:
    cleaned = clean_text(text) if ParserResult is not None else normalize_space(text).replace(" ", "\n")
    blank_blocks = [block.strip() for block in re.split(r"\n\s*\n+", cleaned) if block.strip()]
    if len(blank_blocks) >= 2:
        route_like_blocks = [block for block in blank_blocks if is_blank_block_complete_route(block)]
        if len(route_like_blocks) >= 2 and len(route_like_blocks) == len(blank_blocks):
            return route_like_blocks

    lines = split_lines(cleaned) if ParserResult is not None else [x.strip() for x in cleaned.splitlines() if x.strip()]
    blocks: list[list[str]] = []
    current: list[str] = []
    current_has_order_cue = False
    current_has_address = False
    for line in lines:
        if NOISE_LINE_RE.search(line):
            continue
        line_has_order_cue = bool(ORDER_CUE_RE.search(line))
        line_has_addr = bool(line_has_place_hint(line))
        line_starts_route_code_time = bool(re.match(r"^[A-Za-zＡ-Ｚａ-ｚＭＫＤＧＶ]\s*(?:[01]?\d|2[0-3])[:：]?[0-5]\d\b", line))
        starts_new_order = bool(
            current
            and (
                (
                    current_has_address
                    and line_has_order_cue
                    and (P_LABEL_RE.search(line) or re.match(r"^(?:MW|V|TR|H\.H|🚕).*?(?:市區單|乘車單|代駕服務)", line))
                )
                or (current_has_order_cue and line_starts_route_code_time)
            )
            and current_has_order_cue
        )
        if starts_new_order:
            blocks.append(current)
            current = []
            current_has_order_cue = False
            current_has_address = False
        current.append(line)
        current_has_order_cue = current_has_order_cue or line_has_order_cue
        current_has_address = current_has_address or line_has_addr
    if current:
        blocks.append(current)
    result = [
        "\n".join(block).strip()
        for block in blocks
        if any(line_has_address(x) or line_has_place_hint(x) or ORDER_CUE_RE.search(x) for x in block)
    ]
    return result or [text]


def is_blank_block_complete_route(block: str) -> bool:
    lines = split_lines(block) if ParserResult is not None else [x.strip() for x in block.splitlines() if x.strip()]
    if len(lines) < 2:
        return False
    dropoff_index = -1
    for index, line in enumerate(lines):
        if D_LABEL_RE.search(strip_sender_prefix(line)):
            dropoff_index = index
            break
    if dropoff_index <= 0:
        return False
    before_dropoff = lines[:dropoff_index]
    pickup_label_seen = any(P_LABEL_RE.search(strip_sender_prefix(line)) for line in before_dropoff)
    pickup_place_seen = any(
        line_has_place_hint(clean_field_value(strip_sender_prefix(line)))
        for line in before_dropoff
        if not TIME_ONLY_RE.fullmatch(strip_sender_prefix(line))
    )
    dropoff_line = strip_sender_prefix(lines[dropoff_index])
    dropoff_value = clean_field_value(D_LABEL_RE.sub("", dropoff_line, count=1))
    trailing_dropoff_seen = bool(dropoff_value and looks_like_route_endpoint(dropoff_value))
    if not trailing_dropoff_seen:
        trailing_dropoff_seen = any(
            looks_like_route_endpoint(clean_field_value(strip_sender_prefix(line)))
            for line in lines[dropoff_index + 1 :]
            if not FIELD_STOP_RE.search(strip_sender_prefix(line))
        )
    return bool((pickup_label_seen or pickup_place_seen) and trailing_dropoff_seen)


def direct_label_extract(text: str) -> tuple[str, str]:
    pickup_parts: list[str] = []
    dropoff_parts: list[str] = []
    place_sequence: list[str] = []
    mode = ""
    pending_unlabeled_address = ""
    pending_unlabeled_place = ""
    for raw in re.split(r"\n+| {2,}", clean_text(text) if ParserResult is not None else text):
        line = raw.strip()
        if not line:
            continue
        line_for_label = strip_sender_prefix(line)
        if FIELD_STOP_RE.search(line):
            mode = ""
        if REMARK_RE.search(line_for_label) and not (P_LABEL_RE.search(line_for_label) or D_LABEL_RE.search(line_for_label)):
            mode = ""
            continue
        inline_pickup, inline_dropoff = split_inline_dropoff(line)
        if inline_pickup and inline_dropoff:
            pickup_parts.append(inline_pickup)
            dropoff_parts.append(inline_dropoff)
            mode = ""
            continue
        p = P_LABEL_RE.search(line_for_label)
        d = D_LABEL_RE.search(line_for_label)
        if p and d and p.start() < d.start():
            pickup_value = clean_field_value(line_for_label[p.end():d.start()])
            dropoff_value = clean_field_value(line_for_label[d.end():])
            if pickup_value:
                pickup_parts.append(pickup_value)
            if dropoff_value:
                dropoff_parts.append(dropoff_value)
            mode = ""
            continue
        if p:
            value = clean_field_value(line_for_label[p.end():])
            before_label = clean_field_value(line_for_label[:p.start()])
            if not value and before_label and line_has_place_hint(before_label):
                value = before_label
            if value:
                pickup_parts.append(value)
            mode = "pickup"
            continue
        if d:
            if not pickup_parts:
                if pending_unlabeled_address:
                    pickup_parts.append(pending_unlabeled_address)
                elif pending_unlabeled_place:
                    pickup_parts.append(pending_unlabeled_place)
            value = clean_field_value(line_for_label[d.end():])
            if value:
                dropoff_parts.append(value)
            mode = "dropoff"
            continue
        cleaned_line = clean_field_value(line_for_label)
        if mode == "pickup" and pickup_parts and looks_like_address_continuation(cleaned_line):
            pickup_parts[-1] = merge_location_continuation(pickup_parts[-1], cleaned_line)
            continue
        if mode == "dropoff" and dropoff_parts and looks_like_address_continuation(cleaned_line):
            dropoff_parts[-1] = merge_location_continuation(dropoff_parts[-1], cleaned_line)
            continue
        if TEMPLATE_LINE_RE.fullmatch(cleaned_line) or NOISE_LINE_RE.search(cleaned_line):
            mode = ""
            continue
        route_to = ROUTE_TO_RE.match(cleaned_line)
        if route_to:
            if not pickup_parts:
                if pending_unlabeled_address:
                    pickup_parts.append(pending_unlabeled_address)
                elif pending_unlabeled_place:
                    pickup_parts.append(pending_unlabeled_place)
            dropoff_value = clean_field_value(route_to.group(1))
            if dropoff_value:
                dropoff_parts.append(dropoff_value)
            mode = "dropoff"
            continue
        if mode == "pickup" and line_has_place_hint(cleaned_line):
            pickup_parts.append(cleaned_line)
        elif mode == "dropoff" and line_has_place_hint(cleaned_line):
            dropoff_parts.append(cleaned_line)
        elif line_has_address(cleaned_line) and not re.match(r"^[➜→>]", line.strip()):
            pending_unlabeled_address = cleaned_line
            if cleaned_line not in place_sequence:
                place_sequence.append(cleaned_line)
        elif line_has_place_hint(cleaned_line):
            pending_unlabeled_place = cleaned_line
            if cleaned_line not in place_sequence:
                place_sequence.append(cleaned_line)
    if not pickup_parts and not dropoff_parts:
        if len(place_sequence) >= 2:
            pickup_parts.append(place_sequence[0])
            dropoff_parts.append(place_sequence[1])
        elif len(place_sequence) == 1:
            pickup_parts.append(place_sequence[0])
    elif pickup_parts and not dropoff_parts and len(place_sequence) >= 2:
        pickup_key = re.sub(r"\s+", "", pickup_parts[0])
        first_key = re.sub(r"\s+", "", place_sequence[0])
        if pickup_key in first_key or first_key in pickup_key:
            dropoff_parts.append(place_sequence[1])
    pickup = " ".join(x for x in pickup_parts if x)
    dropoff = " ".join(x for x in dropoff_parts if x)
    return pickup.strip(), dropoff.strip()


def route_extract(text: str) -> tuple[str, str]:
    normalized = normalize_space(text)
    match = re.search(r"(.{2,60}?)(?:➜|->|到|去|前往)(.{2,70})", normalized)
    if not match:
        return "", ""
    pickup = clean_field_value(match.group(1))
    dropoff = clean_field_value(match.group(2))
    if (line_has_address(pickup) or line_has_place_hint(pickup)) and looks_like_route_endpoint(dropoff):
        return pickup, dropoff
    return "", ""


def reconstruct_block(block: str) -> BackendOrderDecision:
    time_text, time_type = extract_time_text(block)
    remarks = extract_remarks(block)
    pickup, dropoff = direct_label_extract(block)
    matched_rules = ["backend_direct_labels"] if (pickup or dropoff) else []

    if not pickup and not dropoff:
        pickup, dropoff = route_extract(block)
        if pickup or dropoff:
            matched_rules.append("backend_route")

    reconstruction = None
    if ParserResult is not None:
        try:
            reconstruction = reconstruct_from_content(block, ParserResult())
        except Exception:
            reconstruction = None
        if reconstruction:
            if not pickup:
                pickup = reconstruction.pickup
            if not dropoff:
                dropoff = reconstruction.dropoff
            if not time_text:
                time_text = reconstruction.time_text
                time_type = "reservation" if time_text else time_type
            matched_rules.append(f"reconstruct:{reconstruction.order_type}")

    if is_bad_location_value(pickup):
        pickup = ""
    if is_bad_location_value(dropoff):
        dropoff = ""
    if pickup and dropoff:
        pickup = remove_embedded_dropoff_from_pickup(pickup, dropoff)

    address_lines = [
        clean_field_value(strip_sender_prefix(line))
        for line in re.split(r"\n+| {2,}", block)
        if line_has_place_hint(strip_sender_prefix(line)) and not FIELD_STOP_RE.search(strip_sender_prefix(line))
    ]
    address_lines = [line for line in address_lines if line]
    if not pickup and not dropoff:
        if len(address_lines) >= 2:
            pickup, dropoff = address_lines[0], address_lines[1]
            matched_rules.append("backend_two_address_lines")
        elif len(address_lines) == 1:
            pickup = address_lines[0]
            matched_rules.append("backend_single_address_line")
    elif pickup and not dropoff and len(address_lines) >= 2:
        pickup_key = re.sub(r"\s+", "", pickup)
        first_key = re.sub(r"\s+", "", address_lines[0])
        if pickup_key in first_key or first_key in pickup_key:
            dropoff = address_lines[1]
            matched_rules.append("backend_two_address_lines_dropoff_repair")

    is_order = bool(pickup or dropoff)
    mw_template_missing_dropoff = bool(is_mw_template_block(block) and pickup and not dropoff)
    strong_pickup_only = bool(pickup and not dropoff and has_complete_pickup(pickup) and not mw_template_missing_dropoff)
    likely_truncated = bool(is_order and (not pickup or not dropoff) and ORDER_CUE_RE.search(block) and not strong_pickup_only)
    risk_flags: list[str] = []
    failure_reason = ""
    confidence = 0.0
    order_type = "noise_or_unknown"
    if reconstruction:
        confidence = float(reconstruction.confidence or 0.0)
        order_type = reconstruction.order_type or order_type
        failure_reason = reconstruction.parser_error_type or ""
    if is_order:
        if pickup and dropoff:
            confidence = max(confidence, 0.84)
            order_type = "complete_order"
        elif pickup:
            confidence = max(confidence, 0.78 if strong_pickup_only else 0.68)
            order_type = "pickup_only"
            if mw_template_missing_dropoff:
                likely_truncated = True
                risk_flags.append("R8")
                failure_reason = "mw_template_missing_dropoff"
                matched_rules.append("mw_template_missing_dropoff_guard")
            elif not strong_pickup_only:
                risk_flags.append("R3")
                failure_reason = failure_reason or "pickup_only_missing_dropoff"
        elif dropoff:
            confidence = max(confidence, 0.62)
            order_type = "dropoff_only"
            risk_flags.append("R8")
            failure_reason = failure_reason or "dropoff_only_context_needed"
    elif ORDER_CUE_RE.search(block) and any(line_has_place_hint(line) for line in re.split(r"\n+| {2,}", block)):
        likely_truncated = True
        failure_reason = "template_missing_address"

    if likely_truncated:
        risk_flags.append("R8")

    can_auto_reply = bool(
        is_order
        and pickup
        and (dropoff or strong_pickup_only)
        and not likely_truncated
        and confidence >= 0.74
        and not CAR_CARD_RE.search(block)
    )
    if not can_auto_reply and is_order and "R8" not in risk_flags and (not pickup or confidence < 0.74):
        risk_flags.append("R8")

    return BackendOrderDecision(
        is_order=is_order,
        pickup=pickup,
        dropoff=dropoff,
        remarks=remarks,
        order_time=time_text,
        order_time_type=time_type,
        confidence=round(confidence, 2),
        can_auto_reply=can_auto_reply,
        likely_truncated=likely_truncated,
        risk_flags=tuple(dict.fromkeys(risk_flags)),
        matched_rules=tuple(dict.fromkeys(matched_rules or ["backend_no_rule"])),
        failure_reason=failure_reason,
        order_type=order_type,
    )


def resolve_notification(raw_text: str, group_name: str = "", dispatcher: str = "") -> dict:
    text = clean_text(raw_text) if ParserResult is not None else normalize_space(raw_text)
    if not text:
        orders: list[BackendOrderDecision] = []
    elif NO_ORDER_TEXT_RE.search(text):
        orders = []
    elif CAR_CARD_RE.search(text) and not ORDER_CUE_RE.search(text):
        orders = []
    else:
        orders = [reconstruct_block(block) for block in split_candidate_blocks(text)]
        if any(order.is_order for order in orders):
            orders = [order for order in orders if order.is_order]
            if len(orders) > 1:
                orders = [
                    order
                    for order in orders
                    if not (
                        order.pickup
                        and not order.dropoff
                        and TEMPLATE_PICKUP_ONLY_RE.fullmatch(order.pickup.strip())
                    )
                ]
        else:
            orders = [order for order in orders if order.likely_truncated]

    decision_id = hashlib.sha1(f"{group_name}\n{dispatcher}\n{text}".encode("utf-8", "ignore")).hexdigest()[:16]
    return {
        "status": "success",
        "source": "backend",
        "parser_version": BACKEND_DECISION_VERSION,
        "decision_id": decision_id,
        "order_count": len(orders),
        "orders": [asdict(order) for order in orders],
    }
