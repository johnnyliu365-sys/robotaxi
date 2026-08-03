# Logic Engine Required B Access-Token Configuration

- **SPEC ID:** SPEC-RTX-LOGIC-CONFIG-001
- **Status:** APPROVED — project-owner approval recorded 2026-08-04 Asia/Taipei
- **Owner:** Project owner
- **Prepared by:** wayfinder-spec
- **Date:** 2026-08-03 Asia/Taipei
- **Change record:** RCL-2026-08-03-010

## Problem

The Logic Engine has a non-empty, credential-like fallback for its B-machine
access-token environment setting. The B-machine receiver does not share that
fallback: it accepts the internal request only when a non-empty environment
value is configured. This is both a source-secret exposure and a configuration
ambiguity. Source review does not establish whether any running deployment
accepts the fallback, so remediation must be planned without assuming a live
credential rotation state.

## Proposed contract

1. Logic Engine B-machine authentication requires an explicitly configured,
   non-empty `B_ACCESS_TOKEN`; source code, tests, fixtures, documentation,
   and commit messages must contain no real token fallback.
2. If the token is absent or unusable, the process must fail closed before any
   authenticated internal API request. Its error must identify the missing
   configuration without logging a credential or request authorization header.
3. A configured test token remains supported in isolated tests; no production
   token, server, or network call is allowed during test execution.
4. The Logic Engine's feature extraction, coordinate usage, correct
   13-dimensional tensor content, `.npy` output contract, and existing `v12`
   artifact name are unchanged when valid configuration is present.
5. Rollout is a separately authorized operator action. The implementer must
   provide a pre-rollout configuration checklist, not set or rotate any real
   credential.

## Scope

Included:

- Logic Engine B-token configuration/bootstrap seam;
- focused isolated tests; and
- directly related B-machine deployment/runbook documentation.

Excluded:

- Logic Engine feature, model, coordinate, tensor, `.npy`, and artifact-name
  behavior;
- Android order automation and accessibility behavior;
- watchdog behavior, receiver authorization design, production secret rotation,
  deployment rollout, and external service calls.

## Acceptance criteria

| ID | Requirement |
| --- | --- |
| LE-CONFIG-001 | Repository source and test fixtures contain no non-empty B access-token fallback. |
| LE-CONFIG-002 | Without a configured B access token, startup/configuration validation fails before any authenticated request is issued and does not log a credential. |
| LE-CONFIG-003 | With an injected test token, the authenticated request configuration uses that test value through a mocked transport only. |
| LE-COMPAT-001 | Tests demonstrate no change to the existing 13-dimensional feature/tensor contract, `.npy` output contract, or `v12` artifact name. |
| LE-OPS-001 | Documentation supplies a placeholder-only pre-rollout configuration checklist and rollback/alert observation guidance. |

## Verification and handoff

The implementation must isolate configuration validation from processing so
tests can run without real network or token values. It must run focused tests,
the applicable existing regression suite, and CodeReview.md review before
handoff. If deployment configuration cannot be verified safely, record that as
an operational gate; do not compensate by restoring a source fallback.

## Approval record

Approved by the project owner on 2026-08-04 Asia/Taipei. This authorizes only
the stated ticket scope in the separate Implementation worktree; every listed
exclusion remains unapproved.
