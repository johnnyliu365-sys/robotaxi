# 01 — Confirmed ETA and Hold Gate for Automatic Car-Card Send

- **Ticket ID:** RTX-AUTO-SAFETY-001
- **Status:** SUPERSEDED — 2026-11-19 Asia/Taipei. Replaced by [RTX-ETA-REPLY-001](../eta-single-send/01-eta-single-send.md). Do not resume or integrate the old car-card candidate.
- **Specification:** SPEC-RTX-AUTO-SAFETY-001
- **Change record:** RCL-2026-08-03-011
- **Current owner:** wayfinder-spec
- **Implementation owner:** `implementation_auto_safety`, one low-tier Codex owner in the dedicated worktree bound below; reviewer/control owner `wayfinder-spec`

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

## 2026-10-30 single-ticket admission

- **Owner continuation:** The project owner answered 「核准」 after this ticket was named as the next issue. This confirms starting this already-approved ticket, not a new feature or authority for real LINE, push, merge, deployment, or sending.
- **Finite closure:** `RTX-AUTO-SAFETY-001/CLOSURE-v1` is one observable result: a car card is scheduled, pasted and sent only after a successful ETA send click and while server permission is on, debug is off, and review hold is false at each delayed effect boundary. Otherwise no automatic car-card paste/send occurs and the existing ETA failure/hold outcome is preserved with a non-sensitive stopped reason.
- **Source / Context:** direct remote readback `origin/master@ae09b5e53f88e7714aa29589798686272650bd0a` before this admission commit; tracked `CONTEXT.md` blob `e64b46f41ff12444edca4ecfee2e3652a6b0d001`. The owner worktree starts from the master commit containing this admission section, never from the unmerged card-group-mention branch.
- **Worktree / branch / lane:** reviewer-created repository-contained `worktree-implementation-auto-safety`, `codex/implementation-auto-safety`; same-lifetime direct, one owner, no helper. The owner verifies its Git HEAD equals the ticket-bearing master baseline before its first edit.
- **Profile / capability:** LOCAL Alpha/pre-MVP; HIGH_ASSURANCE review because the code guards an external LINE send effect, though tests perform no external effect. The previously requested low-tier implementer is paired with independent control-owner review and reverse mutation; capability failure returns `BLOCKED`, never weakens the gate.
- **Language / type:** Kotlin. New gate input, stage, decision and hold reason are immutable named types/enums or sealed states; no `Any`, unvalidated dynamic map or string-coded domain state. Kotlin compilation and Android lint are required. Repository-wide type migration is excluded.
- **Composition root / writable scope:** Android `app/src/main/AndroidManifest.xml` registers `A2`; change only `app/src/main/java/com/example/myapplication/OrderAccessibilityService.kt`, one pure `CarCardSendGate.kt` in the same package, focused JVM tests under `app/src/test/java/com/example/myapplication/`, this ticket's evidence, `doc/WorkProgressReport.md`, and the synchronized module boundary map in `docs/PROJECT_ARCHITECTURE.md`. `OrderRepository` policy, parser, ETA calculation, group/mention matching, backend, watchdog, Logic Engine, Gradle versions and deployment are read-only.
- **Typed gate contract:** `CarCardGateStage` distinguishes after-ETA-click, before-delayed-paste, and before-delayed-send. `CarCardGateInput` contains confirmed ETA click, current server permission, debug mode, and active review hold as explicit booleans. `CarCardGateDecision` is Allow or Stop with a finite reason (ETA not confirmed, permission revoked, debug mode, review hold). A2 samples current flags again at both delayed boundaries; the gate has no Android, storage, network or send effect. Empty/missing configured car-card content remains the existing no-card stop, never a fallback message.
- **TDD / actual path:** Apply only the 2026-11-18 approved procedure below. Tests must call the same coordinator/effect path A2 uses and assert both fake effect callbacks and stopped result; pure-gate-only green tests are insufficient. Map AUTO-CARD-001–005 one-to-one, including null/empty/whitespace/no-card, permission loss at each delay, debug/hold flips, missing send button or failed click, normal group-specific card, and no duplicate effect. If authentic baseline-red cannot be obtained without prohibited Android actions, return `BLOCKED` rather than invent evidence.
- **Verification:** focused `:app:testAggressiveDebugUnitTest --tests com.example.myapplication.CarCardSendGateTest`, affected automation regressions, `:app:lintAggressiveDebug`, `:app:assembleAggressiveDebug`, `git diff --check`, and an offline smoke through the production decision seam with fake effect callbacks. Reviewer independently reverse-mutates a different production door and reads unfiltered output. No real accessibility action, LINE launch, car-card content, production log, or provider call is permitted.
- **Security / XSS:** XSS, WebView and privileged JavaScript N/A; no HTML/DOM sink. External LINE send is a prohibited test effect and remains guarded by existing runtime policy. Logs contain stable reason codes, not text, addresses, tokens or precise location. No new dependency or secret is authorized.
- **Return / rollback:** `ImplementationReturn=COMPLETED|BLOCKED|CHANGE_DETECTED` with exact commit, first-red, green, smoke, lint/build, reverse-mutation-ready evidence, worktree cleanliness and excluded-path check. Rollback is an additive revert or reviewed forward-fix of this ticket's implementation commit; never a reset, silent gate relaxation, or real LINE operation.

