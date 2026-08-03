# 01 — Redact Client Identity and Location from Backend Process Logs

- **Ticket ID:** RTX-LOG-PRIVACY-001
- **Status:** APPROVED — project-owner approval recorded 2026-08-04 Asia/Taipei
- **Specification:** SPEC-RTX-LOG-PRIVACY-001
- **Change record:** RCL-2026-08-03-014
- **Current owner:** wayfinder-spec
- **Implementation owner:** To be assigned only after approval and master
  integration

## Objective

Keep backend process logs operationally useful without emitting raw client
tokens, device identifiers, precise location, or unbounded decoded client text.

## Implementation scope after approval

- Add/reuse pure redaction and safe-formatting helpers in `Reciever.py`.
- Apply them to affected integrity, binding, UID-mismatch, client-log, and
  location-ingest process logs.
- Preserve safe reason, status, and role context.
- Add focused tests using synthetic values only.

## Explicitly prohibited

- Do not modify database schema/data/retention or historical log files.
- Do not change API response contracts, client behavior, runtime logic, or
  external log sink/deployment configuration.
- Do not alter Android automation, onboarding, map viewer, watchdogs, Logic
  Engine behavior, correct 13-dimensional tensors, `.npy` output, or `v12`
  artifact name.
- Do not read, print, or use any real token, UID, coordinate, production log,
  or database in tests, commits, or documentation.

## TDD verification matrix

| Test ID | Red behavior to demonstrate | Green behavior |
| --- | --- | --- |
| LOG-PRIV-001 | Synthetic auth code/UID appears verbatim in binding/security output. | Output contains only safe redacted/diagnostic form. |
| LOG-PRIV-002 | Synthetic exact latitude/longitude appears in location output. | Output retains safe ingest status without exact coordinates. |
| LOG-PRIV-003 | Synthetic credential-like/client text remains in process output. | Output is bounded and redacted. |
| LOG-PRIV-004 | Redaction removes all useful rejection context. | Safe role/status/reason context remains. |
| LOG-PRIV-005 | Refactor changes database/API behavior. | Existing database/API contracts are unchanged. |

## CodeReview §2.1 defect matrix (part of TDD design)

| # | Defect class | Required TDD or CR evidence |
| --- | --- | --- |
| 1 | Path-prefix mismatch | N/A: no path/file routing is changed. CR enumerates each affected process-log call site. |
| 2 | null / empty string / array | TDD passes `None`, empty, whitespace, empty list/object, and mixed structured values through the safe formatter without raw-value leakage or formatter failure. |
| 3 | Authorization bypass | TDD covers direct affected logging calls and indirect decoded-client-log formatting, ensuring no alternate formatter can bypass redaction; CR traces all affected `logging` call sites. |
| 4 | Token format / comparison | TDD uses synthetic token/API-key/bot-token patterns, whitespace/case/overlong/non-ASCII variants, and source assertions that affected calls use the safe formatter; no credential comparison is introduced. |
| 5 | Error-code consistency | TDD verifies redaction does not change API response status/shape and preserves one documented safe reason/status representation for each affected diagnostic path. |
| 6 | Exception propagation | TDD injects unusual stringify/redaction input and logging-path failure, asserting the operational request path remains controlled and does not expose raw fallback text. |
| 7 | Test coverage matches description | CR maps `LOG-PRIV-001` through `LOG-PRIV-005` to tests and verifies replacing the safe formatter with raw interpolation makes a test red. |

## Completion evidence

Before handoff, the implementer must provide:

1. focused test command and passing output using synthetic values;
2. applicable backend regression results and any environment blocker;
3. a CodeReview.md-compliant review conclusion;
4. a source search showing affected process-log sites use the safe formatting
   seam; and
5. confirmation that no real log or sensitive runtime input was inspected.

## Handoff gate

Project-owner approval is recorded on 2026-08-04 and this ticket is now on
master. Implementation may begin only in the separate Implementation worktree,
within this ticket's stated scope and exclusions.
