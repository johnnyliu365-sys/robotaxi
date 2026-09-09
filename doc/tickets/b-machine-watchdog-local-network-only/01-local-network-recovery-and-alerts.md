# 01 — B-machine Local Network Recovery and Alerts

- **Ticket ID:** RTX-WATCHDOG-NETWORK-001
- **Status:** DONE — local implementation validated on 2026-09-09
  Asia/Taipei; awaiting project-owner ticket confirmation
- **Specification:** SPEC-RTX-WATCHDOG-NETWORK-001
- **Change record:** RCL-2026-09-09-015
- **Context / baseline:** `CONTEXT.md` / `master@155825a`
- **Control owner / reviewer:** wayfinder-spec
- **Implementation owner:** `implementation_watchdog_network`
- **Implementation worktree / branch:**
  `worktree-implementation-watchdog-network` /
  `codex/implementation-watchdog-network`
- **Implementation capability:** Codex native same-lifetime implementation
  under the approved POC profile; no model override
- **Environment:** LOCAL only
- **Delivery profile:** POC; no deployment, external configuration, provider
  administration, or real Telegram activity is authorized

## Single observable outcome

On B-machine, the watchdog detects local network loss, attempts the bounded
configured recovery only after the threshold and outside the cooldown, and
emits outbound alert outcomes—without creating or controlling a Logic Engine
process or exposing any inbound watchdog interface.

## Scope

Writable source and test scope:

- `watchdog_agent.py`;
- new `test_watchdog_agent.py`; and
- this ticket plus its completion evidence.

The implementer may introduce named Python value types and an injectable local
network-loop seam within `watchdog_agent.py` only. No new runtime, module,
dependency, environment-variable value, service, listener, process, or
provider integration is allowed.

## Explicitly prohibited

- Do not modify `logic_engine.py`, its coordinates-to-city/time/tide behavior,
  correct 13-dimensional tensor content, `.npy` output, or `v12` artifact
  name.
- Do not modify A-machine `watch_dog.py`, Android, backend/API, database/data,
  Docker/deployment, real network settings, or Telegram credentials.
- Do not retain or introduce Logic Engine launch, poll, terminate, restart, or
  status behavior in `watchdog_agent.py`.
- Do not retain or introduce Telegram update polling, inbound commands, HTTP
  heartbeat handling, A-machine heartbeat state, or report-queue forwarding.
- Do not execute real subprocess recovery commands, network requests, or
  Telegram calls in tests or smoke tests.

## Contracts and type preflight

The implementation must replace dynamic loop state with named, inspectable
Python types in `watchdog_agent.py`:

- `NetworkHealth` enum with finite `ONLINE` and `OFFLINE` values;
- immutable `NetworkWatchdogConfig` that normalizes environment-boundary
  values before they enter loop behavior; and
- explicit `NetworkWatchdogState` for failure count and last recovery attempt.

The local cycle accepts the normalized config/state plus injected probe,
recovery, notifier, and clock dependencies. It returns the next explicit
state; no unvalidated dynamic environment mapping may enter the loop.

Before the first green result, tests construct each public type with valid
values and reject malformed/null/empty boundary values. A focused source test
must prove no bypass constructor, dynamic attribute lookup, or Logic Engine
lifecycle symbol reaches the local cycle.

**Strict checker:** `DEFERRED`. The repository has no configured global Python
strict type checker; the implementer must run syntax compilation and record
this deferred prerequisite in completion evidence.

## Acceptance closure set — revision 1

| ID | Acceptance condition |
| --- | --- |
| NW-LOCAL-001 | Starting the watchdog and executing a local cycle creates no Logic Engine child process, and no lifecycle/status behavior for `logic_engine.py` is reachable. |
| NW-LOCAL-002 | An online probe causes no recovery command, clears an existing failure count, and emits a restoration alert only when recovering from prior failures. |
| NW-LOCAL-003 | Offline probes below the configured threshold do not recover; a threshold-reaching failure invokes exactly one recovery attempt when cooldown permits it. |
| NW-LOCAL-004 | Recovery success resets failure state and notifies success; recovery failure reports failure, preserves a non-success state, and the next cycle remains runnable. |
| NW-LOCAL-005 | No inbound Telegram polling/command route, HTTP heartbeat server, A-machine heartbeat, or report-queue forwarding is registered or reachable. |
| NW-LOCAL-006 | Probe, recovery, clock, and outbound-alert failures neither terminate the watchdog loop nor report a false successful recovery. |
| NW-TYPE-001 | Network configuration and loop state are normalized named types with defined null/empty behavior before loop execution. |

