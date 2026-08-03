# 01 — Developer Role Required for Global Runtime Sweep

- **Ticket ID:** RTX-RUNTIME-AUTH-001
- **Status:** APPROVED — project-owner approval recorded 2026-08-03 Asia/Taipei
- **Specification:** SPEC-RTX-RUNTIME-AUTH-001
- **Change record:** RCL-2026-08-03-013
- **Current owner:** wayfinder-spec
- **Implementation owner:** To be assigned only after approval and master
  integration

## Objective

Prevent normal driver clients from using the tenant-scoped runtime order-state
read endpoint to trigger global runtime reconciliation.

## Implementation scope after approval

- Make `/runtime/order_states?sweep=1` use the same developer/admin role rule
  as the existing active-orders sweep path.
- Preserve normal bound-client no-sweep read access and tenant filtering.
- Return an explicit non-mutating role-required sweep result for driver calls.
- Add focused route tests with mocked/isolated runtime service behavior.

## Explicitly prohibited

- Do not alter runtime state-machine/reconciliation algorithms, database
  schema, event ingestion, or tenant filtering.
- Do not alter Android automation, onboarding, map viewer, watchdogs, Logic
  Engine behavior, correct 13-dimensional tensors, `.npy` output, or `v12`
  artifact name.
- Do not use production clients, databases, credentials, network services, or
  deployment state in tests.
- Do not change master as part of this ticket.

## TDD verification matrix

| Test ID | Red behavior to demonstrate | Green behavior |
| --- | --- | --- |
| RUNTIME-AUTH-001 | A normal bound client loses normal tenant-scoped read access. | Its no-sweep read continues to work with the same tenant boundary. |
| RUNTIME-AUTH-002 | A driver `sweep=1` call invokes global finalization. | The service is not called and the result says developer role is required. |
| RUNTIME-AUTH-003 | A developer/admin `sweep=1` call can no longer finalize. | It retains current authorized sweep behavior. |
| RUNTIME-AUTH-004 | The role guard changes row filtering or response data. | Existing tenant filtering and response shape are preserved. |

## CodeReview §2.1 defect matrix (part of TDD design)

| # | Defect class | Required TDD or CR evidence |
| --- | --- | --- |
| 1 | Path-prefix mismatch | N/A: this ticket changes a role guard on a fixed route, not prefix/path matching. CR checks the registered runtime-state route and sibling active-orders route. |
| 2 | null / empty string / array | TDD covers missing, empty, whitespace, invalid, and repeated `sweep` query values plus absent group/tenant optional filters. |
| 3 | Authorization bypass | TDD proves a driver cannot invoke global finalization directly or through query variations while developer/admin can; CR traces all registered runtime sweep entry points from `Reciever.py`. |
| 4 | Token format / comparison | N/A: existing client-binding token parsing/comparison is not changed by this ticket; tests use the existing bound-client seam only. |
| 5 | Error-code consistency | TDD requires driver sweep rejection to retain the documented non-mutating response shape/reason and preserves normal tenant-scoped read results. |
| 6 | Exception propagation | TDD injects a runtime-service failure for an authorized sweep and asserts the controlled route response, no implicit success, and no driver-side service call. |
| 7 | Test coverage matches description | CR maps `RUNTIME-AUTH-001` through `RUNTIME-AUTH-004` to tests and verifies a removed role guard turns the driver-sweep test red. |

## Completion evidence

Before handoff, the implementer must provide:

1. focused route-test command and passing output;
2. `backend_runtime_context` regression-suite output;
3. applicable regression results and any environment blocker;
4. a CodeReview.md-compliant review conclusion; and
5. confirmation that no production database, identity, or network call was
   used.

## Handoff gate

Project-owner approval is recorded on 2026-08-03 and this ticket is now on
master. Implementation may begin only in the separate Implementation worktree,
within this ticket's stated scope and exclusions.
