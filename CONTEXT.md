# Robotaxi / RTX Helper Context Map

Updated: 2026-07-31 Asia/Taipei

This is the project fact map required by [Workflow.md](Workflow.md). It is not
an alternative workflow, task list, or deployment authorization.

## Product and success criteria

RTX Helper is a driver-side assistant for noisy LINE dispatch groups. It must
capture likely order evidence broadly, turn usable orders into clean and fast
driver cards, and perform only guarded LINE automation.

Current priorities are:

1. Do not miss usable orders, especially integrated and pickup-only orders.
2. Do not send wrong or duplicated LINE automation text.
3. Keep the normal grid free of parser, runtime, and debug internals.
4. Resolve locations cache-first so normal operation does not require a Google
   API request for every order.

The product and behavior baseline is described in
[docs/CURRENT_DEVELOPMENT_STATUS.md](docs/CURRENT_DEVELOPMENT_STATUS.md) and
[docs/PROJECT_ARCHITECTURE.md](docs/PROJECT_ARCHITECTURE.md).

## Core domain facts

- **Current parser status (2026-07-29):** structurally integrated messages
  route through the dedicated frame-local parser after an exact
  correction-memory hit is considered. Dropoffs cannot be borrowed across a
  blank, new-order, header, or footer boundary. The local single-order case
  retriever remains pending; the older forward-looking wording below is
  historical context.

- An **order** is an order-like LINE evidence item that survives source/noise,
  structure, address, dispatch-context, integrated-split, and validation
  stages. Outcomes include usable order, truncated-pending, noise, or review.
- Production extraction is **parser/rules-first**. `CorrectionBackedOrderExtractor`
  is a correction-backed rules extractor, not the future trained model.
- An integrated order is identified by original-text structure, not by a
  group name, route-code letter, or the literal `整合單` alone. The dedicated
  integrated-order frame parser is implemented by
  [Ticket 02 — Integrated Frame Parser and Endpoint Locality](doc/tickets/integrated-order-frame-parser-and-local-case-routing/02-integrated-frame-parser-endpoint-locality.md)
  (`7ea07da`): it binds a dropoff cue only to a preceding pickup within the
  same bounded frame and never borrows across blank, new-order, header, or
  footer boundaries. See `RCL-2026-07-29-003` and
  `SPEC-RTX-INTEGRATED-FRAME-001`.
- Backend decisions expose an explainable message-level `message_kind`
  (`integrated` or `single`) and `message_kind_trace`. The classifier itself
  is structural only and never extracts endpoints; the backend decision
  pipeline uses `message_kind == "integrated"` to select the implemented
  Ticket 02 frame parser after correction-memory lookup.
- For non-integrated messages, a future local case retriever may select a
  single-order parser profile from regex-normalised, human-reviewed examples.
  It is advisory only: raw-text deterministic extraction remains responsible
  for endpoints, exclusions, and automation eligibility. No cloud RAG or
  external embedding call is permitted.
- Order cards show immediate/reservation/代駕 type, pickup, dropoff,
  reservation time, remarks, age, driver-to-pickup distance, and applicable
  fat/nearby/homecoming markers. They never show runtime or parser-risk text.
- A fat order is `pickup-to-dropoff bird distance × 1.25 >= user threshold`.
  This differs from the card's driver-to-pickup distance.
- Automation uses one combined road-or-landmark keyword plus ETA. MW sends it
  without a dispatcher mention; non-MW uses a real LINE mention only where the
  automation rule requires one.
- Approved outbound rule (2026-11-19): ETA reply is the only automatic send; no automatic car-card paste or second send. The offline 200 ms and safety contract is [SPEC-RTX-ETA-REPLY-001](doc/specs/eta-single-send.md). This is intended behavior; the baseline still has the old car-card effect until this ticket is implemented.
- Tagged-mention reminders are separate from the order grid.
- A1 notification reading keeps the Android minSdk 24 contract for current and historic message envelopes; see [SPEC-RTX-NOTIF-ENVELOPE-001](doc/specs/notification-envelope-compatibility.md). As of the approved port baseline, master still has the incompatible framework call; the associated repair is scoped to A1 extraction, not the order parser.

