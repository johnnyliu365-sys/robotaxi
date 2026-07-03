from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Pattern


DEFAULT_RULE_DIR = Path("data") / "order_extraction"
ROUTE_STOP_PREFIX_RE = re.compile(r"^(?:先到|再到|最後到|接著到|然後到|先去|再去|最後去)\s*")
ROUTE_STOP_SEPARATOR_RE = re.compile(
    r"\s*[，,、]\s*(?:先到|再到|最後到|接著到|然後到|先去|再去|最後去)\s*"
)


@dataclass(frozen=True)
class RegexRule:
    id: str
    pattern: str
    replacement: str
    flags: str
    compiled: Pattern[str]


@dataclass(frozen=True)
class OrderExtractionRules:
    root: Path
    ruleset_version: str
    file_mtimes: dict[str, float]
    no_order_patterns: tuple[RegexRule, ...]
    cleanup_rules: tuple[RegexRule, ...]
    pickup_labels: tuple[str, ...]
    dropoff_labels: tuple[str, ...]
    time_labels: tuple[str, ...]
    stop_labels: tuple[str, ...]
    template_headers: tuple[str, ...]
    place_hints: tuple[str, ...]
    remark_cues: tuple[str, ...]
    route_code_prefixes: tuple[str, ...]

    def is_stale(self) -> bool:
        for name, previous_mtime in self.file_mtimes.items():
            path = self.root / name
            if not path.exists() or path.stat().st_mtime != previous_mtime:
                return True
        return False

    def is_no_order(self, text: str) -> bool:
        value = str(text or "")
        return any(rule.compiled.search(value) for rule in self.no_order_patterns)

    def split_lines(self, text: str) -> list[str]:
        normalized = str(text or "").replace("\r", "\n")
        route_time = r"[KMDGVＫＭＤＧＶ]\s*(?:[01]?\d|2[0-3])[:：]?[0-5]\d"
        lines: list[str] = []
        for chunk in normalized.split("\n"):
            chunk = chunk.strip()
            if not chunk:
                continue
            chunk = re.sub(rf"\s+({route_time})(?=\s|[\u4e00-\u9fff])", r"\n\1", chunk)
            lines.extend(part.strip() for part in chunk.split("\n") if part.strip())
        return lines

    def strip_sender_prefix(self, value: str) -> str:
        text = str(value or "")
        normalized = text.translate(str.maketrans("ＫＭＤＧＶ", "KMDGV")).strip()
        if re.match(r"^[⏰🕒🕓🕘\s]*預約\b", normalized):
            return text.strip()
        if re.match(r"^(?:時間|叫車時間|上車時間|預約)\s*[：:]", normalized):
            return text.strip()
        if re.match(r"^[KMDGV]?\s*(?:[01]?\d|2[0-3])[:：]?[0-5]\d(?:\s|$)", normalized):
            return text.strip()
        for rule in self.cleanup_rules:
            if rule.id == "remove_sender_prefix":
                return rule.compiled.sub(rule.replacement, text).strip()
        return text.strip()

    def clean_value(self, value: str) -> str:
        text = str(value or "").strip().replace("\u3000", " ")
        text = ROUTE_STOP_PREFIX_RE.sub("", text).strip()
        text = ROUTE_STOP_SEPARATOR_RE.sub(" / ", text).strip()
        for rule in self.cleanup_rules:
            text = rule.compiled.sub(rule.replacement, text).strip()
        text = text.strip("：:●•．.。 ，,　\t")
        if text and not re.search(r"[\u4e00-\u9fffA-Za-z0-9]", text):
            return ""
        return re.sub(r"[ \t]+", " ", text).strip()

    def is_template_line(self, value: str) -> bool:
        compact = re.sub(r"\s+", "", str(value or ""))
        if not compact:
            return True
        if re.fullmatch(r"[-—━＿_=．.・•\s]+", compact):
            return True
        if re.search(r"(?:低月費主群徵司機|未分析價差一律走最短|暫下先收車資|更改付費方式)", compact):
            return True
        if re.match(r"^上[:：]?[0-9𝟬-𝟵]+[/／][0-9𝟬-𝟵]+", compact):
            return True
        if re.match(r"^[0-9𝟬-𝟵]+[/／][0-9𝟬-𝟵]+.*(?:內|Ⓜ|km|KM|ᴋᴍ)", compact):
            return True
        if re.match(r"^[➸▲]\s*[0-9𝟬-𝟵]+.*回[0-9𝟬-𝟵]+%", compact):
            return True
        return any(header in compact for header in self.template_headers)

    def is_stop_line(self, value: str) -> bool:
        compact = re.sub(r"\s+", "", str(value or ""))
        return any(compact.startswith(label) for label in self.stop_labels)

    def is_remark_line(self, value: str) -> bool:
        text = str(value or "")
        return any(cue in text for cue in self.remark_cues)

    def looks_like_place(self, value: str) -> bool:
        text = self.clean_value(value)
        if len(text) < 2:
            return False
        if self.is_template_line(text) or self.is_remark_line(text):
            return False
        if any(hint.lower() in text.lower() for hint in self.place_hints):
            return True
        return bool(re.search(r"[\u4e00-\u9fff]{2,}", text) and re.search(r"\d", text))


