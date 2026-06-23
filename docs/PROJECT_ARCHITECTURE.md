# Robotaxi Project Architecture

Updated: 2026-06-23

This document describes the current Robotaxi architecture as a maintainable project map. It is intended for future Codex sessions, external reviewers, and handoff to engineers.

## 1. System Overview

```mermaid
flowchart LR
    LINE["LINE groups<br/>orders, bids, dispatch mentions"] --> Android["Android Driver App<br/>Notification, Accessibility, Location, UI"]
    Driver["Driver"] --> Android

    Android -->|"auth, orders, logs, evidence, location"| Backend["Reciever.py<br/>Flask API / auth / runtime bridge"]
    Backend --> DB["robotaxi_monitor.db<br/>SQLite operational DB"]
    Backend --> Maps["Google Maps API<br/>geocode / ETA / distance"]
    Backend --> Telegram["Telegram Bot<br/>onboarding / reports / owner forward"]
    Backend --> Runtime["backend_runtime_context<br/>runtime order state engine"]

    Runtime --> RuntimeTables["runtime_* tables<br/>events / order states / claim evidence / audits / trip sessions"]
    DB --> ReadMap["Reciever_Read.py<br/>track map / OD / repaired routes"]
    DB --> ML["B-machine ML and diagnostics<br/>replay / correction / report reconstruction"]
    RuntimeTables --> Backend
    Backend -->|"runtime/order_states"| Android

    Android --> Grid["Order Grid<br/>All / Homecoming / Nearby / Fat Orders"]
```

## 2. Runtime Data Flow

```mermaid
sequenceDiagram
    participant Line as LINE
    participant App as Android App
    participant API as Reciever.py
    participant DB as SQLite
    participant RTC as RuntimeContextService
    participant UI as Order Grid

    Line->>App: notification / foreground visible message
    App->>App: parse candidate, noise filter, whitelist, risk flags
    App->>API: /submit_order, /log, /update_location
    API->>DB: system_logs, captured_orders, location_logs
    API->>RTC: forward structured evidence
    RTC->>RTC: event_parser + event_store + state_machine
    RTC->>DB: runtime_events, runtime_order_states, runtime_claim_evidence, runtime_audit_entries
    App->>API: /runtime/order_states
    API->>UI: scoped active / expired / assigned order states
```

## 3. Android App Architecture

```mermaid
flowchart TB
    subgraph Android["Android App"]
        Main["MainActivity.kt<br/>UI, mode switching, settings"]
        Repo["OrderRepository.kt<br/>state store, API client, auth cache"]
        Notif["OrderNotificationService.kt<br/>LINE notification ingestion"]
        Access["OrderAccessibilityService.kt<br/>LINE mention and send automation"]
        Track["TrackingService.kt<br/>GPS, sensor, movement upload"]
        Parser["OrderParser.kt<br/>order extraction and split handling"]
        Policy["Policy files<br/>noise, mention, identity, automation risk"]
        Home["HomecomingDistrictMatcher.kt<br/>homecoming filter"]
    end

    Notif --> Policy
    Policy --> Parser
    Parser --> Repo
    Main <--> Repo
    Repo --> Access
    Track --> Repo
    Home --> Repo
```

Key Android responsibilities:

| Area | Main files | Responsibility |
| --- | --- | --- |
| UI and modes | `MainActivity.kt`, `ui/` | Display orders, settings, premium filters, homecoming/nearby/fat-order modes. |
| Notification ingestion | `OrderNotificationService.kt`, `NotificationTextSelector.kt` | Capture LINE notifications and select usable text. |
| Parser and risk policy | `OrderParser.kt`, `OrderAutomationPolicy.kt`, `NotificationNoisePolicy.kt` | Extract pickup/dropoff/time/order type and block risky automation cases. |
| Identity and mention | `NotificationIdentityResolver.kt`, `NotificationMentionPolicy.kt` | Resolve monitored groups, dispatchers, user tag mention evidence. |
| Automation | `OrderAccessibilityService.kt` | Jump to LINE, force scroll to bottom, mention dispatcher, send ETA/bid text, hold on risky input. |
| Location | `TrackingService.kt` | Upload location and motion data for route repair, OD, and future behavior analysis. |
| Runtime UI consumption | `OrderRepository.kt` | Poll backend runtime order states and remove assigned/expired/unavailable orders from grid. |

## 4. Backend API Architecture

