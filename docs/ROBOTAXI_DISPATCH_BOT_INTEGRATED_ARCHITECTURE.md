# Robotaxi + Dispatch Bot Integrated Architecture

Updated: 2026-07-02

Purpose: describe Robotaxi and Dispatch Bot as one integrated commercial system. This document is written for business discussion, partner explanation, and high-level architecture review. It intentionally avoids exposing concrete API paths, credentials, and operational security details.

## 1. System Positioning

Robotaxi and Dispatch Bot together form an integrated mobility dispatch intelligence system.

The system is not only a driver-side app and not only a dispatch bot. It connects three sides of the same operational problem:

| Side | Product role | Business value |
| --- | --- | --- |
| Driver side | Helps drivers find reachable, high-value, or strategically useful orders faster. | Faster decisions, fewer missed opportunities, safer assisted replies. |
| Fleet / dispatcher side | Helps operators organize demand, bids, assignments, cancellations, and completion status. | Lower coordination cost, fewer missed orders, clearer dispatch state. |
| Backend intelligence layer | Accumulates order, dispatch, bid, location, correction, and outcome data. | Long-term decision data asset for forecasting, optimization, and model learning. |

Core positioning:

```text
Real-time demand
-> driver and dispatcher coordination
-> structured dispatch lifecycle
-> accumulated decision data
-> better matching, prediction, and operations
```

## 2. Complete System Architecture

```mermaid
flowchart TB
    subgraph Field["Field Data Sources"]
        LineGroups["LINE groups<br/>orders, bids, dispatch mentions, cancellations"]
        DriverPhone["Driver phone<br/>location, app actions, manual reports"]
        DispatcherOps["Dispatcher / fleet operator<br/>assignment, follow-up, status decisions"]
        CustomerDemand["Customer demand<br/>airport rides, city rides, scheduled rides, special requests"]
    end

    subgraph DriverSystem["Robotaxi Driver System"]
        DriverApp["Driver Assistant App<br/>order grid, nearby, fat order, homecoming, claim assistant"]
        NotificationIngest["Notification / foreground observation<br/>order and evidence intake"]
        GuidedAutomation["Guarded LINE automation<br/>mention, ETA text, hold-risk cases"]
        LocationTelemetry["Location telemetry<br/>GPS, speed, heading, route samples"]
    end

    subgraph DispatchSystem["Dispatch Bot System"]
        DispatchBot["Dispatch Bot<br/>group intake, tenant rules, operator workflow"]
        ShadowJudge["Shadow Judge / runtime judge<br/>message classification and state reconstruction"]
        FleetBoard["Fleet dispatch board<br/>order pool, assignment candidates, status audit"]
        TenantRules["Tenant / group rule profile<br/>dispatcher authority, group policy, matching rules"]
    end

    subgraph Backend["Backend Intelligence Layer"]
        AuthScope["Token, device, tenant scope<br/>role and feature control"]
        OrderDecision["Order decision engine<br/>parser + model-first extraction + risk policy"]
        RuntimeContext["Runtime context engine<br/>order pool, claim evidence, dispatch correlation"]
        GeoETA["Geo / ETA / cache layer<br/>coordinates, distance, travel time, local cache"]
        DataStore["Operational data store<br/>orders, logs, runtime states, claims, trips, reports"]
        LearningLoop["Learning and correction loop<br/>manual reports, replay, model evaluation"]
    end

    subgraph DataAssets["Accumulated Decision Data Assets"]
        DemandAsset["Demand dataset<br/>pickup, dropoff, time, route, fare hints"]
        BidAsset["Driver bid dataset<br/>ETA, location keyword, ready/not-ready behavior"]
        DispatchAsset["Dispatch decision dataset<br/>who assigned whom, when, why, confidence"]
        MovementAsset["Movement / trajectory dataset<br/>driver routes, dwell, trip inference"]
        OutcomeAsset["Outcome dataset<br/>assigned, cancelled, expired, disappeared, completed"]
        CorrectionAsset["Correction dataset<br/>manual repair, parser/model disagreement, verified truth"]
    end

    CustomerDemand --> LineGroups
    LineGroups --> NotificationIngest
    LineGroups --> DispatchBot
    DispatcherOps --> DispatchBot
    DriverPhone --> DriverApp

    DriverApp --> NotificationIngest
    DriverApp --> GuidedAutomation
    DriverApp --> LocationTelemetry

    NotificationIngest --> AuthScope
    GuidedAutomation --> AuthScope
    LocationTelemetry --> AuthScope
    DispatchBot --> AuthScope

    AuthScope --> OrderDecision
    OrderDecision --> RuntimeContext
    RuntimeContext --> DataStore
    GeoETA --> OrderDecision
    DataStore --> GeoETA

    DispatchBot --> ShadowJudge
    ShadowJudge --> RuntimeContext
    FleetBoard --> RuntimeContext
    TenantRules --> ShadowJudge
    TenantRules --> RuntimeContext

    DataStore --> LearningLoop
    LearningLoop --> OrderDecision
    LearningLoop --> ShadowJudge

    DataStore --> DemandAsset
    DataStore --> BidAsset
    DataStore --> DispatchAsset
    DataStore --> MovementAsset
    DataStore --> OutcomeAsset
    DataStore --> CorrectionAsset
```

