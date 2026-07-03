# Robotaxi AI Learning Loop / Model Evaluation

Updated: 2026-06-24

This page explains how Robotaxi uses AI as part of a real production feedback loop. The model is not a standalone chatbot and does not directly control dispatch decisions. It is used to classify noisy message evidence, identify parser failure patterns, support reconstruction, and reduce manual review over time.

## 1. Problem

Taxi dispatch messages are not clean structured data. They contain mixed order text, driver replies, dispatcher mentions, chat noise, car cards, cancellations, reposts, truncated notifications, and follow-up corrections.

The AI problem is:

```text
Noisy real-time group messages
-> classify message intent
-> connect message evidence to an order state
-> identify uncertain cases
-> learn from human correction
```

The business goal is not only higher model accuracy. The goal is fewer wrong removals, fewer missed assigned orders, faster driver decisions, and a cleaner long-term dataset.

## 2. Learning Loop

```mermaid
flowchart LR
    Raw["Observed messages<br/>orders, bids, dispatch mentions, reports"] --> Runtime["Rule/runtime engine<br/>parser, state machine, audit trail"]
    Raw --> Model["ML model<br/>message and report classifier"]

    Runtime --> Compare["Runtime vs model comparison"]
    Model --> Compare

    Compare --> AutoAccept["High-confidence agreement<br/>accepted as training signal"]
    Compare --> Review["Disagreement / low confidence<br/>human review queue"]

    Review --> Correction["Human correction<br/>label, reason, expected behavior"]
    Correction --> Dataset["Training dataset<br/>clean labels and edge cases"]
    AutoAccept --> Dataset

    Dataset --> Train["Train / validate model"]
    Train --> Eval["Replay and evaluation"]
    Eval --> Deploy["Promote deterministic rule<br/>or model suggestion only"]
    Deploy --> Runtime
```

## 3. Data Sources

| Source | What it provides | AI use |
| --- | --- | --- |
| Order notifications | Pickup, dropoff, time, remarks, group, sender | Order candidate classification and reconstruction. |
| Driver replies | `@dispatcher + ETA / route keyword / ready` | Claim evidence classification. |
| Dispatcher mentions | `@driver`, assignment, cancellation, reminders | Assignment evidence classification. |
| Runtime audits | Why the state machine accepted, rejected, expired, or held a case | Weak labels and failure categories. |
| Manual reports | User-reported parser, grid, ETA, and assignment failures | High-value supervised correction samples. |
| Foreground observations | Visible LINE messages when notifications are truncated | Context reconstruction and truncation repair. |
| Location / trajectory data | GPS, heading, speed, route repair output | Future trip inference and OD quality validation. |

## 4. Model Responsibilities

The model is allowed to suggest:

| Task | Output example |
| --- | --- |
| Message classification | order, driver claim, dispatch assignment, cancellation, chat noise, car card. |
| Report reconstruction | likely original order structure from truncated or fragmented text. |
| Failure triage | parser failure, notification truncation, context missing, ambiguous dispatch. |
| Candidate ranking | which pending claim or order is most likely related to a dispatch mention. |

The model is not allowed to directly:

| Restricted action | Reason |
| --- | --- |
| Assign an order to a driver | Wrong assignment has high product cost. |
| Remove an order without runtime evidence | False removal hides usable orders. |
| Override explicit cancellation or manual hold rules | Rule safety boundary must stay deterministic. |
| Learn directly from unverified production data as truth | Production logs contain noise and biased weak labels. |

## 5. Evaluation Strategy

Robotaxi evaluates the model against replayable historical data, not only static test samples.

| Metric | Purpose |
| --- | --- |
| Message classification accuracy | Measures whether the model understands message type. |
| Runtime/model agreement rate | Measures how often model suggestions align with current deterministic logic. |
| False assignment rate | Highest-risk metric; must remain near zero before promotion. |
| Missed assignment rate | Measures how many real assigned orders were not removed from the grid. |
| Ambiguous-case reduction | Measures whether model/rule improvements reduce manual review volume. |
| Manual correction yield | Measures how often reviewed cases become reusable rules or training samples. |
| Replay stability | Same historical window should produce stable state transitions after a fix. |

For production promotion, the important threshold is not general accuracy alone. A model with acceptable accuracy can still be unsafe if its false assignment rate is high.

## 6. Promotion Rules

```mermaid
flowchart TB
    Case["New failure or uncertain case"] --> Replay["Replay historical logs"]
    Replay --> Rule["Can deterministic rule solve it safely?"]
    Rule -->|Yes| AddRule["Add rule / parser / state-machine fix"]
    Rule -->|No| ModelHint["Use model as suggestion only"]

    AddRule --> Test["Unit tests + replay tests"]
    ModelHint --> Review["Human review queue"]
    Review --> Dataset["Add correction sample"]
    Dataset --> Train["Retrain model"]
    Train --> Eval["Evaluate false positive / false negative impact"]

    Test --> Promote["Promote to production backend"]
    Eval -->|Safe and stable| Suggest["Enable as assisted evidence"]
    Eval -->|Unsafe| Hold["Keep B-machine only"]
```

Promotion priority:

1. Deterministic rule if the pattern is clear and repeatable.
2. Model suggestion if the pattern is fuzzy but useful.
3. Human review if both rule and model cannot verify the case.

## 7. Current Engineering Boundary

```text
B-machine:
  replay, diagnostics, correction queue, model training, experimental matching

A-machine:
  stable production backend, deterministic runtime logic, driver-facing behavior

Android app:
  displays filtered orders, uploads evidence, performs guarded automation
```

This separation prevents unstable learning code from affecting active drivers. New model behavior must first prove itself on replay windows and manual corrections before it can affect production logic.

## 8. Interview Summary

Robotaxi uses AI as part of an evidence-driven event understanding system:

```text
real-world noisy messages
-> deterministic parser/runtime state machine
-> ML suggestion
-> replay comparison
-> human correction
-> cleaner dataset
-> safer deterministic rules or assisted model output
```

The core AI engineering work is not just training a classifier. It is building the data loop, defining safe labels, separating weak labels from verified truth, measuring false-positive cost, and deciding when a model is allowed to influence production behavior.
