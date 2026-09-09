# Work Progress Report

> Single formal source for the current delivery state. Update this report in
> the ticket owner's worktree as part of each completed ticket handoff; do not
> use chat claims or uncommitted worktree files as progress evidence.

## Report control

- **Report status:** Active.
- **Updated:** 2026-08-04 Asia/Taipei.
- **Governing branch / baseline:** current `master`, which must contain
  `83d9aff` and this report.
- **Formal sources:** `CONTEXT.md`, `Workflow.md`, `CodeReview.md`,
  `doc/RequirementChangeLog.md`, `doc/specs/`, and `doc/tickets/`.
- **Scope:** Approved hardening ticket set only. No application source, test,
  deployment, credential, data, or Logic Engine behavior has been changed by
  this documentation baseline.

## Approved baseline

| Commit | Role | Evidence |
| --- | --- | --- |
| `a528a70` | Shared-source baseline | Adds tracked `CONTEXT.md`, `Workflow.md`, and `CodeReview.md`. |
| `83d9aff` | Approved-ticket baseline | Records all seven approved tickets and their CodeReview §2.1 TDD matrices. |

`83d9aff` directly descends from `a528a70`; its Git tree contains the tracked
`CONTEXT.md` required by the shared-source rule.

## Execution gate

`Not started` is the initial state of an approved ticket, not a blocking
approval state. The Implementation worktree may select one approved ticket,
record it as in progress here before code changes, and then begin its TDD
cycle. A ticket may advance only after its TDD evidence, smoke test, ticket
code review, commit, and handoff evidence are recorded here in accordance with
`Workflow.md` and `CodeReview.md`.

The Logic Engine ticket must preserve the existing coordinates-to-city/time/
tide behavior, the correct 13-dimensional tensor content, `.npy` output, and
the `v12` artifact name.

## Ticket register

| Order | Ticket | Formal ticket | Approval | Implementation state | Next owner |
| --- | --- | --- | --- | --- | --- |
| 1 | `RTX-AUTO-SAFETY-001` | `doc/tickets/car-card-send-safety/01-confirmed-eta-and-hold-gate.md` | Approved 2026-08-03 | Not started | Implementation worktree |
| 2 | `RTX-WATCHDOG-SECURITY-001` | `doc/tickets/watchdog-control-and-heartbeat-boundary/01-owner-command-and-heartbeat-auth.md` | Superseded 2026-09-09 | Not started — superseded by `RCL-2026-09-09-015` | No implementation |
| 3 | `RTX-ONBOARDING-AUTH-001` | `doc/tickets/onboarding-owner-identity-boundary/01-owner-user-id-separate-from-notification-chat.md` | Approved 2026-08-03 | Not started | Implementation worktree |
| 4 | `RTX-RUNTIME-AUTH-001` | `doc/tickets/runtime-order-state-sweep-role-boundary/01-developer-role-required-for-global-sweep.md` | Approved 2026-08-03 | Not started | Implementation worktree |
| 5 | `RTX-MAP-ACCESS-001` | `doc/tickets/map-viewer-access-and-container-boundary/01-map-token-and-local-container-binding.md` | Approved 2026-08-03 | Not started | Implementation worktree |
| 6 | `RTX-LOG-PRIVACY-001` | `doc/tickets/backend-process-log-redaction/01-redact-client-identity-and-location.md` | Approved 2026-08-04 | Not started | Implementation worktree |
| 7 | `RTX-LOGIC-CONFIG-001` | `doc/tickets/logic-engine-required-b-access-token/01-required-token-without-algorithm-change.md` | Approved 2026-08-04 | Not started | Implementation worktree |
| 8 | `RTX-WATCHDOG-NETWORK-001` | `doc/tickets/b-machine-watchdog-local-network-only/01-local-network-recovery-and-alerts.md` | Approved 2026-09-09 | In progress — local same-lifetime TDD only | `implementation_watchdog_network` |

## Per-ticket completion entry

For each ticket, append one entry containing:

1. Ticket ID, owner worktree/branch, and commit SHA.
2. TDD cases run and their result, including each applicable CodeReview §2.1
   defect category.
3. Smoke-test and ticket-review result, with any review record location.
4. Handoff state and the next ticket decision.

No TDD execution, smoke-test, review, commit, or handoff entry exists yet:
implementation has not begun.

## Active local dispatch

`SPEC-RTX-WATCHDOG-NETWORK-001` and its replacement ticket,
`RTX-WATCHDOG-NETWORK-001`, are approved. The project owner authorized one
local same-lifetime implementer. TDD has not yet begun; the implementer may
work only in the ticket-bound local worktree and may not push, deploy, or cause
real external effects.
