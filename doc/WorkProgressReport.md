# Work Progress Report

> Single formal source for the current delivery state. Update this report in
> the ticket owner's worktree as part of each completed ticket handoff; do not
> use chat claims or uncommitted worktree files as progress evidence.

## Report control

- **Report status:** Active.
- **Updated:** 2026-11-20 Asia/Taipei.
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
| 1 | `RTX-AUTO-SAFETY-001` | `doc/tickets/car-card-send-safety/01-confirmed-eta-and-hold-gate.md` | Superseded 2026-11-19 | Old unmerged candidate must not be integrated | None |
| 1 replacement | `RTX-ETA-REPLY-001` | `doc/tickets/eta-single-send/01-eta-single-send.md` | Approved for local dispatch 2026-11-19 | Unchanged reviewed candidate reverified against integrated A1; owner commit `859b1fd`, reviewer integration and physical verification pending | `wayfinder-spec` |
| 1 prerequisite | `RTX-NOTIF-ENVELOPE-001` | `doc/tickets/notification-envelope-compatibility/01-master-a1-compatibility.md` | Approved for local dispatch 2026-11-19 | Locally verified at `7cacf83`; [independent review approved](reviews/master-a1-notification-compatibility.md); not integrated | `wayfinder-spec` |
| 2 | `RTX-WATCHDOG-SECURITY-001` | `doc/tickets/watchdog-control-and-heartbeat-boundary/01-owner-command-and-heartbeat-auth.md` | Superseded 2026-09-09 | Not started — superseded by `RCL-2026-09-09-015` | No implementation |
| 3 | `RTX-ONBOARDING-AUTH-001` | `doc/tickets/onboarding-owner-identity-boundary/01-owner-user-id-separate-from-notification-chat.md` | Approved 2026-08-03; local port approved 2026-11-20 | `04a7585` integrated through `f692ced`; [independent review approved](reviews/onboarding-owner-auth-port.md); local master recheck 19/19 on 2026-11-21. Deployment not performed. | Project owner |
| 4 | `RTX-RUNTIME-AUTH-001` | `doc/tickets/runtime-order-state-sweep-role-boundary/01-developer-role-required-for-global-sweep.md` | Approved 2026-08-03 | Not started | Implementation worktree |
| 5 | `RTX-MAP-ACCESS-001` | `doc/tickets/map-viewer-access-and-container-boundary/01-map-token-and-local-container-binding.md` | Approved 2026-08-03 | Not started | Implementation worktree |
| 6 | `RTX-LOG-PRIVACY-001` | `doc/tickets/backend-process-log-redaction/01-redact-client-identity-and-location.md` | Approved 2026-08-04 | Not started | Implementation worktree |
| 7 | `RTX-LOGIC-CONFIG-001` | `doc/tickets/logic-engine-required-b-access-token/01-required-token-without-algorithm-change.md` | Approved 2026-08-04 | Not started | Implementation worktree |
| 8 | `RTX-WATCHDOG-NETWORK-001` | `doc/tickets/b-machine-watchdog-local-network-only/01-local-network-recovery-and-alerts.md` | Approved 2026-09-09 | Done — local commit `9a9ab76`, focused review approved; awaiting project-owner confirmation | Project owner |

## Per-ticket completion entry

For each ticket, append one entry containing:

1. Ticket ID, owner worktree/branch, and commit SHA.
2. TDD cases run and their result, including each applicable CodeReview §2.1
   defect category.
3. Smoke-test and ticket-review result, with any review record location.
4. Handoff state and the next ticket decision.

The original seven tickets have no completion entry. The completed local
network watchdog ticket is recorded below; no subsequent ticket may start
until the project owner confirms this handoff.

## Ticket handoff — RTX-WATCHDOG-NETWORK-001

- **Implementation commit:** `9a9ab76e0172d7e5ce66da7de8c6a85cde1892b1`,
  fast-forwarded into local `master`; no push occurred.
