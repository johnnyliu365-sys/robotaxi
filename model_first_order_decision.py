from __future__ import annotations

import hashlib
from dataclasses import asdict
from pathlib import Path
from typing import Any

from backend_order_decision import BackendOrderDecision, BACKEND_DECISION_VERSION, resolve_notification
from order_extraction_model_v2 import DEFAULT_CORRECTIONS, OrderExtractionModelV2


MODEL_FIRST_DECISION_VERSION = "model-first-order-decision-20260704-1"


_MODEL: OrderExtractionModelV2 | None = None


def get_model() -> OrderExtractionModelV2:
    global _MODEL
    if _MODEL is None:
        _MODEL = OrderExtractionModelV2(Path(DEFAULT_CORRECTIONS))
    return _MODEL


def infer_order_time_type(order_time: str) -> str:
    value = (order_time or "").strip()
    if not value:
        return "unknown"
    if value in {"現在", "即時", "now", "NOW"}:
        return "immediate"
    return "reservation"


def infer_order_type(pickup: str, dropoff: str, order_time_type: str) -> str:
    if pickup and dropoff:
        return "complete_order"
    if pickup:
        return "pickup_only"
    if dropoff:
        return "dropoff_only"
    return "unknown"


def parser_orders_by_key(parser_result: dict[str, Any]) -> set[tuple[str, str, str]]:
    keys = set()
    for order in parser_result.get("orders") or []:
        keys.add(
            (
                compact(order.get("pickup")),
                compact(order.get("dropoff")),
                compact(order.get("order_time")),
            )
        )
    return keys


def parser_has_auto_order(parser_result: dict[str, Any]) -> bool:
    return any(bool(order.get("can_auto_reply")) for order in parser_result.get("orders") or [])


def parser_passthrough(
    parser_result: dict[str, Any],
    reason: str,
    model_order_count: int = 0,
) -> dict[str, Any]:
    result = dict(parser_result)
    result["source"] = "model_first_parser_passthrough"
    result["parser_version"] = f"{MODEL_FIRST_DECISION_VERSION}+parser:{BACKEND_DECISION_VERSION}"
    result["model_first"] = {
        "enabled": True,
        "fallback": reason,
        "parser_version": BACKEND_DECISION_VERSION,
        "parser_order_count": len(parser_result.get("orders") or []),
        "model_order_count": model_order_count,
    }
    return result


def is_no_order_memory(row: dict[str, Any] | None) -> bool:
    if not row:
        return False
    expected_orders = row.get("expected_orders")
    label = str(row.get("expected_label") or row.get("label") or "").strip().lower()
    return expected_orders == [] and label in {"not_order", "no_order", "chat_noise"}


def compact(value: object) -> str:
    return "".join(str(value or "").split()).lower()


def is_mw_template_text(value: str) -> bool:
    text = str(value or "")
    return any(marker in text for marker in ("MW市區單", "Line名字", "上車●", "目地", "目的"))


def apply_mw_missing_dropoff_guard(decision: BackendOrderDecision, raw_text: str) -> bool:
    if not (is_mw_template_text(raw_text) and decision.is_order and decision.pickup and not decision.dropoff):
        return False
    decision.can_auto_reply = False
    decision.likely_truncated = True
    decision.failure_reason = "mw_template_missing_dropoff"
    decision.risk_flags = tuple(dict.fromkeys([*decision.risk_flags, "R8"]))
    decision.matched_rules = tuple(dict.fromkeys([*decision.matched_rules, "mw_template_missing_dropoff_guard"]))
    return True


def guard_parser_result_for_mw_template(parser_result: dict[str, Any], raw_text: str) -> dict[str, Any]:
    if not is_mw_template_text(raw_text):
        return parser_result
    result = dict(parser_result)
    guarded = False
    orders = []
    for order in parser_result.get("orders") or []:
        item = dict(order)
        if item.get("is_order") and item.get("pickup") and not item.get("dropoff"):
            item["can_auto_reply"] = False
            item["likely_truncated"] = True
            item["failure_reason"] = "mw_template_missing_dropoff"
            item["risk_flags"] = list(dict.fromkeys([*(item.get("risk_flags") or []), "R8"]))
            item["matched_rules"] = list(dict.fromkeys([*(item.get("matched_rules") or []), "mw_template_missing_dropoff_guard"]))
            guarded = True
        orders.append(item)
    if guarded:
        result["orders"] = orders
        result["model_first_guard"] = "mw_template_missing_dropoff"
    return result


