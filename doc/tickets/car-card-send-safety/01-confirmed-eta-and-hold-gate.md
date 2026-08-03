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

## CodeReview §2.1 defect matrix (part of TDD design)

| # | Defect class | Required TDD or CR evidence |
| --- | --- | --- |
| 1 | Path-prefix mismatch | N/A: this ticket adds no URI, file, or route decision. CR records the A2 accessibility callback entry points inspected. |
| 2 | null / empty string / array | TDD supplies no-card, empty-card, whitespace-card, empty-group, and absent optional state through the pure gate boundary; Kotlin non-null inputs must not silently become valid effects. |
| 3 | Authorization bypass | TDD covers direct ETA-click failure and each delayed callback after hold/debug/server permission changes; CR traces every car-card send call from the Android accessibility composition entry. |
| 4 | Token format / comparison | N/A: no credential is parsed or compared in this ticket. |
| 5 | Error-code consistency | TDD asserts each rejected gate yields one documented held/stopped audit reason and never reports automatic car-card success. |
| 6 | Exception propagation | TDD keeps the pure gate side-effect-free and asserts rejected decisions do not invoke accessibility actions when lookup/paste/send dependencies are unavailable. |
| 7 | Test coverage matches description | CR maps `AUTO-CARD-001` through `AUTO-CARD-005` one-to-one to tests and verifies a reversed gate condition turns the relevant test red. |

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