- **Result:** Logic Engine lifecycle, inbound Telegram control, heartbeat, and
  report forwarding are removed from `watchdog_agent.py`. Local detection,
  bounded automatic recovery, and outbound Telegram alerts remain.
- **Evidence:** 8 focused tests, fake-only smoke test, syntax compilation, and
  13 existing regression tests passed. The independent review and reverse
  mutation result are in
  `doc/reviews/b-machine-watchdog-local-network-only-code-review.md`.
- **Deferred / unexecuted:** no repository-wide Python strict checker exists;
  real recovery commands and real Telegram delivery were not authorized or
  executed.
- **Handoff state:** `AWAITING_TICKET_CONFIRMATION`. Do not start another
  ticket until the project owner confirms this result.

## Owner handoff — RTX-NOTIF-ENVELOPE-001

- **Worktree / implementation commit:** `codex/implementation-master-notification-compat`, `7cacf8334e007eab8749cac7de3aa9818c0d2c2d`. Local only; no ETA candidate changes, merge, push, deployment, device actions or live LINE traffic.
- **Evidence:** Baseline lint `NewApi` and API 24 A1 access failures reproduced before the port. All 9 focused cases and A1 smoke passed on API 24/29/30. Owner removed the required `time` guard and C03 failed on every SDK; restoration passed in the full 207-test JVM suite. Android build and lint passed (0 errors, 47 baseline warnings). See the [ticket evidence](tickets/notification-envelope-compatibility/01-master-a1-compatibility.md#owner-evidence--local-verified-independent-review-pending) for AC mapping and commands.
- **Return:** `ImplementationReturn=COMPLETED` to `wayfinder-spec` for independent review and counter-mutation. No next ticket is started.

## Owner handoff — RTX-ETA-REPLY-001

- **Worktree / implementation commit:** `codex/implementation-eta-single-send`, `859b1fd85db7b4a1677c71f9ce076b02d00a543e`, based on exact integrated A1 handoff `3dd8d396384a1218aa80d0080b2cdbd95114da1e`. Retained snapshot `670af489d2605d45772c73812eb4eb785c6658a9`.
- **Evidence:** Genuine red `[eta, card]` and the [independent draft counter-mutation](reviews/eta-single-send-offline-review.md) remain on record. Recheck: 7/7 focused tests across synthetic SDK 27/28/30; 102/102 eligible timed sends within 200 ms, including both reply branches; 214 full tests, debug assembly, lint (0 errors, 47 warnings) and diff check passed. See [ticket](tickets/eta-single-send/01-eta-single-send.md#2026-11-20--green-recheck-and-owner-handoff).
- **Return:** `ImplementationReturn=COMPLETED` to `wayfinder-spec` for final integration. Neither physical verification nor deployment occurred. Do not start another ticket before the owner confirms handoff.

## Owner handoff — RTX-ONBOARDING-AUTH-001 (2026-11-20)

- **Worktree / code commit:** `worktree-implementation-onboarding-auth-port` / `codex/implementation-onboarding-auth-port` / `04a75855bde897599b0ffdaef76b3632416be02c`, exact local port baseline `67ed72bfedf7ced1e9c883bd92ac75e48d27879c`. All four candidate paths are equal to donor `9eb0943`; historical TDD from `eaa7c89` is separate from the new recheck.
- **Evidence:** 19/19 guarded synthetic tests, syntax compilation, diff checks and no-network command/callback/config/routing smoke passed. Owner focused review approved; independent review pending. For CodeReview and acceptance mapping, setup restrictions and placeholder-only migration, see [ticket evidence](tickets/onboarding-owner-identity-boundary/01-owner-user-id-separate-from-notification-chat.md#2026-11-20--owner-evidence-local-port-verified-independent-review-pending).
- **Return:** `ImplementationReturn=COMPLETED` to `wayfinder-spec`. No integration, rollout or live service/credentials/data use. Wait for project-owner confirmation before starting another ticket.
