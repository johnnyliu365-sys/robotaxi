# Map Viewer Access and Container Boundary

- **SPEC ID:** SPEC-RTX-MAP-ACCESS-001
- **Status:** APPROVED — project-owner approval recorded 2026-08-03 Asia/Taipei
- **Owner:** Project owner
- **Prepared by:** wayfinder-spec
- **Date:** 2026-08-03 Asia/Taipei
- **Change record:** RCL-2026-08-03-009

## Problem

The map data API validates configured map-view tokens, but the map page may be
loaded without one and interpolates a configured default token into its
JavaScript. This makes the page and API enforce different access boundaries.
The Docker configurations also need an explicit separation between the address
on which the process listens inside a container and the host interface on which
port 5001 is published.

## Proposed contract

1. Both `/map` and `/api/v1/map_data` require a configured, authorized
   map-view token before returning map data or a page capable of requesting it.
2. An absent or invalid token must result in an authorization response; it must
   not receive a default token, map data, or a rendered page containing an
   authorized bearer token.
3. The map page must not use `ROBOTAXI_TABLET_DEFAULT_TOKEN` as an
   unauthenticated bootstrap credential. A valid viewer-provided token may be
   used only after page authorization so the existing browser/API contract can
   operate.
4. In Docker, the map process must listen on a container-reachable interface;
   the A-machine, B-machine, and default compose host publication must be
   explicit about remaining loopback-only unless a later approved deployment
   change says otherwise.
5. The change must be tested using local Flask/compose validation only. It
   must not contact production data, map providers, or external services.

## Scope

Included:

- `Reciever_Read.py` map-page and data authorization behavior;
- focused map-viewer tests;
- `docker-compose.yml`, `docker-compose.a-machine.yml`, and
  `docker-compose.b-machine.yml` map-listener/publication configuration; and
- directly related map and deployment documentation.

Excluded:

- Android order automation and accessibility behavior;
- A-machine and B-machine watchdog behavior;
- Logic Engine behavior, its `v12` artifact name, and its correct
  13-dimensional tensor output;
- database schema/data migrations, production credentials, and production
  rollout.

## Acceptance criteria

| ID | Requirement |
| --- | --- |
| MAP-AUTH-001 | An absent or invalid token cannot retrieve map data or a map page that contains a usable authorized token. |
| MAP-AUTH-002 | A configured authorized token can retrieve both the map page and its corresponding map-data response. |
| MAP-AUTH-003 | No accepted map-page path depends on a default token being disclosed to an unauthenticated browser. |
| MAP-CONTAINER-001 | The map process listens on a container-reachable address in every supported compose configuration. |
| MAP-CONTAINER-002 | Host publication for the map viewer is explicitly loopback-only in the default, A-machine, and B-machine compose configurations. |
| MAP-TEST-001 | Focused tests cover authorized and rejected Flask paths; compose configuration is validated without starting production services. |

## Verification and handoff

The implementer must use the repository's red-green-refactor workflow, run the
focused map tests and a non-mutating compose configuration validation, then
record outcomes and any environment limitation in the ticket handoff. Browser
URLs, logs, tests, and documentation must use placeholders, never real map
tokens.

## Approval record

Approved by the project owner on 2026-08-03 Asia/Taipei. This authorizes only
the stated ticket scope in the separate Implementation worktree; every listed
exclusion remains unapproved.