```mermaid
flowchart TB
    Rec["Reciever.py"]

    subgraph Auth["Auth and device binding"]
        Token["client_tokens"]
        Device["client_devices"]
        Config["/client_config"]
    end

    subgraph Intake["Data intake"]
        Log["/log<br/>system evidence"]
        Order["/submit_order<br/>captured order"]
        Failed["/submit_failed_order<br/>manual repair"]
        Loc["/update_location<br/>GPS / sensor"]
    end

    subgraph Runtime["Runtime classification"]
        Rsvc["RuntimeContextService"]
        Events["runtime_events"]
        States["runtime_order_states"]
        Claims["runtime_claim_evidence"]
        Audits["runtime_audit_entries"]
    end

    subgraph Support["Support APIs"]
        Geo["/api/geocode<br/>/api/cache_geocode"]
        Logs["/get_logs<br/>/get_batch_data"]
        Rstates["/runtime/order_states<br/>/runtime/active_orders"]
    end

    Rec --> Auth
    Rec --> Intake
    Rec --> Runtime
    Rec --> Support
    Intake --> Rsvc
    Rsvc --> Events
    Rsvc --> States
    Rsvc --> Claims
    Rsvc --> Audits
```

Current API boundary:

| Endpoint group | Purpose | Access boundary |
| --- | --- | --- |
| `/client_config`, `/register_device` | Token/device binding and runtime permission refresh. | Client binding required. |
| `/submit_order`, `/submit_failed_order`, `/log`, `/update_location` | App data upload. | Token/device scoped. |
| `/runtime/order_states` | Driver-facing runtime order state list. | Client scoped by auth code. |
| `/runtime/active_orders` | Admin/developer active order inspection. | Developer/admin only. |
| `/get_logs`, `/get_batch_data`, `/get_demand_data` | Operational inspection and B-machine analysis. | Developer or B-machine. |
| `/api/geocode`, `/api/cache_geocode` | Geocode and address cache. | Client binding for geocode, controlled write for cache. |

## 5. Runtime Context Engine

```mermaid
flowchart LR
    Raw["system log / app evidence"] --> Parser["event_parser.py<br/>message_parser.py"]
    Parser --> Store["event_store.py"]
    Store --> Resolver["context_resolver.py"]
    Resolver --> State["state_machine.py"]
    State --> Models["models.py<br/>OrderLifecycleState, events"]
    State --> Out["runtime_order_states<br/>runtime_claim_evidence<br/>runtime_audit_entries"]

    Store --> Norm["normalization.py<br/>fingerprint, text keys"]
    Norm --> Resolver
```

Runtime state responsibility:

| State / evidence | Meaning |
| --- | --- |
| `ACTIVE` | Order is currently usable in active pool. |
| `CLAIM_ATTEMPTED` | User/app has attempted to claim or reply. |
| `ASSIGNED_OR_UNAVAILABLE` | Dispatch mention or dynamic evidence indicates order is no longer available. |
| `DISAPPEARED` / `EXPIRED` | Order should be removed due to pool disappearance or TTL. |
| `NEEDS_REVIEW` / `RISK_REVIEW` | Evidence exists but cannot be safely automated or resolved. |
| `runtime_claim_evidence` | Pending/consumed claim reply evidence used to correlate dispatch mention. |
| `runtime_audit_entries` | Reason trail for every state transition or unresolved classification. |

Runtime design rule:

```text
Parser extracts order facts.
Runtime correlates order, claim, and dispatch evidence.
ML can suggest labels or reconstruction hints, but does not directly assign orders.
```

## 6. ML, Replay, And Diagnostics

```mermaid
flowchart TB
    DB["robotaxi_monitor.db"] --> Replay["replay_runtime_from_system_logs.py<br/>replay_runtime_from_runtime_events.py"]
    DB --> Diagnose["diagnose_* scripts<br/>dispatch matching / evidence gap / trajectory"]
    DB --> Reports["manual report extractors<br/>report reconstruction"]
    Reports --> Dataset["training_data / robotaxi_ml<br/>ignored from git"]
    Dataset --> Train["train_robotaxi_ml_baseline.py"]
    Train --> Model["models / local model artifacts<br/>ignored from git"]
    Model --> Predict["predict_robotaxi_ml_baseline.py"]
    Predict --> Review["human correction queue"]
    Review --> Dataset
```

ML scope:

| Component | Current use |
| --- | --- |
| Report reconstruction | Rebuild truncated or fragmented manual reports and identify parser failure classes. |
| Message classification | Compare model suggestion against rule/runtime labels. |
| Human correction loop | Cases both rule and model cannot verify are sent to manual review. |
| Deployment boundary | Keep learning and correction on B-machine until stable, then port deterministic rules or model artifact carefully. |

## 7. Map And Trajectory Architecture

