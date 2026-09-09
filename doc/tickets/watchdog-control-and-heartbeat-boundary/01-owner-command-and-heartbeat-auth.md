# 01 — B-machine Watchdog Owner Command and Heartbeat Authentication

- **Ticket ID:** RTX-WATCHDOG-SECURITY-001
- **Status:** SUPERSEDED — replaced before implementation by
  `RCL-2026-09-09-015` on 2026-09-09 Asia/Taipei
- **Specification:** SPEC-RTX-WATCHDOG-SECURITY-001
- **Change record:** RCL-2026-08-03-008
- **Current owner:** wayfinder-spec
- **Implementation owner:** To be assigned only after approval and master
  integration

## Supersession

The project owner changed the B-machine watchdog responsibility to local
network detection, automatic recovery, and outbound Telegram alerts only.
This ticket's Logic Engine lifecycle, Telegram inbound-control, and A-machine
heartbeat scope is superseded before TDD or implementation; it must not be
started.

## Historical objective

Make B-machine watchdog inbound control and heartbeat updates fail closed,
while preserving outbound alert and local fallback behavior.

## Implementation scope after approval

- Add explicit, documented operator-identity authorization before command
  dispatch in `watchdog_agent.py`.
- Require a configured, matching heartbeat secret before accepting a remote
  heartbeat liveness update.
- Add focused tests for accepted and rejected paths using mocks/fakes.
- Update only directly related watchdog configuration documentation.

## Explicitly prohibited

- Do not alter Android accessibility or automatic order-send behavior.
- Do not alter A-machine `watch_dog.py`.
- Do not alter Logic Engine behavior, its `v12` artifact name, or its correct
  13-dimensional tensor output.
- Do not place production credentials in source, tests, fixtures, logs,
  commits, or documentation.
- Do not change deployment state, external provider settings, or master as
  part of this ticket.

## TDD verification matrix

| Test ID | Red behavior to demonstrate | Green behavior |
| --- | --- | --- |
| WD-CMD-001 | An unconfigured Telegram sender can trigger a command. | The update is ignored with no control side effect. |
| WD-CMD-002 | A configured owner cannot complete a valid command. | The owner can invoke each supported command. |
| WD-CMD-003 | Authorization is coupled to the outbound alert chat. | Authorization uses the documented operator identity. |
| WD-HB-001 | An unauthenticated heartbeat updates liveness. | Missing secret configuration or supplied secret rejects the report. |
| WD-HB-002 | A mismatched secret updates liveness. | Only a matching configured secret updates liveness. |
| WD-OPS-001 | Disabling inbound control breaks alerts/fallback. | Alerts and fallback remain functional. |

## CodeReview §2.1 defect matrix (part of TDD design)

| # | Defect class | Required TDD or CR evidence |
| --- | --- | --- |
| 1 | Path-prefix mismatch | TDD exercises exact heartbeat path, extra-suffix, trailing slash, case variation, URL encoding, `..`, and empty path; CR confirms the listener registers only the documented path. |
| 2 | null / empty string / array | TDD covers missing update fields, missing/empty/whitespace secret, empty JSON object, and malformed heartbeat body without a liveness update. |
| 3 | Authorization bypass | TDD covers unconfigured sender, configured sender, absent/mismatched heartbeat secret, and indirect local fallback; CR enumerates Telegram command and HTTP heartbeat entries from the watchdog main loop. |
| 4 | Token format / comparison | TDD covers empty, whitespace, overlong, and non-ASCII test secrets plus a source assertion that heartbeat-secret comparison uses a constant-time primitive. |
| 5 | Error-code consistency | TDD requires the same documented `403` response shape/reason for remote heartbeat credential rejection and no privileged command side effect for rejected Telegram updates. |
| 6 | Exception propagation | TDD injects malformed `getUpdates` data, invalid JSON, and transport failure; the watchdog remains running and never updates liveness or executes a command accidentally. |
| 7 | Test coverage matches description | CR maps every `WD-*` acceptance rule to a focused test and verifies that removing the authorization gate makes the corresponding test fail. |

## Completion evidence

Before handoff, the implementer must provide:

1. test commands and passing output for this ticket's focused tests;
2. applicable regression results and any environment blocker;
3. a CodeReview.md-compliant review conclusion; and
4. confirmation that no real process, network, Telegram, or secret was used
   in automated tests.

## Handoff gate

This ticket is superseded and cannot enter implementation. The replacement
specification is `SPEC-RTX-WATCHDOG-NETWORK-001`; its ticket must be approved
before any watchdog source or test change.
