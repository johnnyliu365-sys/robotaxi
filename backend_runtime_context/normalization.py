from __future__ import annotations

import hashlib
import re
import unicodedata


def normalize_text(value: str | None) -> str:
    text = unicodedata.normalize("NFKC", str(value or ""))
    text = re.sub(r"\s+", "", text)
    text = re.sub(r"[^\w\u4e00-\u9fff]", "", text)
    return text.lower()


def normalize_order_match_text(value: str | None) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).strip()
    text = re.sub(r"^[A-Za-zＭｍ]\s*(?=[\u4e00-\u9fff0-9])", "", text)
    text = re.sub(r"^[⭐★●•\s\\/_-]+", "", text)
    text = re.split(r"[🔴🔻▼]+", text, maxsplit=1)[0]
    text = re.sub(r"^(台北市|臺北市|新北市|桃園市|基隆市)", "", text)
    return normalize_text(text)


def make_tenant_group_key(tenant_id: str | None, group_id: str | None) -> str:
    return f"{normalize_text(tenant_id)}:{normalize_text(group_id)}"


def make_fingerprint(group_id: str, pickup_text: str, dropoff_text: str | None) -> str:
    raw = "|".join(
        [
            normalize_text(group_id),
            normalize_order_match_text(pickup_text),
            normalize_order_match_text(dropoff_text),
        ]
    )
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def make_order_fingerprint(
    tenant_id: str | None,
    group_id: str | None,
    pickup_text: str,
    dropoff_text: str | None,
) -> str:
    return make_fingerprint(make_tenant_group_key(tenant_id, group_id), pickup_text, dropoff_text)


def make_event_id(*parts: object) -> str:
    raw = "|".join(str(part or "") for part in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def make_order_id(*parts: object) -> str:
    raw = "|".join(str(part or "") for part in parts)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
