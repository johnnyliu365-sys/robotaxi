from __future__ import annotations

import json
import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterable

from backend_order_decision import resolve_notification
from order_extraction_rules import OrderExtractionRules, get_order_extraction_rules


DEFAULT_CORRECTIONS = Path("data") / "order_extraction" / "corrections_20260630_user_review.jsonl"
UNKNOWN_DROPOFF_VALUES = {
    "\u8eca\u4e0a\u8aaa",
    "\u8eca\u4e0a\u8b1b",
    "\u4e0a\u8eca\u8aaa",
}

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

PRICE_ONLY_RE = re.compile(r"^(?:[$＄]\s*)?\d{2,5}(?:\s*(?:元|現金|匯款|轉帳))?$")

ADDRESS_CONTINUATION_RE = re.compile(
    r"^(?:[一二三四五六七八九十\d]+段)?\s*\d+(?:之\d+)?(?:號|号|巷|弄)"
    r"|^\d+(?:之\d+)?號"
)
ROUTE_STOP_PREFIX_RE = re.compile(r"^(?:先到|再到|最後到|接著到|然後到|先去|再去|最後去)\s*")
ROUTE_STOP_SEPARATOR_RE = re.compile(
    r"\s*[，,、]\s*(?:先到|再到|最後到|接著到|然後到|先去|再去|最後去)\s*"
)


@dataclass
class ExtractedOrder:
    pickup: str = ""
    dropoff: str = ""
    time: str = ""
    remarks: str = ""
    confidence: float = 0.0
    source: str = "model_v2"
    reason: str = ""


def normalize_text(value: str) -> str:
    value = str(value or "")
    value = value.replace("\r", "\n")
    value = re.sub(r"\s+", "", value)
    return value.lower()


def normalize_field(value: str) -> str:
    value = str(value or "")
    value = re.sub(r"\[(?:P|D)_TAG\]", "", value)
    value = re.sub(r"^(?:我要叫車|叫車|這裡上車|這裡下車)\s*", "", value).strip()
    value = re.sub(r"\s+", "", value)
    return value.lower()


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