## 3. Business Flow

```mermaid
sequenceDiagram
    participant Demand as Customer / Group Demand
    participant Robotaxi as Robotaxi Driver App
    participant Dispatch as Dispatch Bot / Fleet Side
    participant Backend as Backend Intelligence
    participant Data as Decision Data Asset

    Demand->>Robotaxi: Order appears in driver-facing groups
    Demand->>Dispatch: Order appears in fleet / dispatcher workflow
    Robotaxi->>Backend: Upload order evidence, driver action, location context
    Dispatch->>Backend: Upload order, bid, assignment, cancellation evidence
    Backend->>Backend: Parse, normalize, correlate, score, and update lifecycle
    Backend->>Robotaxi: Active / assigned / expired / high-value / nearby state
    Backend->>Dispatch: Order pool, candidate assignment, audit trail
    Robotaxi->>Backend: Driver bid or claim attempt evidence
    Dispatch->>Backend: Dispatcher assignment / follow-up evidence
    Backend->>Data: Persist demand, bid, assignment, outcome, correction, trajectory
    Data->>Backend: Improve model, rules, matching, and future decision support
```

## 4. Dispatch Lifecycle Model

The main asset is not just raw messages. The valuable asset is the reconstructed lifecycle of each demand.

```mermaid
stateDiagram-v2
    [*] --> Observed: order observed
    Observed --> Active: usable order candidate
    Active --> Updated: repost / merge / correction
    Active --> ClaimPending: driver bid / ETA reply
    ClaimPending --> Assigned: dispatcher confirms driver
    ClaimPending --> Ambiguous: multiple possible orders or drivers
    Active --> Cancelled: cancellation / change / unavailable
    Active --> Expired: TTL / no longer relevant
    Active --> Disappeared: order pool disappearance
    Assigned --> InTrip: route or trip inference
    InTrip --> Completed: final outcome inferred or confirmed
    Ambiguous --> ManualReview: insufficient evidence
    Cancelled --> [*]
    Expired --> [*]
    Disappeared --> [*]
    Completed --> [*]
    ManualReview --> CorrectionData: human correction
    CorrectionData --> Active: learned rule/model improvement
```

## 5. Data Asset Map

```mermaid
flowchart LR
    subgraph Raw["Raw Observations"]
        R1["Order text"]
        R2["Driver replies"]
        R3["Dispatcher mentions"]
        R4["Foreground visible messages"]
        R5["GPS / movement samples"]
        R6["Manual reports"]
    end

    subgraph Structured["Structured Operational Records"]
        S1["Order candidate"]
        S2["Claim evidence"]
        S3["Dispatch evidence"]
        S4["Order lifecycle state"]
        S5["Trip / movement session"]
        S6["Correction label"]
    end

    subgraph Derived["Derived Decision Data"]
        D1["Reachability score"]
        D2["High-value order signal"]
        D3["Homecoming / direction fit"]
        D4["Assignment confidence"]
        D5["Demand hotspot"]
        D6["OD flow"]
        D7["Driver behavior profile"]
        D8["Fleet dispatch efficiency"]
    end

    R1 --> S1
    R2 --> S2
    R3 --> S3
    R4 --> S1
    R4 --> S3
    R5 --> S5
    R6 --> S6

    S1 --> S4
    S2 --> S4
    S3 --> S4
    S5 --> S4
    S6 --> S1
    S6 --> S2
    S6 --> S3

    S1 --> D1
    S1 --> D2
    S1 --> D3
    S2 --> D7
    S3 --> D4
    S4 --> D8
    S5 --> D5
    S5 --> D6
```

## 6. Robotaxi Responsibilities

Robotaxi is the driver-side decision and telemetry system.

| Responsibility | What it does | Data created |
| --- | --- | --- |
| Order observation | Captures driver-visible demand from monitored groups. | Order candidate, group, sender, raw text, parse risk. |
| Driver decision surface | Shows all orders, nearby orders, high-value orders, homecoming orders. | Filter usage, selected orders, decision timing. |
| Guarded claim flow | Assists ETA / route keyword / mention flow while holding risky cases. | Claim attempt, ETA choice, automation result. |
| Location telemetry | Collects movement data for reachability and later trip inference. | GPS, heading, speed, route samples. |
| Manual report loop | Lets users report parser/grid/assignment failures. | Verified correction source and failure taxonomy. |

## 7. Dispatch Bot Responsibilities

Dispatch Bot is the fleet-side order organization and dispatcher collaboration system.

