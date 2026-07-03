from __future__ import annotations

import argparse
import json
from pathlib import Path

from evaluate_order_extraction_model_v2 import DEFAULT_CORRECTIONS, evaluate, write_html, write_json
from order_extraction_rules import get_order_extraction_rules


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--corrections", default=str(DEFAULT_CORRECTIONS))
    parser.add_argument("--out-json", default="runtime_exports/order_extraction_hot_reload_validation.json")
    parser.add_argument("--out-html", default="runtime_exports/order_extraction_hot_reload_validation.html")
    parser.add_argument("--min-exact-rate", type=float, default=0.90)
    parser.add_argument("--require-model-beats-parser", action="store_true", default=True)
    args = parser.parse_args()

    rules = get_order_extraction_rules(force_reload=True)
    payload = evaluate(Path(args.corrections), use_memory=False)
    payload["hot_reload_ruleset_version"] = rules.ruleset_version
    payload["validation"] = {
        "min_exact_rate": args.min_exact_rate,
        "require_model_beats_parser": args.require_model_beats_parser,
        "passed": True,
        "failures": [],
    }

    failures: list[str] = []
    if payload["model_exact_rate"] < args.min_exact_rate:
        failures.append("model_exact_rate_below_minimum")
    if args.require_model_beats_parser:
        if payload["model_exact_rate"] < payload["parser_exact_rate"]:
            failures.append("model_exact_rate_below_parser")
        if payload["model_field_rate"] < payload["parser_field_rate"]:
            failures.append("model_field_rate_below_parser")

    payload["validation"]["failures"] = failures
    payload["validation"]["passed"] = not failures
    write_json(Path(args.out_json), payload)
    write_html(Path(args.out_html), payload)

    print(
        json.dumps(
            {
                "passed": not failures,
                "ruleset": rules.ruleset_version,
                "total": payload["total"],
                "parser_exact_rate": payload["parser_exact_rate"],
                "model_exact_rate": payload["model_exact_rate"],
                "parser_field_rate": payload["parser_field_rate"],
                "model_field_rate": payload["model_field_rate"],
                "failures": failures,
                "out_json": args.out_json,
                "out_html": args.out_html,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
