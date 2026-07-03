from __future__ import annotations

import re

from .message_parser import is_truthy
from .models import LineEventType, ParsedLineEvent, RawLineEvent
from .normalization import make_order_fingerprint


class LineEventParser:
    def parse(self, raw: RawLineEvent) -> ParsedLineEvent:
        payload = raw.payload or {}
        tag = (raw.tag or "").upper()
        pickup = clean_field(payload.get("pickup"))
        dropoff = clean_field(payload.get("dropoff"))
        risk_flags = tuple(
            item.strip()
            for item in str(payload.get("risk_flags", "")).split(",")
            if item.strip()
        )

        event_type = self._determine_event_type(raw, pickup, dropoff)
        if event_type is LineEventType.ORDER_CANDIDATE and pickup:
            fingerprint = make_order_fingerprint(raw.tenant_id, raw.group_id, pickup, dropoff)
        else:
            fingerprint = None

        return ParsedLineEvent(
            raw=raw,
            type=event_type,
            order_fingerprint=fingerprint,
            pickup_text=pickup,
            dropoff_text=dropoff,
            eta_text=clean_field(payload.get("eta_text")),
            bid_keyword=clean_field(payload.get("bid_keyword")),
            confidence=self._confidence(tag, event_type, raw.source_quality, pickup),
            risk_flags=risk_flags,
        )

    def _determine_event_type(
        self,
        raw: RawLineEvent,
        pickup: str,
        dropoff: str,
    ) -> LineEventType:
        tag = (raw.tag or "").upper()
        text = raw.raw_text or ""
        payload = raw.payload or {}

        if tag == "SHADOW_EVIDENCE" and pickup:
            return LineEventType.ORDER_CANDIDATE
        if (
            tag == "FOREGROUND_MESSAGE_EVIDENCE"
            and str(payload.get("classification") or "").upper() == "FOREGROUND_ORDER"
            and pickup
        ):
            return LineEventType.ORDER_CANDIDATE
        if tag == "CONSOLIDATED_DUPLICATE":
            return LineEventType.ORDER_UPDATE
        if tag == "DUPLICATE_CLASSIFICATION":
            return LineEventType.ORDER_UPDATE
        if tag == "COMPETITION_AUDIT":
            return LineEventType.BID
        if tag == "NOTIF_DROPPED" and "car_card_filtered" in text:
            return LineEventType.NOISE

        if is_refresh_command(text):
            return LineEventType.REFRESH_ACTIVE_POOL
        if is_dispatch_notice(text):
            return LineEventType.DISPATCH_NOTICE
        if looks_like_driver_report(text, payload):
            return LineEventType.DRIVER_REPORT
        if pickup or dropoff:
            return LineEventType.ORDER_CANDIDATE
        return LineEventType.UNKNOWN

    def _confidence(
        self,
        tag: str,
        event_type: LineEventType,
        source_quality: str,
        pickup: str,
    ) -> float:
        if event_type is LineEventType.ORDER_CANDIDATE and pickup:
            return 0.8 if source_quality == "SOURCE_SUSPECTED_TRUNCATED" else 0.95
        if event_type in (LineEventType.DISPATCH_NOTICE, LineEventType.REFRESH_ACTIVE_POOL):
            return 0.5
        if event_type is LineEventType.NOISE:
            return 1.0
        if tag == "SHADOW_EVIDENCE":
            return 0.5
        return 0.1


def clean_field(value: object) -> str:
    text = str(value or "").strip()
    if text in ("null", "None", "地址解析中..."):
        return ""
    return text


def is_refresh_command(text: str) -> bool:
    return "以上派出" in text or "以下重整" in text


def is_dispatch_notice(text: str) -> bool:
    return "派出" in text or "得標" in text


def looks_like_driver_report(text: str, payload: dict[str, str]) -> bool:
    compact = re.sub(r"\s+", "", text or "")
    if not compact:
        return False
    if "MW市區單" in compact and "@" in compact:
        return True
    if payload.get("review_reason") == "driver_report":
        return True
    return False
