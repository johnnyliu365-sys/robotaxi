# 01 — Confirmed ETA and Hold Gate for Automatic Car-Card Send

- **Ticket ID:** RTX-AUTO-SAFETY-001
- **Status:** APPROVED — project-owner approval recorded 2026-08-03 Asia/Taipei
- **Specification:** SPEC-RTX-AUTO-SAFETY-001
- **Change record:** RCL-2026-08-03-011
- **Current owner:** wayfinder-spec
- **Implementation owner:** To be assigned only after approval and master
  integration

## Objective

Ensure automatic car-card dispatch is possible only after a confirmed ETA send
and while all current automatic-send safeguards remain true.

## Implementation scope after approval

- Introduce or extend a pure, strongly typed car-card send gate suitable for
  JVM tests.
- Require ETA click success before car-card scheduling.
- Recheck server permission, debug mode, and active hold before each delayed
  automatic paste/send effect.
- Record a safe held/stopped result when the gate rejects the action.
- Add focused unit tests and update directly related policy wording only if
  necessary.

## Explicitly prohibited

- Do not change parser, coordinate, ETA, group, dispatcher, mention, fallback,
  or normal successful car-card semantics.
- Do not alter Logic Engine behavior, correct 13-dimensional tensor content,
  `.npy` output, or the `v12` artifact name.
- Do not use Android accessibility actions, LINE, real vehicle-card content,
  production data, or external services in tests.
- Do not alter backend, watchdog, deployment, production device state, or
  master as part of this ticket.

## TDD verification matrix

| Test ID | Red behavior to demonstrate | Green behavior |
| --- | --- | --- |
| AUTO-CARD-001 | A failed ETA click still reaches car-card paste/send. | It results in no automatic car-card effect. |
| AUTO-CARD-002 | A hold set during the delay still permits paste/send. | The active hold rejects each delayed effect. |
| AUTO-CARD-003 | Debug mode changed during the delay still permits paste/send. | Debug mode rejects each delayed effect. |
| AUTO-CARD-004 | Revoked server authorization still permits paste/send. | Revoked permission rejects each delayed effect. |
| AUTO-CARD-005 | A valid normal success flow is blocked. | The configured group-specific car-card flow remains allowed. |

## Completion evidence

Before handoff, the implementer must provide:

1. focused JVM test command and passing output;
2. Android unit-test task result or the exact SDK/CI blocker;
3. applicable regression results;
4. a CodeReview.md-compliant review conclusion; and
5. confirmation that no real LINE/accessibility side effect occurred.

## Handoff gate

Project-owner approval is recorded on 2026-08-03 and this ticket is now on
master. Implementation may begin only in the separate Implementation worktree,
within this ticket's stated scope and exclusions.
