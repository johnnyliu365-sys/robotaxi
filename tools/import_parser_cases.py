import argparse
import hashlib
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = ROOT_DIR / "docs" / "parser_cases_pending.json"
ENV_FILES = [ROOT_DIR / ".env", ROOT_DIR / ".env.agent.local"]
DEFAULT_A_MACHINE_URL = "http://100.124.154.28:5000"
DEFAULT_TAGS = "AUTO_REPORT,FAILED_ORDER,MANUAL_REPORT"
CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


def load_env_files() -> None:
    for path in ENV_FILES:
        if not path.exists():
            continue
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def fetch_json(url: str, timeout: int = 20) -> dict:
    request = urllib.request.Request(url, method="GET")
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read().decode("utf-8", errors="replace")
        if response.status >= 300:
            raise RuntimeError(f"HTTP {response.status}: {body[:500]}")
        return json.loads(body)


def case_id(item: dict, raw_text: str) -> str:
    seed = "|".join(
        [
            str(item.get("id", "")),
            str(item.get("tag", "")),
            str(item.get("timestamp", "")),
            raw_text,
        ]
    )
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:16]


def extract_field(patterns: list[str], text: str) -> str:
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE | re.DOTALL)
        if match:
            return match.group(1).strip()
    return ""


def extract_unicode_symbols(text: str) -> list[str]:
    symbols = sorted(set(re.findall(r"\\u[0-9a-fA-F]{4,6}", text)))
    return symbols


def clean_text(value: object) -> str:
    text = str(value or "")
    return CONTROL_CHARS.sub(" ", text).strip()


def normalize_report_item(item: dict) -> dict:
    message = clean_text(item.get("message", ""))
    tag = clean_text(item.get("tag", ""))

    raw_text = extract_field(
        [
            r"原文全文[:：]\s*(.*?)(?:\n(?:解析片段|內容|發現符號|解析上車|解析下車|原因|規則|來源)[:：]|$)",
            r"解析片段[:：]\s*(.*?)(?:\n(?:內容|發現符號|解析上車|解析下車|原因|規則|來源)[:：]|$)",
            r"內容[:：]\s*(.*?)(?:\n(?:發現符號|解析上車|解析下車|原因|規則|來源)[:：]|$)",
            r"批捆[:：]\s*(.*?)(?:\n[^\n]*(?:蝚西|發現符號|解析上車|解析下車|閫\?\?|來源|靘)|$)",
            r"raw_text[:：]\s*(.*?)(?:\n|$)",
        ],
        message,
    )
    if not raw_text:
        raw_text = message.splitlines()[0].strip() if message else ""

    parsed_pickup = extract_field([r"解析上車[:：]\s*([^\n]+)", r"銝\?[:：]\s*([^\n]+)"], message)
    parsed_dest = extract_field([r"解析下車[:：]\s*([^\n]+)", r"銝\?[:：]\s*([^\n]+)"], message)
    source_group = extract_field([r"來源[:：]\s*([^\n]+)", r"群組[:：]\s*([^\n]+)", r"靘\?[:：]\s*([^\n]+)"], message)
    failure_reason = extract_field([r"原因[:：]\s*([^\n]+)"], message)

    return {
        "id": case_id(item, raw_text),
        "source_log_id": item.get("id"),
        "tag": tag,
        "timestamp": clean_text(item.get("timestamp")),
        "group_name": source_group,
        "raw_text": raw_text,
        "current_parsed_pickup": parsed_pickup,
        "current_parsed_destination": parsed_dest,
        "failure_reason": failure_reason,
        "unicode_symbols": extract_unicode_symbols(message),
        "expected": {
            "pickup": "",
            "destination": "",
            "time": "",
            "remarks": "",
            "should_ignore": False,
        },
        "review_status": "pending",
        "source_message": message,
    }


def load_existing_cases(path: Path) -> list[dict]:
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        return data.get("cases", [])
    if isinstance(data, list):
        return data
    return []


def write_cases(path: Path, cases: list[dict], source_url: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_url": source_url,
        "case_count": len(cases),
        "cases": cases,
    }
    path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")


def import_cases(limit: int, output: Path, tags: str, source_url: str) -> tuple[int, int]:
    query = urllib.parse.urlencode({"tags": tags, "limit": str(limit)})
    url = f"{source_url.rstrip('/')}/get_logs?{query}"
    response = fetch_json(url)
    rows = response.get("data", [])
    if not isinstance(rows, list):
        raise RuntimeError(f"Unexpected response from {url}: missing data list")

    existing = load_existing_cases(output)
    def merge_key(case: dict) -> str:
        source_log_id = case.get("source_log_id")
        tag = case.get("tag")
        if source_log_id is not None and tag:
            return f"log:{tag}:{source_log_id}"
        return f"id:{case.get('id')}"

    by_key = {merge_key(case): case for case in existing if case.get("id")}
    before_count = len(by_key)

    for item in rows:
        case = normalize_report_item(item)
        if case["raw_text"]:
            key = merge_key(case)
            previous = by_key.get(key)
            if previous:
                expected = previous.get("expected") or {}
                review_status = previous.get("review_status", "pending")
                case["expected"] = expected
                case["review_status"] = review_status
            by_key[key] = case

    merged = sorted(
        by_key.values(),
        key=lambda c: str(c.get("timestamp") or ""),
        reverse=True,
    )
    write_cases(output, merged, url)
    return len(merged) - before_count, len(merged)


def main() -> int:
    load_env_files()
    parser = argparse.ArgumentParser(description="Import parser failure cases from Robotaxi A-machine logs.")
    parser.add_argument("--url", default=os.getenv("A_MACHINE_URL", DEFAULT_A_MACHINE_URL))
    parser.add_argument("--limit", type=int, default=200)
    parser.add_argument("--tags", default=DEFAULT_TAGS)
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()

    output = Path(args.output)
    added, total = import_cases(args.limit, output, args.tags, args.url)
    print(f"Imported parser cases: added={added}, total={total}, output={output}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"import_parser_cases failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