class OrderExtractionModelV2:
    """Correction-aware field extraction model.

    This is intentionally constrained: it can use learned corrections and
    learned template overlays, then falls back to the existing parser. It does
    not free-generate addresses.
    """

    def __init__(
        self,
        corrections_path: str | Path = DEFAULT_CORRECTIONS,
        corrections: Iterable[dict] | None = None,
        use_memory: bool = True,
    ) -> None:
        self.corrections_path = Path(corrections_path)
        self._external_corrections = corrections is not None
        self._use_memory = use_memory
        self._corrections_mtime = self._current_corrections_mtime()
        self.corrections = list(corrections) if corrections is not None else read_jsonl(self.corrections_path)
        self.memory = self._build_memory(self.corrections) if use_memory else {}

    def _current_corrections_mtime(self) -> float | None:
        try:
            return self.corrections_path.stat().st_mtime
        except OSError:
            return None

    def _build_memory(self, rows: list[dict]) -> dict[str, dict]:
        return {normalize_text(row.get("raw")): row for row in rows if row.get("raw")}

    def reload_corrections_if_needed(self) -> bool:
        if self._external_corrections:
            return False
        current_mtime = self._current_corrections_mtime()
        if current_mtime == self._corrections_mtime:
            return False
        rows = read_jsonl(self.corrections_path)
        self.corrections = rows
        self.memory = self._build_memory(rows) if self._use_memory else {}
        self._corrections_mtime = current_mtime
        return True

    def memory_row_for(self, raw: str) -> dict | None:
        self.reload_corrections_if_needed()
        return self.memory.get(normalize_text(raw))

    def is_no_order(self, raw: str) -> bool:
        try:
            if get_order_extraction_rules().is_no_order(raw):
                return True
        except Exception:
            pass
        return bool(NO_ORDER_TEXT_RE.search(str(raw or "")))

    def extract(self, raw: str, group: str = "") -> list[ExtractedOrder]:
        memory_row = self.memory_row_for(raw)
        if memory_row:
            return [
                ExtractedOrder(
                    pickup=str(order.get("pickup") or ""),
                    dropoff=str(order.get("dropoff") or ""),
                    time=str(order.get("time") or ""),
                    remarks=str(order.get("remarks") or ""),
                    confidence=0.99,
                    source="manual_correction_memory",
                    reason=str(memory_row.get("id") or "manual_correction"),
                )
                for order in memory_row.get("expected_orders", [])
            ]

        if self.is_no_order(raw):
            return []

        blank_block_orders = self.extract_by_blank_line_blocks(raw, group)
        if blank_block_orders:
            return blank_block_orders

        data_rule_orders = self.extract_by_data_rules(raw, group)
        if data_rule_orders:
            return data_rule_orders

        template_orders = self.extract_by_learned_templates(raw)
        if template_orders:
            return template_orders

        return self.extract_by_parser_fallback(raw, group)

    def extract_by_blank_line_blocks(self, raw: str, group: str = "") -> list[ExtractedOrder]:
        blocks = split_blank_order_blocks(raw)
        if len(blocks) < 2:
            return []

        orders: list[ExtractedOrder] = []
        for block in blocks:
            block_orders = self.extract_by_data_rules(block, group)
            if not block_orders:
                block_orders = self.extract_by_learned_templates(block)
            if len(block_orders) != 1:
                return []
            order = block_orders[0]
            if not (order.pickup and order.dropoff):
                # Integrated messages can end with a truncated pickup-only
                # block. Preserve complete earlier blocks instead of falling
                # back to a cross-block first-pickup/last-dropoff parse.
                if orders and order.pickup and not order.dropoff:
                    continue
                return []
            order.source = f"blank_block_{order.source}"
            order.reason = "blank_line_complete_order_blocks"
            orders.append(order)

        return orders if len(orders) >= 2 else []

    def extract_by_data_rules(self, raw: str, group: str = "") -> list[ExtractedOrder]:
        rules = get_order_extraction_rules()
        if rules.is_no_order(raw):
            return []
        orders: list[ExtractedOrder] = []
        current = _new_working_order()
        mode = ""
        for line in rules.split_lines(raw):
            line = re.sub(r"^\s*[+＋]\s*", "", line).strip()
            line = rules.strip_sender_prefix(line)
            line = re.sub(r"^\s*[+＋]\s*", "", line).strip()
            if not line:
                continue
            if rules.is_template_line(line):
                continue
            if _starts_new_data_order(line, current, rules):
                _append_working_order(orders, current)
                current = _new_working_order()
                mode = ""

            time_text, rest, time_only = _extract_data_time(line)
            if time_text and not current["time"]:
                current["time"] = time_text
            line_for_fields = rest if rest else ("" if time_only else line)
            if not line_for_fields:
                continue
            line_for_fields, trailing_remark = _split_trailing_inline_remark(line_for_fields)

            inline_pickup, inline_dropoff = _split_data_inline_route(line_for_fields, rules)
            if inline_pickup or inline_dropoff:
                if inline_pickup and not current["pickup"]:
                    current["pickup"] = inline_pickup
                if inline_dropoff and not current["dropoff"]:
                    current["dropoff"] = inline_dropoff
                if trailing_remark:
                    _append_remark(current, trailing_remark)
                mode = ""
                continue

            time_from_label, label_rest = _extract_data_label_value(line_for_fields, rules.time_labels)
            if time_from_label is not None:
                parsed_time, _, _ = _extract_data_time(label_rest)
                if parsed_time and not current["time"]:
                    current["time"] = parsed_time
                mode = ""
                continue

            pickup_value, dropoff_value = _extract_data_dual_labels(line_for_fields, rules)
            if pickup_value is not None or dropoff_value is not None:
                if pickup_value:
                    current["pickup"] = pickup_value
                if dropoff_value:
                    current["dropoff"] = dropoff_value
                if trailing_remark:
                    _append_remark(current, trailing_remark)
                mode = ""
                continue

            pickup_value, label_used = _extract_data_label_value(line_for_fields, rules.pickup_labels)
            if pickup_value is not None:
                value = rules.clean_value(pickup_value)
                if value:
                    current["pickup"] = value
                if trailing_remark:
                    _append_remark(current, trailing_remark)
                mode = "pickup"
                continue

            dropoff_value, label_used = _extract_data_label_value(line_for_fields, rules.dropoff_labels)
            if dropoff_value is not None:
                value = rules.clean_value(dropoff_value)
                if _is_unknown_dropoff(value):
                    _append_remark(current, value)
                    if current.get("pickup"):
                        _append_working_order(orders, current)
                        current = _new_working_order()
                    mode = ""
                    continue
                if value:
                    current["dropoff"] = value
                if trailing_remark:
                    _append_remark(current, trailing_remark)
                mode = "dropoff"
                continue

            value = rules.clean_value(line_for_fields)
            if not value:
                continue
            if _is_price_only_line(value) and (current.get("pickup") or current.get("dropoff")):
                _append_remark(current, value)
                continue
            if rules.is_remark_line(value):
                _append_remark(current, value)
                continue
            if mode == "pickup" and current["pickup"] and _looks_like_address_continuation(value):
                current["pickup"] = _merge_location_continuation(current["pickup"], value)
                if trailing_remark:
                    _append_remark(current, trailing_remark)
                continue
            if mode == "dropoff" and current["dropoff"] and _looks_like_address_continuation(value):
                current["dropoff"] = _merge_location_continuation(current["dropoff"], value)
                if trailing_remark:
                    _append_remark(current, trailing_remark)
                continue
            if mode == "pickup" and not current["pickup"]:
                current["pickup"] = value
                if trailing_remark:
                    _append_remark(current, trailing_remark)
                continue
            if mode == "dropoff" and not current["dropoff"]:
                current["dropoff"] = value
                if trailing_remark:
                    _append_remark(current, trailing_remark)
                continue
            if not current["pickup"] and rules.looks_like_place(value):
                current["pickup"] = value
                if trailing_remark:
                    _append_remark(current, trailing_remark)
                mode = "pickup"
                continue
            if current["pickup"] and not current["dropoff"] and rules.looks_like_place(value):
                current["dropoff"] = value
                if trailing_remark:
                    _append_remark(current, trailing_remark)
                mode = "dropoff"
                continue
            if current["pickup"]:
                _append_remark(current, value)
                if trailing_remark:
                    _append_remark(current, trailing_remark)

        _append_working_order(orders, current)
        return orders

    def extract_by_learned_templates(self, raw: str) -> list[ExtractedOrder]:
        text = str(raw or "").strip()
        orders: list[ExtractedOrder] = []

        # Learned from row 395: "我要叫車{pickup}[P_TAG]下{dropoff}".
        match = re.search(
            r"^(?:我要叫車|叫車)?\s*(?P<pickup>.+?)\s*\[P_TAG\]\s*(?:下車?|下车|目的地?|目地|到|去|下)\s*(?P<dropoff>.+?)\s*$",
            text,
            re.S,
        )
        if match:
            pickup = clean_value(match.group("pickup"))
            dropoff = clean_value(match.group("dropoff"))
            if pickup and dropoff:
                return [
                    ExtractedOrder(
                        pickup=pickup,
                        dropoff=dropoff,
                        confidence=0.93,
                        source="learned_template",
                        reason="intent_pickup_tag_dropoff",
                    )
                ]

        # Learned from MW/form rows: explicit line labels with optional spaces.
        pickup_parts: list[str] = []
        dropoff_parts: list[str] = []
        time_text = ""
        mode = ""
        pending_pickup = ""
        for line in split_lines(text):
            if is_template_line(line):
                mode = ""
                continue
            time_match = re.search(r"(?:時間|叫車時間|預約)\s*[：:]?\s*([0-2]?\d[:：]?[0-5]\d|現在|即時)", line)
            if time_match and not time_text:
                time_text = normalize_time(time_match.group(1))
                mode = ""
                continue
            plain_time_match = re.search(r"(?:^|[:：\s])([01]?\d|2[0-3])[:：]?([0-5]\d)$", line)
            if plain_time_match and not time_text:
                time_text = normalize_time(f"{plain_time_match.group(1)}{plain_time_match.group(2)}")
                mode = ""
                continue
            p_match = re.search(r"(?:\[P_TAG\]|這裡上車|上車地點|上車地址|上車點|上車|乘車地點|出發地|起點|☝️|☝|⬆️|⬆)\s*[：:●•．.]?\s*(.+)$", line)
            if p_match:
                value = clean_value(p_match.group(1))
                if value:
                    pickup_parts.append(value)
                mode = "pickup"
                continue
            d_match = re.search(r"(?:\[D_TAG\]|這裡下車|下車地點|下車地址|下車點|下車|下车|目的地|目的|目地|終點|⬇️|⬇)\s*[：:●•．.]?\s*(.+)$", line)
            if d_match:
                if not pickup_parts and pending_pickup:
                    pickup_parts.append(pending_pickup)
                value = clean_value(d_match.group(1))
                if value:
                    dropoff_parts.append(value)
                mode = "dropoff"
                continue
            inline = re.match(r"(?P<pickup>.+?)(?:➜|->|到|去|下)(?P<dropoff>.+)$", line)
            if inline:
                left = clean_value(inline.group("pickup"))
                right = clean_value(inline.group("dropoff"))
                if looks_like_place(left) and right:
                    if not pickup_parts:
                        pickup_parts.append(left)
                    if not dropoff_parts:
                        dropoff_parts.append(right)
                    mode = ""
                    continue
            cleaned_line = clean_value(line)
            if not cleaned_line:
                continue
            if mode == "pickup" and looks_like_place(cleaned_line):
                pickup_parts.append(cleaned_line)
                continue
            if mode == "dropoff" and looks_like_place(cleaned_line):
                dropoff_parts.append(cleaned_line)
                continue
            if looks_like_place(cleaned_line):
                pending_pickup = cleaned_line

        pickup = " ".join(dict.fromkeys(pickup_parts)).strip()
        dropoff = " ".join(dict.fromkeys(dropoff_parts)).strip()
        if pickup or dropoff:
            orders.append(
                ExtractedOrder(
                    pickup=pickup,
                    dropoff=dropoff,
                    time=time_text,
                    confidence=0.88 if pickup and dropoff else 0.72,
                    source="learned_template",
                    reason="line_label_template",
                )
            )
        return orders

    def extract_by_parser_fallback(self, raw: str, group: str = "") -> list[ExtractedOrder]:
        result = resolve_notification(raw, group, "")
        orders = []
        for order in result.get("orders") or []:
            pickup = clean_value(order.get("pickup") or "")
            dropoff = clean_value(order.get("dropoff") or "")
            if not pickup and not dropoff:
                continue
            orders.append(
                ExtractedOrder(
                    pickup=pickup,
                    dropoff=dropoff,
                    time=str(order.get("order_time") or ""),
                    remarks=str(order.get("remarks") or ""),
                    confidence=float(order.get("confidence") or 0.0),
                    source="parser_fallback",
                    reason="backend_order_decision",
                )
            )
        return orders