## TDD design

| Test ID | First-red behavior | Green behavior |
| --- | --- | --- |
| NW-RED-001 | Existing startup invokes Logic Engine lifecycle code or exposes Logic Engine status. | Startup/cycle uses only the typed local-network loop; no Logic Engine symbol or child process is reachable. |
| NW-RED-002 | An online probe with prior failures runs recovery or emits a duplicate recovery alert. | It resets state without recovery and sends restoration only for a genuine prior outage. |
| NW-RED-003 | Threshold and cooldown are ignored or allow duplicate recovery attempts. | Recovery occurs once at threshold and only after cooldown. |
| NW-RED-004 | Failed recovery is marked successful or ends the next cycle. | Failed recovery alerts accurately and preserves a runnable loop; success resets the counter. |
| NW-RED-005 | A Telegram update poll, HTTP listener, heartbeat state path, or report queue remains callable. | Source and behavior tests establish that no inbound/relay path is registered. |
| NW-RED-006 | Injected probe/recovery/notifier/clock failures escape the cycle or falsely indicate success. | The cycle records the safe failure outcome and continues. |
| NW-TYPE-RED-001 | Raw environment values enter the loop without normalization. | Invalid input is rejected/normalized at `NetworkWatchdogConfig`; valid enum/state instances round-trip. |

### CodeReview §2.1 defect matrix (part of TDD design)

| # | Defect class | Required TDD or CR evidence |
| --- | --- | --- |
| 1 | Path-prefix mismatch | N/A after this ticket: no HTTP route or file-path dispatch may remain. TDD source/behavior test proves no heartbeat handler/server is registered; CR scans all `watchdog_agent.py` entry points for a reintroduced route. |
| 2 | null / empty string / array | TDD passes `None`, `''`, whitespace-only values, empty URL list, and empty mapping to configuration normalization. The ticket records which values are invalid versus normalized defaults; the loop never receives raw input. |
| 3 | Authorization bypass | The new contract exposes no inbound privileged resource. TDD proves direct and indirect entry points cannot poll Telegram, dispatch commands, start an HTTP listener, or update remote heartbeat state; CR enumerates every main-loop/startup entry from `watchdog_agent.py`. |
| 4 | Token format / comparison | N/A after inbound control removal: no inbound credential is parsed or compared. TDD source assertion rejects heartbeat-secret and Telegram-update handling symbols; tests use no real outbound token. |
| 5 | Error-code consistency | N/A: this local-only ticket exposes no HTTP/API response. TDD instead asserts a uniform non-success result/state for probe and recovery failures, while sanitized internal diagnostics distinguish probe, recovery, and notifier failure. |
| 6 | Exception propagation | TDD injects one failure each from probe, recovery command, notifier, and clock. Each asserts the next state, alert claim, and that the loop does not throw/terminate. |
| 7 | Test coverage matches description | CR maps `NW-LOCAL-001` through `NW-TYPE-001` one-to-one to focused tests, verifies each red output precedes its green change, and reverse-mutates the no-Logic-Engine / threshold gate to prove the test fails. |

## Verification plan

1. First red and green evidence: `python -m unittest test_watchdog_agent.py`.
2. Focused smoke test: `python -m unittest test_watchdog_agent.NetworkWatchdogSmokeTest` using only injected fakes; it must demonstrate online, threshold recovery, and recovery-failure paths without external effects.
3. Syntax verification: `python -m py_compile watchdog_agent.py test_watchdog_agent.py`.
4. Applicable regression: `python -m unittest test_order_extraction_model_v2.py`; failure unrelated to this ticket must be recorded and not hidden.
5. No configured Python strict checker exists; record `DEFERRED`, never claim a type-check pass.

## Review and handoff requirements

Before commit, the implementer must provide TDD red/green outputs, focused and
regression results, the smoke-test result, and a `CodeReview.md` conclusion.
The focused review must verify every prohibited boundary remains unmodified and
that no test caused a real subprocess, network request, Telegram call, secret
read, or deployment action.

