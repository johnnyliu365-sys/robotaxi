import sys
import zipfile
from pathlib import Path


PATTERNS = [
    "mention_candidate_found",
    "line_input_found",
    "PREFILL_HOLD",
    "manual_payload_hold",
    "AUTH_OK_AUTO",
    "Runtime:",
    "CLAIM_REPLY_EVIDENCE",
    "DISPATCH_MENTION_EVIDENCE",
    "parser",
    "risk",
    "filter",
    "fat",
    "homecoming",
    "nearby",
    "robotaxi",
    "asus",
    "Desktop",
    "telegram",
    "cloudflare",
    "trycloudflare",
    "secret",
    "bearer",
    "token",
]


def main() -> int:
    apk = Path(sys.argv[1] if len(sys.argv) > 1 else "app/build/outputs/apk/release/app-release.apk")
    if not apk.exists():
        print(f"missing apk: {apk}", file=sys.stderr)
        return 2

    pattern_bytes = [(p, p.encode("utf-8").lower()) for p in PATTERNS]
    hits = []
    with zipfile.ZipFile(apk, "r") as archive:
        for info in archive.infolist():
            data = archive.read(info.filename).lower()
            for pattern, needle in pattern_bytes:
                if needle in data:
                    hits.append((pattern, info.filename))

    for pattern, entry in sorted(hits):
        print(f"{pattern}\t{entry}")
    print(f"FOUND_COUNT {len(hits)}")
    return 1 if hits else 0


if __name__ == "__main__":
    raise SystemExit(main())