## 2026-10-30 implementation admission result

- The assigned owner verified `169d1f64cec6c602b9477fe4c02b29c430041e08` and a clean dedicated worktree, then returned `ImplementationReturn=BLOCKED` with no edits or commit.
- Static evidence: `OrderAccessibilityService.kt` invokes `sendCarCardFinal` even when the ETA click reports `false`; the delayed paste and send do not recheck all required conditions. The existing Android service has no safe JVM behavior-test seam; tests may not perform real accessibility or LINE actions.
- `Workflow.md` §1.5 requires an executable, externally observable red test before production-source changes and says to stop and return to specification when no test seam exists. The admission note's proposed seam-first order cannot override that rule. A compiler-only missing-symbol red or source-string assertion is not acceptable evidence for this safety behavior.
- No red/green test, lint, build, smoke, reverse mutation, or live send was performed. Implementation stays stopped pending an explicitly confirmed test-seam procedure; existing acceptance criteria and prohibited effects remain unchanged.

## 2026-11-18 approved test-seam correction

- **Approval / scope:** The project owner answered 「核准」 to the exact question of first extracting a no-behavior-change test seam for this ticket, updating workflow and specification, then running real red/green and review. This resolves only the 2026-10-30 test-seam blocker; no product AC, model/tensor, real LINE, deployment, push or merge scope changed.
- **Stage 0, before defect red:** In the existing owner worktree, extract only the car-card stage sequencing from A2 to a JVM-callable pure Kotlin coordinator in `CarCardSendGate.kt`; A2 must call that coordinator. Supply fake scheduler/effect callbacks and typed current-state inputs. Preserve *the defective baseline* exactly: the ETA click result remains ignored, the existing initial/late permission checks remain in their old places, and delays, paste/send order, result reporting, finalization and clipboard behavior stay unchanged. Do not add any safety guard yet. Record the pre/post extraction diff plus existing focused tests and `:app:assembleAggressiveDebug` results. If equivalence cannot be shown, stop.
- **Stage 1, genuine red:** Add behavior tests through that production coordinator with fake effects. The failed ETA click and each delayed hold/debug/permission flip must execute and fail for the original unsafe effect, while a normal authorized path remains observable. A missing method/type, compile error, source-text assertion or test-only duplicate is not red evidence. Record named test, unfiltered failing assertion and why it is the original defect.
- **Stage 2, smallest fix:** Add the typed guard and resample current state before scheduling, delayed paste and delayed send. Keep no-card/failed-click stopped outcomes finite and non-sensitive; no fallback or duplicate effects. Tests green, affected regressions, lint/build and offline smoke follow. Update `docs/PROJECT_ARCHITECTURE.md` boundary map when the coordinator is added. Reviewer independently checks Stage 0 equivalence and reverse-mutates a different production door.
- **Failure / ownership:** Same ticket, same implementation owner, same branch/worktree; no helper or new dependency. The 2026-10-30 `BLOCKED` result remains historical. The implementation owner may resume only from the committed corrected ticket baseline; if the old worktree cannot fast-forward cleanly or the selected model capability is unavailable, return `BLOCKED` without source edits.
