# 01 — Required B Access Token Without Algorithm Change

- **Ticket ID:** RTX-LOGIC-CONFIG-001
- **Status:** APPROVED — project-owner approval recorded 2026-08-04 Asia/Taipei
- **Specification:** SPEC-RTX-LOGIC-CONFIG-001
- **Change record:** RCL-2026-08-03-010
- **Current owner:** wayfinder-spec
- **Implementation owner:** To be assigned only after approval and master
  integration

## Objective

Remove the Logic Engine's source fallback for B access and require explicit
configuration, without changing any configured-run algorithm behavior.

## Implementation scope after approval

- Isolate and validate B access-token configuration before authenticated
  internal requests.
- Remove the non-empty source fallback without printing it or replacing it with
  another credential-like literal.
- Add focused, mocked tests for missing and injected test-token behavior.
- Add an operator pre-rollout checklist using placeholders only.

## Explicitly prohibited

- Do not alter coordinates, feature extraction, model logic, 13-dimensional
  tensor content, `.npy` output, or the `v12` artifact name.
- Do not alter Android accessibility or automatic order-send behavior.
- Do not alter receiver authorization, either watchdog, production secrets,
  deployment state, or external provider settings.
- Do not contact real services or use real credentials in tests, logs, commits,
  or documentation.

## TDD verification matrix

| Test ID | Red behavior to demonstrate | Green behavior |
| --- | --- | --- |
| LE-CONFIG-001 | Source/configuration permits a non-empty embedded B-token fallback. | Only explicit runtime configuration provides a token. |
| LE-CONFIG-002 | Missing configuration reaches an authenticated request or leaks a token. | Validation fails closed before transport and emits a sanitized error. |
| LE-CONFIG-003 | A provided test token cannot be passed through the request seam. | A mocked request receives the injected test value only. |
| LE-COMPAT-001 | Configuration refactor changes 13-dimensional output or artifact compatibility. | Existing 13-dimensional and `v12` output contract remains unchanged. |
| LE-OPS-001 | Operators lack a safe pre-rollout configuration check. | Placeholder-only runbook documents configuration and rollback observation. |

## CodeReview §2.1 defect matrix (part of TDD design)

| # | Defect class | Required TDD or CR evidence |
| --- | --- | --- |
| 1 | Path-prefix mismatch | N/A: this ticket changes configuration bootstrap only, not a URI/file route. |
| 2 | null / empty string / array | TDD covers absent, empty, whitespace-only, and invalid test configuration values before any request seam is reached. |
| 3 | Authorization bypass | TDD proves neither direct configuration nor an indirectly built request header can use a source fallback or reach the internal API without explicit configuration; CR traces all B-token request construction. |
| 4 | Token format / comparison | TDD treats the token as opaque, rejects absent/blank values, preserves a valid injected synthetic value unchanged, and source-scans for non-empty literal fallbacks; no secret comparison occurs in this component. |
| 5 | Error-code consistency | TDD requires one sanitized, documented missing-configuration outcome without embedding the token or creating a false successful request result. |
| 6 | Exception propagation | TDD injects configuration and mocked transport failures, explicitly asserting fail-closed behavior and whether the error is returned or raised at the bootstrap seam. |
| 7 | Test coverage matches description | CR maps `LE-CONFIG-*`, `LE-COMPAT-001`, and `LE-OPS-001` to tests and verifies a restored fallback makes a test red. |

## Completion evidence

Before handoff, the implementer must provide:

1. focused test commands and passing output using only mocked transport;
2. applicable regression results and any environment blocker;
3. a CodeReview.md-compliant review conclusion;
4. a source-secret scan demonstrating no embedded B-token fallback; and
5. confirmation that no algorithm, tensor, `.npy`, or artifact-name behavior
   changed.

## Handoff gate

Project-owner approval is recorded on 2026-08-04 and this ticket is now on
master. Implementation may begin only in the separate Implementation worktree,
within this ticket's stated scope and exclusions.