def build_decision_from_model(order: Any, parser_keys: set[tuple[str, str, str]]) -> BackendOrderDecision:
    pickup = str(getattr(order, "pickup", "") or "").strip()
    dropoff = str(getattr(order, "dropoff", "") or "").strip()
    order_time = str(getattr(order, "time", "") or "").strip()
    remarks = str(getattr(order, "remarks", "") or "").strip()
    confidence = float(getattr(order, "confidence", 0.0) or 0.0)
    source = str(getattr(order, "source", "") or "model")
    reason = str(getattr(order, "reason", "") or "")
    is_order = bool(pickup or dropoff)
    order_time_type = infer_order_time_type(order_time)
    key = (compact(pickup), compact(dropoff), compact(order_time))
    matched_rules = [
        "model_first",
        source,
        reason,
        "parser_agree" if key in parser_keys else "parser_diff",
    ]
    can_auto_reply = bool(is_order and pickup and dropoff and confidence >= 0.70)
    likely_truncated = bool(is_order and (not pickup or not dropoff))
    failure_reason = "" if can_auto_reply else ("model_low_confidence_or_incomplete_order" if is_order else "model_no_order")
    return BackendOrderDecision(
        is_order=is_order,
        pickup=pickup,
        dropoff=dropoff,
        remarks=remarks,
        order_time=order_time,
        order_time_type=order_time_type,
        confidence=confidence,
        can_auto_reply=can_auto_reply,
        likely_truncated=likely_truncated,
        risk_flags=(),
        matched_rules=tuple(x for x in matched_rules if x),
        failure_reason=failure_reason,
        order_type=infer_order_type(pickup, dropoff, order_time_type),
    )


def resolve_notification_model_first(raw_text: str, group_name: str = "", dispatcher: str = "") -> dict[str, Any]:
    raw_text = str(raw_text or "")
    group_name = str(group_name or "")
    dispatcher = str(dispatcher or "")
    parser_result = guard_parser_result_for_mw_template(resolve_notification(raw_text, group_name, dispatcher), raw_text)
    parser_keys = parser_orders_by_key(parser_result)
    model = get_model()
    memory_row = model.memory_row_for(raw_text)
    decision_id = hashlib.sha1(f"model-first\n{group_name}\n{dispatcher}\n{raw_text}".encode("utf-8", "ignore")).hexdigest()[:16]
    if is_no_order_memory(memory_row):
        return {
            "status": "success",
            "source": "model_first_manual_no_order",
            "parser_version": MODEL_FIRST_DECISION_VERSION,
            "decision_id": decision_id,
            "order_count": 0,
            "orders": [],
            "model_first": {
                "enabled": True,
                "fallback": "manual_no_order",
                "correction_id": str(memory_row.get("id") or ""),
                "parser_version": parser_result.get("parser_version") or BACKEND_DECISION_VERSION,
                "parser_order_count": len(parser_result.get("orders") or []),
                "model_order_count": 0,
            },
        }

    if model.is_no_order(raw_text):
        return {
            "status": "success",
            "source": "model_first_pattern_no_order",
            "parser_version": MODEL_FIRST_DECISION_VERSION,
            "decision_id": decision_id,
            "order_count": 0,
            "orders": [],
            "model_first": {
                "enabled": True,
                "fallback": "pattern_no_order",
                "parser_version": parser_result.get("parser_version") or BACKEND_DECISION_VERSION,
                "parser_order_count": len(parser_result.get("orders") or []),
                "model_order_count": 0,
            },
        }

    model_orders = model.extract(raw_text, group_name)
    if model_orders and all(str(getattr(order, "source", "")) == "parser_fallback" for order in model_orders):
        return parser_passthrough(parser_result, "parser_fallback_passthrough", len(model_orders))

    decisions = [build_decision_from_model(order, parser_keys) for order in model_orders]
    mw_guarded = False
    for decision in decisions:
        mw_guarded = apply_mw_missing_dropoff_guard(decision, raw_text) or mw_guarded

    if not any(order.is_order for order in decisions):
        return parser_passthrough(parser_result, "parser_no_model_order", len(model_orders))

    if parser_has_auto_order(parser_result) and not any(order.can_auto_reply for order in decisions) and not mw_guarded:
        return parser_passthrough(parser_result, "parser_stronger_than_model", len(model_orders))

    return {
        "status": "success",
        "source": "model_first_backend",
        "parser_version": MODEL_FIRST_DECISION_VERSION,
        "decision_id": decision_id,
        "order_count": len(decisions),
        "orders": [asdict(order) for order in decisions],
        "model_first": {
            "enabled": True,
            "parser_version": parser_result.get("parser_version") or BACKEND_DECISION_VERSION,
            "parser_order_count": len(parser_result.get("orders") or []),
            "model_order_count": len(decisions),
            "mw_template_guarded": bool(mw_guarded),
        },
    }
