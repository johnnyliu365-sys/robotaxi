# Robotaxi ML Learning - B Machine Only

Status: B-machine offline learning only.

This pipeline must not be copied to A-machine production until the model has
been reviewed with replay data and manual corrections.

## Boundary

The model is evidence-suggestion only.

Allowed:

- classify message type
- identify disagreement samples for owner review
- learn from human corrections
- support parser/runtime audit

Not allowed:

- directly assign a driver
- directly remove a grid order
- override `backend_runtime_context` state-machine decisions
- change A-machine production behavior without explicit migration

## Files

- `robotaxi_ml/schema.py`: labels and weak-label rules
- `robotaxi_ml/dataset.py`: build dataset from local SQLite logs
- `robotaxi_ml/correction.py`: append human correction examples
- `robotaxi_ml/torch_baseline.py`: local PyTorch hashed-text baseline
- `build_robotaxi_ml_dataset.py`: root wrapper
- `add_robotaxi_ml_correction.py`: root wrapper
- `train_robotaxi_ml_baseline.py`: root wrapper
- `predict_robotaxi_ml_baseline.py`: root wrapper
- `compare_robotaxi_ml_baseline.py`: root wrapper

## Current B-Machine Baseline

Dataset range used:

```text
UTC 2026-06-14 16:00:00 <= t < 2026-06-15 15:59:59
```

After semantic deduplication:

```text
source_rows: 5611
dataset_rows: 2134
```

Training result:

```text
rows_total_labeled: 2134
best_dev_accuracy: 0.9644670050761421
test_accuracy: 0.9528301886792453
```

Model/runtime weak-label comparison:

```text
rows: 2134
matched: 2090
disagreement_count: 44
match_rate: 0.979381443298969
```

These numbers are not production accuracy. They measure agreement against weak
runtime labels plus any human corrections.

## Commands

Use B-machine Python:

```cmd
C:\Users\GameBoy\AppData\Local\Programs\Python\Python311\python.exe
```

Build dataset:

```cmd
C:\Users\GameBoy\AppData\Local\Programs\Python\Python311\python.exe build_robotaxi_ml_dataset.py --db robotaxi_monitor.db --since "2026-06-14 16:00:00" --until "2026-06-15 15:59:59" --out data\robotaxi_ml\message_event_dataset.jsonl --summary-json runtime_exports_from_a\robotaxi_ml_dataset_summary.json --include-unlabeled
```

Add correction:

```cmd
C:\Users\GameBoy\AppData\Local\Programs\Python\Python311\python.exe add_robotaxi_ml_correction.py --tag DISPATCH_MENTION_EVIDENCE --label CHAT_NOISE --text "Eric Chen : @BB 下9.9/250 謝派" --notes "客下車資回報，不是派單"
```

Retrain:

```cmd
C:\Users\GameBoy\AppData\Local\Programs\Python\Python311\python.exe train_robotaxi_ml_baseline.py --dataset data\robotaxi_ml\message_event_dataset.jsonl --output-dir models\robotaxi_message_event_classifier_v0 --epochs 12
```

Compare without Markdown:

```cmd
C:\Users\GameBoy\AppData\Local\Programs\Python\Python311\python.exe compare_robotaxi_ml_baseline.py --dataset data\robotaxi_ml\message_event_dataset.jsonl --model models\robotaxi_message_event_classifier_v0\torch_baseline.pt --out-json runtime_exports_from_a\robotaxi_ml_compare.json --out-csv runtime_exports_from_a\robotaxi_ml_compare.csv --out-html runtime_exports_from_a\robotaxi_ml_compare.html
```

Build assignment review queue without Markdown:

```cmd
C:\Users\GameBoy\AppData\Local\Programs\Python\Python311\python.exe build_assignment_review_queue.py --input-json runtime_exports_from_a\assignment_success_20260614_v2.json --out-json runtime_exports_from_a\assignment_review_queue.json --out-csv runtime_exports_from_a\assignment_review_queue.csv --out-html runtime_exports_from_a\assignment_review_queue.html
```

Predict one message:

```cmd
C:\Users\GameBoy\AppData\Local\Programs\Python\Python311\python.exe predict_robotaxi_ml_baseline.py --model models\robotaxi_message_event_classifier_v0\torch_baseline.pt --text "@派單 忠孝淡水10"
```

## Review Loop

1. Build dataset from copied B-machine DB.
2. Train model.
3. Open `runtime_exports_from_a\robotaxi_ml_compare.html` or `runtime_exports_from_a\robotaxi_ml_compare.csv`.
4. Correct disagreements using `add_robotaxi_ml_correction.py`.
5. Rebuild dataset.
6. Retrain.
7. Replay against historical logs.
8. Only after stable results, discuss migration into runtime as suggestion-only.
