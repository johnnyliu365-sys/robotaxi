# B-machine Watchdog Control and Heartbeat Boundary

- **SPEC ID:** SPEC-RTX-WATCHDOG-SECURITY-001
- **Status:** SUPERSEDED — replaced before implementation by
  `RCL-2026-09-09-015` on 2026-09-09 Asia/Taipei
- **Owner:** Project owner
- **Prepared by:** wayfinder-spec
- **Date:** 2026-08-03 Asia/Taipei
- **Change record:** RCL-2026-08-03-008

## Supersession

The project owner changed the B-machine watchdog boundary on 2026-09-09. Its
local-network-only role replaces the Logic Engine lifecycle, Telegram inbound
control, and A-machine heartbeat scope defined below. This specification is
retained solely for traceability and must not be implemented.

## Historical problem

The B-machine watchdog accepts Telegram control commands and records remote
heartbeat reports. Source review found that its control-command path does not
verify an operator identity, and that heartbeat liveness can be updated when
the optional heartbeat secret is absent. Either condition weakens the
operational boundary around Logic Engine restart, network recovery, status
inspection, and A-machine-down alerting.

## Proposed contract

1. Telegram control commands (`/restart`, `/recover_network`, and `/status`)
   must fail closed. Only an explicitly configured, stable Telegram operator
   identity may invoke them.
2. A destination chat used for outbound alerts is not, by itself, sufficient
   authorization for inbound control. The implementation must document the
   separate operator-identity configuration.
3. When a remote heartbeat listener is enabled, it must not update liveness
   state unless a shared secret is configured and the incoming request carries
   the matching secret in the documented header.
4. Rejected commands and rejected heartbeats must be safe no-ops: they may be
   logged with redaction but must not restart processes, recover networking,
   expose status, or reset heartbeat state.
5. Outbound notifications and local file fallback must remain available even
   when no inbound control operator is configured.

## Scope

Included:

- `watchdog_agent.py` B-machine command authorization and heartbeat validation;
- focused automated tests using mocks/fakes only; and
- watchdog configuration documentation.

Excluded:

- Android order automation and accessibility behavior;
- A-machine `watch_dog.py`;
- Logic Engine behavior, its `v12` file name, and its correct 13-dimensional
  tensor output;
- production credentials, deployment rollout, and external provider changes.

## Acceptance criteria

| ID | Requirement |
| --- | --- |
| WD-CMD-001 | A Telegram update from an unconfigured identity cannot invoke restart, network recovery, or status handling. |
| WD-CMD-002 | A configured operator identity can invoke each supported control command. |
| WD-CMD-003 | The authorization check is independent of the outbound notification chat setting. |
| WD-HB-001 | A heartbeat request cannot update `last_seen` when the listener has no configured secret. |
| WD-HB-002 | A heartbeat request with a configured secret updates `last_seen` only when the supplied secret matches. |
| WD-OPS-001 | Normal alert delivery and local fallback still operate with inbound controls disabled. |
| WD-TEST-001 | Focused tests cover accepted and rejected command and heartbeat paths without real process, network, or Telegram calls. |

## Verification and handoff

The implementer must use the repository's required red-green-refactor workflow,
run the focused watchdog tests, run the applicable existing regression suite,
and record evidence in the ticket handoff. No production secret may be placed
in code, tests, logs, commit messages, or documentation.

## Approval record

Approved by the project owner on 2026-08-03 Asia/Taipei. This authorizes only
the stated ticket scope in the separate Implementation worktree; every listed
exclusion remains unapproved.