```mermaid
flowchart LR
    AppLoc["Android TrackingService<br/>GPS / speed / heading / sensor"] --> BackendLoc["Reciever.py /update_location"]
    BackendLoc --> LocDB["location_logs"]
    Orders["captured_orders<br/>pickup/dropoff coordinates"] --> Read["Reciever_Read.py"]
    LocDB --> Repair["rebuild_clean_location_tracks.py<br/>trajectory repair / smoothing"]
    Repair --> Clean["cleaned track output"]
    Clean --> Read
    Read --> Browser["Map UI<br/>date range, user selector, route, OD, heat"]
```

Trajectory display rules:

| Layer | Purpose |
| --- | --- |
| Raw GPS overlay | Debug raw noisy points only. It should be optional because it can clutter the map. |
| Repaired route | Cleaned route for route reading and behavior analysis. |
| OD order links | Pickup/dropoff relationship; selected order should use stronger visual emphasis. |
| Heat layer | Density overview, not a precise route. |

## 8. Deployment Topology

```mermaid
flowchart TB
    subgraph B["B-machine development"]
        BRepo["MyApplication repo<br/>source, tests, ML, debug APK"]
        BBackend["Reciever.py dev backend"]
        BTunnel["Cloudflare Tunnel<br/>dev-api.rtx-helper.uk"]
    end

    subgraph A["A-machine production"]
        AFolder["C:\\Users\\asus\\Desktop\\robotaxi<br/>production backend folder"]
        ABackend["Reciever.py production backend"]
        Watch["watch_dog.py<br/>start_robotaxi_watchdog.cmd<br/>keep_awake / cloudflared guard"]
        ATunnel["Cloudflare Tunnel<br/>api.rtx-helper.uk"]
    end

    subgraph AndroidBuilds["Android builds"]
        Debug["Debug APK<br/>test package / B-machine endpoint"]
        Release["Release R8 APK/AAB<br/>driver package / A-machine endpoint"]
    end

    BRepo --> Debug
    BRepo --> Release
    Debug --> BBackend
    Release --> ABackend
    BBackend --> BTunnel
    ABackend --> Watch
    Watch --> ATunnel
```

Deployment rules:

| Target | Rule |
| --- | --- |
| B-machine | Development, TEST999 experiments, replay, ML learning, unstable runtime changes. |
| A-machine | Driver-facing production, stable backend, watchdog-managed Reciever/cloudflared. |
| Debug APK | Goes to `APP/Debug` or test folder, can use dev endpoint. |
| Release/R8 APK/AAB | Goes to Release/R8 folder, uses production endpoint. |
| A-machine overwrite | Copy only required source/runtime files, not B-machine training data or debug artifacts. |

## 9. Main File Map

| Path | Layer | Responsibility |
| --- | --- | --- |
| `app/src/main/java/com/example/myapplication/` | Android | Driver app, notification, automation, UI, tracking. |
| `Reciever.py` | Backend | Main Flask API, auth, DB writes, runtime bridge, geocode/cache. |
| `backend_runtime_context/` | Runtime | Order pool, claim/dispatch correlation, state machine, audit trail. |
| `Reciever_Read.py` | Map viewer | Local web viewer for trajectory, OD, repaired route, heat layers. |
| `telegram_onboarding_bot.py` | Onboarding | Token management, onboarding/report forwarding. |
| `watch_dog.py`, `start_robotaxi_watchdog.cmd`, `watchdog_agent.py` | Operations | Keep Reciever/cloudflared/keep-awake alive and observable. |
| `robotaxi_ml/`, `build_robotaxi_ml_dataset.py`, `train_robotaxi_ml_baseline.py` | ML | Local learning and classifier experiments. |
| `diagnose_*.py`, `inspect_*.py`, `replay_*.py` | Diagnostics | Replay production logs, inspect dispatch failures, validate runtime fixes. |
| `docs/` | Documentation | Project commands, architecture, PM notes. |

## 10. Git Boundary

Keep source and maintainable docs in Git. Keep runtime/private/generated artifacts out of Git.

Tracked:

```text
Android source
backend source
runtime context source
diagnostic scripts
docs
tests
configuration examples
```

Ignored:

```text
robotaxi_monitor.db and SQLite WAL/SHM
logs
runtime_exports
training_data
models and ML weights
APK/AAB outputs
keystore files
.env and production credentials
raw report exports
```

## 11. Current Engineering Boundary

```text
Stable production path:
Android release APK -> A-machine Reciever -> runtime order states -> driver grid

Active development path:
B-machine debug APK -> B-machine Reciever -> replay/diagnostics/ML -> deterministic fixes -> production port
```

The highest-risk areas remain:

1. Claim/dispatch correlation accuracy.
2. Duplicate/repost/integrated order splitting.
3. Foreground evidence and truncated notification reconstruction.
4. Location trajectory cleaning and route repair.
5. Production backend stability while users are active.

