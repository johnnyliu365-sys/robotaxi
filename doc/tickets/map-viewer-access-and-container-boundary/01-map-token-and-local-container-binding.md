# 01 — Map Token and Local Container Binding

- **Ticket ID:** RTX-MAP-ACCESS-001
- **Status:** APPROVED — project-owner approval recorded 2026-08-03 Asia/Taipei
- **Specification:** SPEC-RTX-MAP-ACCESS-001
- **Change record:** RCL-2026-08-03-009
- **Current owner:** wayfinder-spec
- **Implementation owner:** To be assigned only after approval and master
  integration

## Objective

Make the map page and map-data API use the same explicit token boundary, and
make local-only Docker publication compatible with the map process binding.

## Implementation scope after approval

- Validate the configured map-view token before rendering `/map`.
- Remove the unauthenticated default-token bootstrap from the map template.
- Preserve valid authenticated browser access to the API.
- Configure the map listener and host port publication according to
  `MAP-CONTAINER-001` and `MAP-CONTAINER-002`.
- Add focused Flask tests and validate compose configuration without starting
  production services.
- Update only directly related documentation.

## Explicitly prohibited

- Do not alter Android accessibility or automatic order-send behavior.
- Do not alter either watchdog implementation.
- Do not alter Logic Engine behavior, its `v12` artifact name, or its correct
  13-dimensional tensor output.
- Do not use production databases, map providers, credentials, or tokens in
  tests, logs, commits, or documentation.
- Do not deploy, publish a wider host port, or change master as part of this
  ticket.

## TDD verification matrix

| Test ID | Red behavior to demonstrate | Green behavior |
| --- | --- | --- |
| MAP-AUTH-001 | An unauthenticated request receives a page with a usable default token or map data. | It receives an authorization response with no usable token. |
| MAP-AUTH-002 | An authorized request cannot load the page/API pair. | It can load both paths using the configured test token. |
| MAP-AUTH-003 | A page succeeds only because a server default was injected. | Authorization occurs before rendering and does not bootstrap an anonymous viewer. |
| MAP-CONTAINER-001 | The container port has no listener reachable through its container interface. | The compose map service sets an explicit container-reachable bind. |
| MAP-CONTAINER-002 | A default compose map port publishes to all host interfaces. | Every supported compose file publishes 5001 on host loopback only. |

## CodeReview §2.1 defect matrix (part of TDD design)

| # | Defect class | Required TDD or CR evidence |
| --- | --- | --- |
| 1 | Path-prefix mismatch | TDD tests exact `/map` and `/api/v1/map_data`, extra suffix, trailing slash, case variation, URL encoding, `..`, and empty path; CR checks Flask route registration. |
| 2 | null / empty string / array | TDD covers absent, empty, whitespace, repeated/empty token query values, and empty configured token set. |
| 3 | Authorization bypass | TDD proves neither map page, data API, rendered template, nor compose-exposed path returns usable data/token to an unauthorised request; CR traces both page and API paths. |
| 4 | Token format / comparison | TDD covers whitespace, case, overlong, and non-ASCII synthetic tokens; source assertions require configured bearer-token comparison to use the approved constant-time helper. |
| 5 | Error-code consistency | TDD requires absent and invalid token requests to receive the same documented authorization status/body without disclosing whether a token exists. |
| 6 | Exception propagation | TDD injects missing database/configuration and malformed query values; the response remains controlled and contains no token or stack trace. |
| 7 | Test coverage matches description | CR maps `MAP-AUTH-*` and `MAP-CONTAINER-*` to Flask/compose tests and checks that bypassing page authorization makes a test red. |

## Completion evidence

Before handoff, the implementer must provide:

1. focused Flask test command and passing output;
2. non-mutating compose configuration validation for all three compose files;
3. applicable regression results and any environment blocker;
4. a CodeReview.md-compliant review conclusion; and
5. confirmation that no real token, database, external service, or deployment
   was used.

## Handoff gate

Project-owner approval is recorded on 2026-08-03 and this ticket is now on
master. Implementation may begin only in the separate Implementation worktree,
within this ticket's stated scope and exclusions.