_CACHE: OrderExtractionRules | None = None


def _regex_flags(value: str) -> int:
    flags = 0
    for ch in str(value or ""):
        if ch == "i":
            flags |= re.I
        elif ch == "s":
            flags |= re.S
        elif ch == "m":
            flags |= re.M
    return flags


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _compile_rules(items: list[dict], default_flags: str = "") -> tuple[RegexRule, ...]:
    result: list[RegexRule] = []
    for index, item in enumerate(items):
        rule_id = str(item.get("id") or f"rule_{index}")
        pattern = str(item.get("pattern") or "")
        flags = str(item.get("flags") if item.get("flags") is not None else default_flags)
        result.append(
            RegexRule(
                id=rule_id,
                pattern=pattern,
                replacement=str(item.get("replacement") or ""),
                flags=flags,
                compiled=re.compile(pattern, _regex_flags(flags)),
            )
        )
    return tuple(result)


def load_order_extraction_rules(root: str | Path = DEFAULT_RULE_DIR) -> OrderExtractionRules:
    base = Path(root)
    manifest = _read_json(base / "rule_manifest.json")
    no_order = _read_json(base / "no_order_patterns.json")
    aliases = _read_json(base / "field_label_aliases.json")
    cleanup = _read_json(base / "field_cleanup_rules.json")
    file_names = [
        "rule_manifest.json",
        "no_order_patterns.json",
        "field_label_aliases.json",
        "field_cleanup_rules.json",
    ]
    mtimes = {name: (base / name).stat().st_mtime for name in file_names}
    return OrderExtractionRules(
        root=base,
        ruleset_version=str(manifest.get("ruleset_version") or ""),
        file_mtimes=mtimes,
        no_order_patterns=_compile_rules(no_order.get("patterns") or [], no_order.get("default_flags") or ""),
        cleanup_rules=_compile_rules(cleanup.get("rules") or []),
        pickup_labels=tuple(aliases.get("pickup_labels") or []),
        dropoff_labels=tuple(aliases.get("dropoff_labels") or []),
        time_labels=tuple(aliases.get("time_labels") or []),
        stop_labels=tuple(aliases.get("stop_labels") or []),
        template_headers=tuple(aliases.get("template_headers") or []),
        place_hints=tuple(aliases.get("place_hints") or []),
        remark_cues=tuple(aliases.get("remark_cues") or []),
        route_code_prefixes=tuple(aliases.get("route_code_prefixes") or []),
    )


def get_order_extraction_rules(force_reload: bool = False) -> OrderExtractionRules:
    global _CACHE
    if force_reload or _CACHE is None or _CACHE.is_stale():
        try:
            next_rules = load_order_extraction_rules()
        except Exception:
            if _CACHE is not None:
                return _CACHE
            raise
        _CACHE = next_rules
    return _CACHE