def _new_working_order() -> dict[str, str]:
    return {"pickup": "", "dropoff": "", "time": "", "remarks": ""}


def _append_remark(order: dict[str, str], value: str) -> None:
    value = str(value or "").strip()
    if not value:
        return
    existing = [part.strip() for part in order.get("remarks", "").split(" / ") if part.strip()]
    if value not in existing:
        existing.append(value)
    order["remarks"] = " / ".join(existing)


def _append_working_order(target: list[ExtractedOrder], order: dict[str, str]) -> None:
    pickup = str(order.get("pickup") or "").strip()
    dropoff = str(order.get("dropoff") or "").strip()
    remarks = str(order.get("remarks") or "").strip()
    if _is_unknown_dropoff(dropoff):
        remarks = " / ".join(part for part in [remarks, dropoff] if part)
        dropoff = ""
    if not pickup and not dropoff:
        return
    confidence = 0.91 if pickup and dropoff else 0.79
    target.append(
        ExtractedOrder(
            pickup=pickup,
            dropoff=dropoff,
            time=str(order.get("time") or "").strip(),
            remarks=remarks,
            confidence=confidence,
            source="data_rules",
            reason="hot_reload_order_extraction_rules",
        )
    )


def _starts_new_data_order(line: str, current: dict[str, str], rules: OrderExtractionRules) -> bool:
    if not (current.get("pickup") or current.get("dropoff")):
        return False
    time_text, rest, time_only = _extract_data_time(line)
    if time_text and (time_only or rest):
        return True
    if _is_route_code_place_start(line, rules):
        return True
    compact = re.sub(r"\s+", "", line or "")
    return bool(re.match(r"^(?:MW|TR|V|H\.H|【).{0,30}(?:市區單|乘車單|叫車)", compact, re.I))