| Responsibility | What it does | Data created |
| --- | --- | --- |
| Customer/order intake | Converts messy customer or group demand into structured drafts. | Order draft, missing fields, confirmation state. |
| Group runtime observation | Watches dispatch groups and reconstructs order/bid/assignment timeline. | Order lifecycle, bid timeline, dispatcher action. |
| Dispatcher workflow | Supports operator review, candidate matching, and assignment audit. | Assignment decision, confidence, reason trail. |
| Tenant rule profiles | Encodes group-specific rules, authority, and message conventions. | Rule profile, tenant boundaries, dispatcher authority. |
| Shadow validation | Compares rule/model decision against live messages before promotion. | Replay result, false positive/negative samples. |

## 8. Backend Intelligence Responsibilities

The backend is the shared decision layer. It should be treated as the most valuable part of the system because it converts noisy operational behavior into reusable decision data.

| Layer | Function | Why it matters commercially |
| --- | --- | --- |
| Identity and scope | Token, device, driver, tenant, group, role. | Enables multi-driver and multi-fleet expansion. |
| Order extraction | Parser plus model-first extraction and safety comparison. | Converts non-structured text into usable demand records. |
| Runtime context | Correlates order, bid, assignment, cancellation, disappearance. | Builds lifecycle truth instead of only raw logs. |
| Geo / ETA / cache | Coordinates, travel time, distance, reachability. | Enables nearby, high-value, and dispatch feasibility scoring. |
| Replay and audit | Re-run historical windows after rule/model changes. | Reduces operational risk before production rollout. |
| Learning loop | Human correction, model evaluation, disagreement review. | Turns daily failures into training data and product improvement. |

## 9. AI / Model Learning Loop

```mermaid
flowchart TB
    Live["Live production evidence"] --> Runtime["Rule/runtime result"]
    Live --> Model["Model extraction / classification"]

    Runtime --> Compare["Compare runtime vs model"]
    Model --> Compare

    Compare --> Agree["Agreement<br/>use as weak positive signal"]
    Compare --> Disagree["Disagreement<br/>review queue"]
    Compare --> Unsafe["High-risk uncertainty<br/>manual hold"]

    Disagree --> Human["Human correction"]
    Unsafe --> Human
    Human --> Corrections["Correction dataset"]
    Agree --> Training["Training candidates"]
    Corrections --> Training

    Training --> Eval["Replay evaluation<br/>missed assignment, false assignment, parser failure"]
    Eval --> PromoteRule["Promote deterministic rule"]
    Eval --> PromoteModel["Promote model suggestion"]
    Eval --> KeepDev["Keep on B-machine only"]

    PromoteRule --> Runtime
    PromoteModel --> Runtime
```

Promotion rule:

```text
Clear repeatable pattern -> deterministic rule.
Fuzzy language pattern -> model suggestion.
High operational risk -> human review until enough evidence exists.
```

## 10. Commercial Value Stack

```mermaid
flowchart TB
    V1["Immediate efficiency<br/>drivers and dispatchers decide faster"]
    V2["Operational control<br/>clear state: active, claimed, assigned, cancelled, expired"]
    V3["Data asset<br/>demand, bid, assignment, route, outcome, correction"]
    V4["Prediction and optimization<br/>hotspots, OD flow, reachability, driver behavior"]
    V5["Platform expansion<br/>multi-fleet, multi-region, multi-service dispatch"]

    V1 --> V2
    V2 --> V3
    V3 --> V4
    V4 --> V5
```

### Value by stakeholder

| Stakeholder | Value |
| --- | --- |
| Driver | Finds better orders faster, reduces screen reading load, improves order timing. |
| Fleet owner | Tracks orders and driver assignment more clearly, lowers coordination friction. |
| Dispatcher | Gets structured order state and candidate evidence instead of relying only on chat memory. |
| Platform operator | Accumulates decision data that can become forecasting and optimization products. |
| Commercial partner | Can adapt the same engine to other field-dispatch businesses. |

## 11. Extension To Other Commercial Scenarios

The reusable pattern is:

```text
messy real-time demand
+ location
+ field worker / vehicle availability
+ assignment decision
+ outcome feedback
= dispatch decision data asset
```

Applicable scenarios:

| Scenario | How the architecture applies |
| --- | --- |
| Parking operations | Match parking demand, patrol staff, incident reports, and space availability. |
| Airport transfer / charter fleets | Consolidate airport orders, assign vehicles, track pickup/dropoff execution. |
| Logistics and delivery | Match delivery demand with driver location and route feasibility. |
| Field repair / maintenance | Convert customer requests into technician dispatch and completion records. |
| Cleaning / security / property services | Assign field workers by location, urgency, and capability. |
| Ride-hailing support tools | Decision assistant for drivers or small fleet operators. |
| City operations analytics | Build OD flow, hotspot, and demand timing datasets from real movement behavior. |

## 12. One-Sentence Summary

Robotaxi plus Dispatch Bot is an integrated dispatch intelligence system that turns real-time demand, driver decisions, dispatcher actions, and movement data into a structured operational workflow and a long-term dispatch decision data asset.

