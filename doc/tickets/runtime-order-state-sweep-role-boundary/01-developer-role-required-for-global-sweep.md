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