def _is_route_code_place_start(line: str, rules: OrderExtractionRules) -> bool:
    text = str(line or "").strip()
    normalized = text.translate(str.maketrans("ＫＭＤＧＶＲ", "KMDGVR"))
    if re.match(r"^[KMDGVR]\s*(?:[01]?\d|2[0-3])[:：]?[0-5]\d(?:\s|$)", normalized):
        return False
    match = re.match(r"^[KMDGVR]\s*(.+)$", normalized)
    if not match:
        return False
    return rules.looks_like_place(match.group(1))


def _normalize_data_time(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if re.search(r"(?:現在|即時|馬上|ASAP|now)", text, re.I):
        return "現在"
    afternoon = re.search(r"下午\s*([1-9]|1[0-2])(?:[.:：](\d{1,2}))?", text)
    if afternoon:
        hour = int(afternoon.group(1))
        minute = int((afternoon.group(2) or "0").ljust(2, "0")[:2])
        if hour < 12:
            hour += 12
        return f"{hour:02d}:{minute:02d}"
    match = re.search(r"(?<!\d)([01]?\d|2[0-3])[:：](\d{2})(?!\d)", text)
    if match:
        return f"{int(match.group(1)):02d}:{match.group(2)}"
    match = re.search(r"(?<!\d)([01]\d|2[0-3])([0-5]\d)(?!\d)", text)
    if match:
        return f"{int(match.group(1)):02d}:{match.group(2)}"
    return ""


def _extract_data_time(line: str) -> tuple[str, str, bool]:
    text = str(line or "").strip()
    labelled = re.match(r"^(?:時間|叫車時間|上車時間|預約)\s*[：:]\s*(.+)$", text)
    if labelled:
        parsed = _normalize_data_time(labelled.group(1))
        return parsed, "", True
    natural = re.match(r"^預約\s*(.+?)(?:要車)?$", text)
    if natural:
        parsed = _normalize_data_time(natural.group(1))
        return parsed, "", True
    reservation = re.match(r"^[⏰🕒🕓🕘\s]*預約\s*(?:\d{1,2}/\d{1,2}\s*)?(.+)$", text)
    if reservation:
        parsed = _normalize_data_time(reservation.group(1))
        if parsed:
            return parsed, "", True
    leading = re.match(
        r"^(?:[KMDGVＫＭＤＧＶ]\s*)?([01]?\d|2[0-3])[:：]?([0-5]\d)(?:\s+|(?=[\u4e00-\u9fff]))(.+)$",
        text,
    )
    if leading:
        return f"{int(leading.group(1)):02d}:{leading.group(2)}", leading.group(3).strip(), False
    only = re.match(r"^(?:[KMDGVＫＭＤＧＶ]\s*)?([01]?\d|2[0-3])[:：]?([0-5]\d)$", text)
    if only:
        return f"{int(only.group(1)):02d}:{only.group(2)}", "", True
    parsed = _normalize_data_time(text)
    if parsed and re.search(r"(?:現在|即時|馬上|ASAP|now)", text, re.I):
        return parsed, "", True
    return "", text, False


def _label_pattern(label: str) -> str:
    return re.escape(label).replace("\\ ", r"\s*")


def _extract_data_label_value(line: str, labels: tuple[str, ...]) -> tuple[str | None, str]:
    text = str(line or "").strip()
    for label in sorted(labels, key=len, reverse=True):
        if label in {"上", "下"}:
            pattern = rf"^{_label_pattern(label)}\s*(.+)$"
        else:
            pattern = rf"^{_label_pattern(label)}\s*[：:●•．.]?\s*(.*)$"
        match = re.match(pattern, text, re.I)
        if match:
            return match.group(1).strip(), label
    return None, ""


def _extract_data_dual_labels(line: str, rules: OrderExtractionRules) -> tuple[str | None, str | None]:
    text = str(line or "")
    pickup_positions: list[tuple[int, str]] = []
    dropoff_positions: list[tuple[int, str]] = []
    for label in rules.pickup_labels:
        if label in {"上"}:
            continue
        pos = text.find(label)
        if pos >= 0:
            pickup_positions.append((pos, label))
    for label in rules.dropoff_labels:
        if label in {"上", "下"}:
            continue
        pos = text.find(label)
        if pos >= 0:
            dropoff_positions.append((pos, label))
    if not pickup_positions or not dropoff_positions:
        return None, None
    p_pos, p_label = min(pickup_positions)
    d_pos, d_label = min(dropoff_positions)
    if p_pos < d_pos:
        pickup = rules.clean_value(text[p_pos + len(p_label) : d_pos])
        dropoff = rules.clean_value(text[d_pos + len(d_label) :])
        return pickup, dropoff
    dropoff = rules.clean_value(text[d_pos + len(d_label) : p_pos])
    pickup = rules.clean_value(text[p_pos + len(p_label) :])
    return pickup, dropoff


def _split_data_inline_route(line: str, rules: OrderExtractionRules) -> tuple[str, str]:
    text = str(line or "").strip()
    if "[P_TAG]" in text:
        left, right = text.split("[P_TAG]", 1)
        pickup = rules.clean_value(left)
        right = re.sub(r"^\s*(?:下車|下车|下|目的地|目的|目地)\s*[：:]?\s*", "", right)
        dropoff = rules.clean_value(right)
        return pickup, dropoff
    arrow_down = re.match(r"(.+?)[⬇↓]\ufe0f?\s*(.+)$", text)
    if arrow_down:
        pickup = rules.clean_value(arrow_down.group(1))
        dropoff = rules.clean_value(arrow_down.group(2))
        if _is_unknown_dropoff(dropoff):
            return pickup, ""
        if pickup or dropoff:
            return pickup, dropoff
    match = re.match(r"(.+?)(?:下車|下车|下)\s*(.+)$", text)
    if match:
        pickup = rules.clean_value(match.group(1))
        dropoff = rules.clean_value(match.group(2))
        if _is_unknown_dropoff(dropoff):
            return pickup, ""
        if pickup and dropoff and (rules.looks_like_place(pickup) or rules.looks_like_place(dropoff)):
            return pickup, dropoff
    inline_to = re.match(r"(.+?)(?:到|去|前往|至)\s*(.+)$", text)
    if inline_to:
        pickup = rules.clean_value(inline_to.group(1))
        dropoff = rules.clean_value(inline_to.group(2))
        if _is_unknown_dropoff(dropoff):
            return pickup, ""
        if pickup and dropoff and rules.looks_like_place(pickup) and _looks_like_route_endpoint(dropoff, rules):
            return pickup, dropoff
    trailing_pickup = re.match(r"(.+?)(?:上車|乘車)$", text)
    if trailing_pickup:
        pickup = rules.clean_value(trailing_pickup.group(1))
        if pickup:
            return pickup, ""
    arrow = re.match(r"(.+?)(?:->|➜|→)(.+)$", text)
    if arrow:
        pickup = rules.clean_value(arrow.group(1))
        dropoff = rules.clean_value(arrow.group(2))
        if _is_unknown_dropoff(dropoff):
            return pickup, ""
        if pickup or dropoff:
            return pickup, dropoff
    return "", ""


def _is_unknown_dropoff(value: str) -> bool:
    compact = re.sub(r"\s+", "", str(value or ""))
    return compact in UNKNOWN_DROPOFF_VALUES


def _split_trailing_inline_remark(value: str) -> tuple[str, str]:
    text = str(value or "").strip()
    match = re.search(r"\s+([⚠🔴].+)$", text)
    if not match:
        return text, ""
    head = text[: match.start()].strip()
    remark = match.group(1).strip()
    if not head:
        return text, ""
    return head, remark


def _is_price_only_line(value: str) -> bool:
    return bool(PRICE_ONLY_RE.fullmatch(str(value or "").strip()))


def _looks_like_address_continuation(value: str) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    if re.search(r"(市|縣|區|路|街|大道|站|機場|高鐵|飯店|hotel|HOTEL)", text, re.I):
        return False
    return bool(ADDRESS_CONTINUATION_RE.search(text))


def _merge_location_continuation(base: str, continuation: str) -> str:
    left = str(base or "").strip()
    right = str(continuation or "").strip()
    if not left:
        return right
    if not right:
        return left
    if left.endswith(right) or right in left:
        return left
    return f"{left}{right}"


def _looks_like_route_endpoint(value: str, rules: OrderExtractionRules) -> bool:
    text = rules.clean_value(value)
    if not text or len(text) < 2:
        return False
    if rules.is_template_line(text) or rules.is_remark_line(text):
        return False
    if rules.looks_like_place(text):
        return True
    return bool(re.search(r"[\u4e00-\u9fff]{2,}", text))


def split_lines(text: str) -> list[str]:
    return [line.strip() for line in re.split(r"\n+", str(text or "").replace("\r", "\n")) if line.strip()]


def split_blank_order_blocks(text: str) -> list[str]:
    normalized = str(text or "").replace("\r", "\n").strip()
    if not normalized:
        return []
    return [block.strip() for block in re.split(r"\n\s*\n+", normalized) if block.strip()]


def is_template_line(line: str) -> bool:
    compact = re.sub(r"\s+", "", line or "")
    return bool(re.search(r"^(?:[-—_=➖♡]+|MW市區單|MW代駕服務|V市區單|TR優質共乘|.*叫車格式.*|.*派車單.*)$", compact, re.I))


def clean_value(value: str) -> str:
    value = str(value or "").strip()
    value = ROUTE_STOP_PREFIX_RE.sub("", value).strip()
    value = ROUTE_STOP_SEPARATOR_RE.sub(" / ", value).strip()
    value = re.sub(r"\[(?:P|D)_TAG\]", "", value)
    value = re.sub(r"^\s*(?!(?:上車|下車|下车|目的|目地|時間|日期|備註|人數|Line名字)\b)[^：:\n]{1,28}\s*[：:]\s*", "", value).strip()
    value = re.sub(r"^(?:我要叫車|叫車|這裡上車|這裡下車)\s*", "", value).strip()
    value = re.sub(r"^(?:[KMDGVＫＭＤＧＶ]\s*)?(?:[01]\d|2[0-3])[:：]?[0-5]\d\s*", "", value).strip()
    value = re.sub(r"^(?:上車|下車|下车|目的地|目的|目地|時間)\s*[：:●•．.]?\s*", "", value).strip()
    value = re.sub(r"^\s*\d+\s*[\.．、)]\s*", "", value).strip()
    value = re.sub(r"(?:人數|備註|日期|Line名字)\s*[：:].*$", "", value, flags=re.S).strip()
    value = value.strip("：: ●\u3000")
    if value and not re.search(r"[\u4e00-\u9fffA-Za-z0-9]", value):
        return ""
    return value


def normalize_time(value: str) -> str:
    value = str(value or "").strip()
    if value in {"現在", "即時"}:
        return "現在"
    value = value.replace("：", ":")
    match = re.fullmatch(r"([0-2]?\d):?([0-5]\d)", value)
    if match:
        return f"{int(match.group(1)):02d}:{match.group(2)}"
    return value


def looks_like_place(value: str) -> bool:
    return bool(re.search(r"(市|縣|區|路|街|巷|弄|號|段|站|機場|高鐵|飯店|hotel|HOTEL|錢櫃|好樂迪|KTV|SOGO|捷運|7-11|全家|萊爾富)", value or ""))


def orders_to_dicts(orders: list[ExtractedOrder]) -> list[dict]:
    return [asdict(order) for order in orders]
