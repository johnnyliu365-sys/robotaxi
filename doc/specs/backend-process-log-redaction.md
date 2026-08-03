# Backend Process-Log Redaction for Client Identity and Location

- **SPEC ID:** SPEC-RTX-LOG-PRIVACY-001
- **Status:** APPROVED — project-owner approval recorded 2026-08-04 Asia/Taipei
- **Owner:** Project owner
- **Prepared by:** wayfinder-spec
- **Date:** 2026-08-03 Asia/Taipei
- **Change record:** RCL-2026-08-03-014

## Problem

Backend process logs currently format raw client authentication codes, device
identifiers, decoded client messages, and precise coordinates. Existing
redaction handles selected external credential patterns but not these values.
This violates the repository logging boundary and unnecessarily broadens the
exposure of client identity and location data through console/application logs.

## Proposed contract

1. Before any backend process log is formatted, client auth codes and device
   identifiers must be redacted to a stable, non-reversible diagnostic form or
   omitted.
2. Process logs must not emit exact latitude/longitude values. They may emit a
   coarse, documented status/category sufficient for ingestion diagnostics.
3. Decoded client log text must be bounded and sanitized before process-log
   output, including existing external credential-pattern redaction.
4. Security and binding diagnostics retain safe reason codes and role/status
   fields so operators can distinguish rejection causes without raw identity.
5. This ticket changes process logging only. Existing database records,
   retention policy, API response contracts, and runtime behavior are not
   altered.

## Scope

Included:

- `Reciever.py` process-log redaction helpers and affected `logging` calls; and
- focused pure/unit tests for redaction and representative log formatting.

Excluded:

- database schema, database data retention, or historical-log migration;
- API/client response payloads and application behavior;
- Android, map viewer, onboarding, runtime state-machine, watchdog, Logic
  Engine, tensor, credential rotation, and deployment sink configuration.

## Acceptance criteria

| ID | Requirement |
| --- | --- |
| LOG-PRIV-001 | Device binding, integrity, and UID-mismatch process logs contain no full client auth code or UID. |
| LOG-PRIV-002 | Location-ingest process logs contain no exact latitude or longitude. |
| LOG-PRIV-003 | Client-log process output is bounded and sanitized for client credentials/identifiers and existing external credential patterns. |
| LOG-PRIV-004 | Safe role/status/reason evidence remains sufficient to diagnose each affected path. |
| LOG-PRIV-005 | Database writes and API response contracts remain unchanged. |
| LOG-TEST-001 | Focused tests prove representative formatted process-log messages exclude synthetic raw values while keeping expected safe evidence. |

## Verification and handoff

Tests must use synthetic identifiers, coordinates, and credential-like
placeholders only. No production logs, database files, environment files, or
external log sinks may be read or changed. The implementation must run focused
tests and the applicable backend regression suite before handoff.

## Approval record

Approved by the project owner on 2026-08-04 Asia/Taipei. This authorizes only
the stated ticket scope in the separate Implementation worktree; every listed
exclusion remains unapproved.