Completion evidence must record the actual changed files, commit SHA, test
commands/results, `DEFERRED` type-check reason, review record, known limits,
and confirm that a subsequent ticket will not begin without project-owner
confirmation.

## Approval and dispatch gate

The project owner approved this ticket on 2026-09-09 Asia/Taipei. It authorizes
one clean Implementation worktree to mark it `IN_PROGRESS`, bind its verified
master baseline, run the first red test, and make only the changes stated here.

The project owner explicitly authorized a local same-lifetime dispatch on
2026-09-09. The implementer is bound only to the worktree, branch, baseline,
acceptance closure, scope, and exclusions named above. No remote push,
deployment, provider administration, or real external effect is authorized.

## Completion evidence — 2026-09-09 Asia/Taipei

- **Actual changes:** `watchdog_agent.py` now contains the typed local cycle
  only: `NetworkHealth`, immutable `NetworkWatchdogConfig`, explicit
  `NetworkWatchdogState`, finite alert/diagnostic types, and injected probe,
  recovery, notifier, and monotonic-clock dependencies. The composition root
  defers local environment loading until `main()` and exposes only outbound
  Telegram notification. `test_watchdog_agent.py` is the new fake-only
  contract and smoke suite.
- **Explicitly unmodified:** `logic_engine.py`, `watch_dog.py`, Android,
  backend/API, database/data, Docker/deployment, real network configuration,
  credentials, and every external provider state.
- **TDD red evidence:** Before source replacement,
  `python -m unittest test_watchdog_agent.py` produced eight expected errors:
  the legacy module had no `NetworkWatchdogConfig`. A review-driven boundary
  test then failed as expected because an unsafe configured restart-service
  value was accepted. Reverse mutation also failed as expected: changing the
  threshold gate to `<=` made
  `test_threshold_recovery_runs_once_and_respects_cooldown` report one rather
  than two recovery attempts; adding a forbidden lifecycle filename caused
  `test_local_cycle_has_no_inbound_or_lifecycle_bypass_surface` to fail. Both
  mutations were immediately reverted before final validation.
- **TDD green:** `python -m unittest test_watchdog_agent.py` — 8 tests passed.
  Coverage maps one-to-one: NW-LOCAL-001/NW-LOCAL-005 → source and
  reachability test; NW-LOCAL-002 → online restoration test; NW-LOCAL-003 →
  threshold/cooldown test; NW-LOCAL-004 → failed-recovery/runnable-next-cycle
  test; NW-LOCAL-006 → injected probe/recovery/notifier/clock failure test;
  NW-TYPE-001 → immutable type and environment-normalization test.
- **Smoke:** `python -m unittest test_watchdog_agent.NetworkWatchdogSmokeTest`
  — passed (one fake-only test covering online, threshold success, and
  recovery failure). No `main()` invocation, subprocess, network request,
  Telegram call, dotenv load, secret read, or deployment action occurred.
- **Syntax:** `python -m py_compile watchdog_agent.py test_watchdog_agent.py`
  — passed.
- **Applicable regression:** `python -m unittest test_order_extraction_model_v2.py`
  — 13 tests passed.
- **Strict type checker:** `DEFERRED`; no repository-wide Python strict
  checker is configured, as documented by this ticket and Workflow §3.5.
- **Focused CodeReview.md conclusion:** `APPROVED`. The review found no
  changed prohibited file and the source scan for Logic Engine lifecycle,
  inbound Telegram polling/commands, HTTP/heartbeat, report-forwarding,
  dynamic attribute lookup, or child-process lifecycle symbols was clean.
  All local entry paths are `main()` → typed cycle → injected dependencies.
  The §2.1 path/authorization/token cases are N/A after removal and covered
  by the source/reachability test; null/empty configuration and each injected
  external exception are covered by TDD; no HTTP error-code surface remains.
  The restart-service boundary now accepts only safe service-name syntax.
- **Known limits / residual risk:** Actual local recovery commands and
  outbound Telegram delivery remain intentionally unexecuted under this
  LOCAL POC ticket. Their adapters have bounded timeouts and the cycle catches
  their failures, but real environment validation needs separately authorized
  operational work.
- **Commit:** The single local implementation commit closing this ticket is
  reported in the implementation handoff; no push was performed.
- **Next step:** Await project-owner confirmation before any subsequent
  ticket is started.