Detailed contracts: [docs/PROJECT_ARCHITECTURE.md](docs/PROJECT_ARCHITECTURE.md),
[docs/ORDER_LOCATION_TYPES.md](docs/ORDER_LOCATION_TYPES.md), and
[docs/APP_RUNTIME_POLICY.md](docs/APP_RUNTIME_POLICY.md).

## Deployable-runtime composition roots

This repository contains multiple deployable runtimes. Each has its own
composition root; no single file is the composition root for all of them.

| Runtime | Composition root | Registered external inputs / responsibility |
| --- | --- | --- |
| Android app | `app/src/main/AndroidManifest.xml` | Launcher activity `A0`; notification listener `A1`; accessibility automation `A2`; location service `A3`. Component identities are permission-sensitive. |
| Backend API | `Reciever.py` | Flask routes for app configuration, notification resolution, order submission, location, geocode, logs, parser review, and runtime state. |
| B-machine service bundle | `b_machine_services.py` | Starts the local Receiver API, map viewer, dispatch backend, and B-machine watchdog where enabled. |
| A-machine watchdog | `watch_dog.py` | Guards the production Receiver and its production runtime dependencies. |
| B-machine watchdog | `watchdog_agent.py` | Target responsibility: B-machine local network diagnostics, automatic network recovery, and outbound Telegram alerts. It must not manage Logic Engine or receive remote control / heartbeat input. |

Main dependency direction is `Android transport/UI → backend application and
parser/rules → cache/database/infrastructure`. The composition roots register
and route; product logic belongs in their respective modules.

## Runtime boundaries and external dependencies

- **A-machine** is production (`api.rtx-helper.uk`); it owns live driver
  availability, production database and token state.
- **B-machine** is development, replay, diagnostics, parser/rules work,
  maintenance, and development tunnel operation (`dev-api.rtx-helper.uk`).
- The A/B boundary, package contents, parser-case import path, and deployment
  hazards are in [docs/MACHINE_OPERATIONS_BOUNDARY.md](docs/MACHINE_OPERATIONS_BOUNDARY.md).
- Location resolution is cache-first: phone/local cache → backend cache →
  local station/district/POI/street data → Google fallback. See
  [docs/GEO_ETA_ARCHITECTURE.md](docs/GEO_ETA_ARCHITECTURE.md).
- LINE is the notification and automation provider; Telegram is used for
  onboarding/reporting. A status notification never grants an agent permission
  to make a change.
- Secrets, tokens, precise locations, production databases, Cloudflare
  credentials, and runtime exports are never versioned.

## Stable change safeguards

- Do not restore group or dispatcher whitelists as the primary order-admission
  gate.
- Do not change mention automation while addressing parser or UI work unless
  that work explicitly targets automation.
- Preserve regression evidence for explicit labels, natural-language routes,
  integrated/multi-stop orders, truncated notifications, reservation times,
  filter boundaries, and assignment correlation.
- `A0` through `A3` must not be renamed during ordinary refactors; see
  [docs/ANDROID_COMPONENT_MAPPING.md](docs/ANDROID_COMPONENT_MAPPING.md).
- Generated reports, raw pulls, databases, build outputs, and model artifacts
  are local unless deliberately promoted under
  [docs/REPORT_RETENTION_POLICY.md](docs/REPORT_RETENTION_POLICY.md).

## Navigation

1. Read [AGENTS.md](AGENTS.md), then [Workflow.md](Workflow.md), then
   [doc/RequirementChangeLog.md](doc/RequirementChangeLog.md). Read this map
   only when the conditional criteria in Workflow section 0.1 apply.
2. Read [docs/RTX_HELPER_ENGINEER_ONBOARDING.md](docs/RTX_HELPER_ENGINEER_ONBOARDING.md)
   for end-to-end product and operations orientation.
3. Use [docs/PROJECT_MANAGEMENT.md](docs/PROJECT_MANAGEMENT.md) for historical
   status and product-priority context, not as an implementation task system.
4. Use [docs/COMMON_COMMANDS.md](docs/COMMON_COMMANDS.md) only as a command
   reference; a command does not itself authorize execution.
5. `docs/archive/` and `docs/claude_audit_*` are retained historical evidence,
   not current workflow or product-policy sources.
