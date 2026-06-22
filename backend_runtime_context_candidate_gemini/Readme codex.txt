請不要新增功能。

請只做 Boundary Audit。

目前已知問題：

1. REFRESH_ACTIVE_POOL 不得清空 activeOrders
2. Dispatch Notice 不得直接 MarkDispatched
3. Duplicate Merge 條件不完整
4. DRIVER_REPORT 判定過度積極

目標：

將 EventSourcingEngine 降級成 Coordinator。

不要新增任何 Rule。
不要新增任何 Hold。
不要新增任何 Dispatch Logic。

Codex 修正狀態 2026-06-06：

1. REFRESH_ACTIVE_POOL 只記錄 lastRefreshAtMs，不再清空 activeOrders。
2. Dispatch Notice 只產生 NeedsReview 稽核紀錄，不再直接 MarkDispatched。
3. Duplicate Merge 只允許完整單吸收 60 秒內同上車的 pickup-only 殘片；合併時保留原訂單狀態。
4. DRIVER_REPORT 不再用「上車 / 目地 / @dispatcher」這類會誤傷正常訂單的條件判定。
5. StateMachine 對 MarkDispatched / RemoveOrder 增加低信心保護，低於門檻只記錄 NEEDS_REVIEW，不移除訂單。
6. EventStore / Replay 皆改用 receivedAtMs + ingestSequence + eventId 排序，避免同時間事件重播順序不穩。
