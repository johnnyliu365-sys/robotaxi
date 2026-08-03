# Runtime Order-State Sweep Role Boundary

- **SPEC ID:** SPEC-RTX-RUNTIME-AUTH-001
- **Status:** APPROVED — project-owner approval recorded 2026-08-03 Asia/Taipei
- **Owner:** Project owner
- **Prepared by:** wayfinder-spec
- **Date:** 2026-08-03 Asia/Taipei
- **Change record:** RCL-2026-08-03-013

## Problem

The runtime order-state endpoint returns only the bound client's tenant rows,
but its optional `sweep=1` query causes global stale-pool finalization for any
bound client. The sibling runtime active-orders endpoint already requires a
developer/admin role for the same global effect, and deployment documentation
states that normal drivers cannot trigger it.

## Proposed contract

1. `/runtime/order_states` without a sweep remains readable to a valid bound
   client using the existing tenant filter.
2. `/runtime/order_states?sweep=1` performs global runtime reconciliation only
   for a bound developer or admin client.
3. A bound non-developer client that asks for `sweep=1` receives a successful,
   non-mutating result that explicitly states the developer role is required.
4. The rejection must occur before the runtime service's global finalization
   method is called.
5. This authorization change must not alter runtime model reconciliation,
   tenant filtering, event ingestion, or normal no-sweep read results.

## Scope

Included:

- `/runtime/order_states` sweep-role guard in `Reciever.py`; and
- focused HTTP/route tests using isolated test data and mocked runtime service.

Excluded:

- runtime model/repository algorithms and database schema;
- `/runtime/active_orders` existing behavior;
- Android, onboarding bot, map viewer, watchdogs, Logic Engine, tensors,
  credentials, production data, and deployment rollout.

## Acceptance criteria

| ID | Requirement |
| --- | --- |
| RUNTIME-AUTH-001 | A normal bound driver can retrieve only its tenant-scoped no-sweep order-state rows. |
| RUNTIME-AUTH-002 | A normal bound driver requesting `sweep=1` cannot call global finalization and receives a non-mutating role-required result. |
| RUNTIME-AUTH-003 | A bound developer/admin requesting `sweep=1` retains the existing global finalization behavior. |
| RUNTIME-AUTH-004 | The route's tenant filter and normal response shape remain unchanged. |
| RUNTIME-TEST-001 | Focused tests prove the service is not called for driver sweep and is called for developer/admin sweep, without production database or network access. |

## Verification and handoff

The implementation must run focused route tests plus the existing runtime
context regression suite. Tests must use generated client identities and a
mocked or isolated runtime service. The handoff must distinguish code evidence
from any unavailable deployment verification.

## Approval record

Approved by the project owner on 2026-08-03 Asia/Taipei. This authorizes only
the stated ticket scope in the separate Implementation worktree; every listed
exclusion remains unapproved.
