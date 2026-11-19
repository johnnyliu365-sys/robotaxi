# Car-Card Send Safety: Confirmed ETA and Hold Gate

- **SPEC ID:** SPEC-RTX-AUTO-SAFETY-001
- **Status:** SUPERSEDED — 2026-11-19 Asia/Taipei. [SPEC-RTX-ETA-REPLY-001](eta-single-send.md) replaces this historical contract. Do not implement automatic car-card sending.
- **Owner:** Project owner
- **Prepared by:** wayfinder-spec
- **Date:** 2026-08-03 Asia/Taipei
- **Change record:** RCL-2026-08-03-011

## Problem

The Android automation first attempts to send an ETA reply and then schedules
the group-specific car card. Source review found that car-card scheduling is
not conditional on the ETA click succeeding. It also found that the delayed
car-card path does not re-evaluate debug mode and active manual-review hold,
despite the runtime policy explicitly prohibiting car-card sends while a hold
is active.

## Proposed contract

1. Automatic car-card handling may start only after the immediate ETA send
   action has been confirmed as clicked.
2. Before any delayed automatic car-card paste or send click, all of the
   following must be true at that time: server automation is allowed, debug
   mode is off, and no active manual-review hold exists.
3. A failed ETA click, debug mode, a newly active hold, or revoked server
   automation must stop automatic car-card processing and must not click the
   LINE send button.
4. Stopping automatic car-card processing must preserve the existing manual
   review / task-finalization behavior and leave an auditable, non-sensitive
   result. It must not send a fallback car card.
5. When all guards hold, the current configured group-specific car-card
   behavior remains unchanged.

## Scope

Included:

- Android `OrderAccessibilityService` car-card send decision seam;
- a focused, strongly typed pure decision gate or equivalent testable seam;
- focused Android JVM unit tests; and
- directly related runtime-policy wording only if needed for precision.

Excluded:

- parser, group selection, dispatcher mention, coordinate, ETA, and fallback
  semantics;
- Logic Engine behavior, correct 13-dimensional tensor content, `.npy` output,
  and `v12` artifact name;
- all backend, watchdog, deployment, production LINE, or external-provider
  behavior.

## Acceptance criteria

| ID | Requirement |
| --- | --- |
| AUTO-CARD-001 | An ETA send attempt that does not click successfully cannot paste or send a car card automatically. |
| AUTO-CARD-002 | A newly active review hold blocks automatic car-card paste and send at every delayed boundary. |
| AUTO-CARD-003 | Debug mode blocks automatic car-card paste and send at every delayed boundary. |
| AUTO-CARD-004 | Revoked server automation permission blocks automatic car-card paste and send at every delayed boundary. |
| AUTO-CARD-005 | A fully authorized, non-debug, non-held flow with confirmed ETA send retains the current group-specific car-card sequence. |
| AUTO-CARD-TEST-001 | Focused JVM tests cover each accepted/rejected gate result without Android accessibility actions or real LINE interaction. |

## Verification and handoff

For this legacy Android path only, the project owner approved the narrow
`Workflow.md` §1.5 testability exception on 2026-11-18. First extract the
smallest behavior-preserving production seam into a pure Kotlin coordinator
used by `OrderAccessibilityService` (A2), with injected fake scheduling and
effects for JVM tests. The extraction must retain the defective baseline's
conditions, timing, effect order and result; it is not the safety fix. Prove
equivalence with the existing tests, compilation and an independently
reviewable extraction diff. Then write an executable test through that same
coordinator/effect path: ETA-click failure and delayed guard flips must fail
against the extracted defective baseline for the intended behavior, not for a
missing symbol or compilation problem. Only then implement the approved guard,
rerun tests and build, and independently reverse-mutate it. A pure gate-only
test does not prove that A2's effect path is protected.

The public Android composition root remains `app/src/main/AndroidManifest.xml`;
A2 adapts current repository flags and Android scheduling/effects to the pure
coordinator. The coordinator owns only the car-card stage transition and gate;
it must not absorb parser, group/dispatcher matching, ETA calculation,
repository policy, or provider code. No new dependency or data contract is
authorized. Product acceptance criteria AUTO-CARD-001–005 are unchanged.

No test may call Android accessibility actions, paste a real car card, launch
LINE, or send a message. The Android unit-test task and any SDK/CI blocker must
be recorded in the ticket handoff.

## Approval record

Approved by the project owner on 2026-08-03 Asia/Taipei. This authorizes only
the stated ticket scope in the separate Implementation worktree; every listed
exclusion remains unapproved.

On 2026-11-18 Asia/Taipei the project owner approved the one-ticket,
behavior-preserving test-seam procedure described above. This is a testing
procedure change, not approval to change product behavior, external effects,
dependencies, deployment, or the Logic Engine.
