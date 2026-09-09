# B-machine Watchdog: Local Network Only

- **SPEC ID:** SPEC-RTX-WATCHDOG-NETWORK-001
- **Status:** APPROVED — project-owner approval recorded 2026-09-09 Asia/Taipei
- **Owner:** Project owner
- **Prepared by:** wayfinder-spec
- **Date:** 2026-09-09 Asia/Taipei
- **Baseline:** `master@e827cea`
- **Change record:** RCL-2026-09-09-015
- **Context:** `CONTEXT.md`, revised for this requirement change
- **PRD:** N/A
- **Environment:** LOCAL only; no deployment or external configuration change

## Problem and goal

`watchdog_agent.py` currently owns unrelated duties: Logic Engine process
lifecycle, Telegram inbound commands, A-machine heartbeat reception, report
forwarding, and local network recovery. The approved target is a narrowly
scoped B-machine watchdog that only detects local network loss, attempts the
already-configured local recovery action, and emits outbound Telegram alerts.

Success means the watchdog continues to perform its existing local network
check and threshold/cooldown recovery behavior, while no watchdog code path
can start, stop, poll, restart, or status-report `logic_engine.py`.

## Confirmed behavior

1. The watchdog periodically checks local network reachability using the
   configured test URLs.
2. Consecutive local failures reaching the configured threshold trigger the
   existing bounded recovery procedure and obey its cooldown.
3. The watchdog emits outbound Telegram alerts for detected outage, recovery
   attempt, recovery success, recovery failure, and spontaneous restoration.
4. The watchdog does not launch, monitor, terminate, restart, or report Logic
   Engine, including through Telegram commands.
5. The watchdog does not accept Telegram inbound commands, receive A-machine
   heartbeat requests, or forward report-queue content. These responsibilities
   are excluded by the local-network-only boundary.
6. Network-request, recovery-command, and Telegram-send failures are handled
   without ending the watchdog loop or fabricating a successful recovery.

## Scope and source boundary

Included:

- `watchdog_agent.py` only, plus focused watchdog tests and directly related
  watchdog documentation;
- removal of Logic Engine lifecycle and nonlocal inbound/relay responsibilities
  from that watchdog; and
- preservation of local network detection, automatic recovery, and outbound
  Telegram alerts.

Excluded:

- `logic_engine.py`, its coordinates-to-city/time/tide behavior, correct
  13-dimensional tensor content, `.npy` output, and `v12` artifact name;
- A-machine `watch_dog.py`, Android, backend API behavior, database/data,
  deployment, provider administration, real network configuration, and real
  Telegram credentials.

## Architecture and contracts

The B-machine watchdog composition root remains `watchdog_agent.py`. Its
outbound Telegram notifier is an alert dependency only; it is not an inbound
control interface. The local network probe and recovery command runner remain
the only operational dependencies. No HTTP listener, report queue consumer,
or child process for Logic Engine is registered.

The required observable contract is a running local watchdog loop with no
Logic Engine child process, no local HTTP listener, and no Telegram update
polling. Its configurable network inputs remain environment-variable names
only: `NETWORK_TEST_URLS`, `NET_CHECK_INTERVAL`,
`NET_FAILURES_BEFORE_RECOVERY`, `NET_RECOVERY_COOLDOWN`,
`ALLOW_NETWORK_ADAPTER_RESET`, `NETWORK_ADAPTER_NAME`, `WIFI_PROFILE_NAME`,
and `NETWORK_RESTART_SERVICES`. No values are recorded in source or tests.

## Acceptance criteria

| ID | Requirement |
| --- | --- |
| NW-LOCAL-001 | Starting the watchdog creates no Logic Engine child process and does not refer to `logic_engine.py`. |
| NW-LOCAL-002 | A successful local network probe does not run recovery and clears a prior failure count. |
| NW-LOCAL-003 | Failures below the configured threshold do not run recovery; reaching the threshold runs one recovery attempt subject to cooldown. |
| NW-LOCAL-004 | Recovery success resets the failure count and sends a recovery alert; recovery failure sends a failure alert and the loop continues. |
| NW-LOCAL-005 | No Telegram update polling, inbound command dispatch, HTTP heartbeat listener, A-machine heartbeat state update, or report-queue forwarding remains reachable. |
| NW-LOCAL-006 | Probe, recovery-command, and alert-send exceptions retain a running watchdog loop and never claim recovery succeeded. |
| NW-TEST-001 | Focused tests use mocks/fakes only; no real subprocess, network, Telegram, secret, or production configuration is used. |

## Risks, compatibility, and rollback

The deliberate compatibility break is that the B-machine watchdog no longer
provides Logic Engine supervision, remote commands, A-machine heartbeat, or
report forwarding. Logic Engine remains unchanged and may be operated only by
its separately approved owner/process. This is a LOCAL-only source change;
there is no deployment authorization.

Rollback is a source-level revert of the implementation commit only after a
newly approved ticket; no process, configuration, provider, or credential
change is authorized by this specification.

## Approval record

Approved by the project owner on 2026-09-09 Asia/Taipei. This authorizes
creation of the replacement ticket only. Source and test changes remain
prohibited until that ticket is explicitly approved.
