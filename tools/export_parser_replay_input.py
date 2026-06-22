import base64
import json
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parents[1]
INPUT = ROOT_DIR / "docs" / "parser_cases_pending.json"
OUTPUT = ROOT_DIR / "docs" / "parser_replay_input.tsv"


def encode(value: object) -> str:
    text = str(value or "")
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def main() -> int:
    data = json.loads(INPUT.read_text(encoding="utf-8"))
    cases = data.get("cases", [])
    lines = ["source_log_id\ttag\ttimestamp\tgroup_name_b64\traw_text_b64"]
    for item in cases:
        lines.append(
            "\t".join(
                [
                    str(item.get("source_log_id", "")),
                    str(item.get("tag", "")),
                    str(item.get("timestamp", "")),
                    encode(item.get("group_name", "")),
                    encode(item.get("raw_text", "")),
                ]
            )
        )
    OUTPUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Exported replay input: cases={len(cases)}, output={OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
