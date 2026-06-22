# Robotaxi Database Ingestion 架構補充

## 核心原則

Database in 的目標不是只把資料寫進 SQLite，而是把真實營運事件保存成可回放、可驗證、可修正的資料資產。

本文件受 `docs/FIRST_PRINCIPLES.md` 約束：

```text
先保存原始事實
再產生解析欄位
所有衍生欄位都必須可追溯
不確定資料不得偽裝成高信心結果
```

## 現有進庫流

目前主要有四種資料進入 A 機：

```text
Android TrackingService
  -> /update_location
  -> location_logs

Android OrderNotificationService
  -> /submit_order
  -> captured_orders

Android 報修 / 系統 log
  -> /log 或 /submit_failed_order
  -> system_logs

後台管理
  -> /add_filter / add_landmark / dynamic tags
  -> unicode_filters / landmarks_index / dynamic_tags
```

目前已能支撐基本收單、軌跡、報修與影子監控，但還缺少產品級資料層需要的證據鏈。

## P0 必補資料層

### 1. 身份與版本

只靠 `auth_code` 不足以支撐多人測試與車隊產品化。

建議所有進庫事件逐步補上：

```text
user_id
device_uid
vehicle_id
driver_id
app_version
schema_version
client_platform
```

用途：

- 分辨哪台手機或哪位司機產生資料。
- 回查某個 APP 版本是否造成 parser 或上傳異常。
- 支援未來 token 綁定手機 UID。

### 2. 原始通知證據

`captured_orders` 不應只保存解析後的上車/下車文字。必須保留原始 LINE 通知內容與解析證據。

建議資料表：

```text
order_notification_events
- id
- order_id
- auth_code
- user_id
- device_uid
- group_name
- dispatcher
- raw_notification_text
- notification_received_at
- grid_added_at
- parser_version
- matched_rules
- parse_confidence
- failure_reason
- is_success
- app_version
- created_at
```

用途：

- 解析錯誤可回放。
- LINE 通知截斷可被驗證。
- parser 規則變更可重新跑歷史資料。

### 3. 事件時間鏈

單一 `timestamp` 無法拆解延遲來源。

建議每個訂單或事件保存：

```text
client_event_at
notification_received_at
grid_added_at
clicked_at
line_opened_at
pasted_at
sent_at
server_received_at
db_inserted_at
```

用途：

- 區分 LINE 通知延遲、APP 解析延遲、網路延遲與 DB 寫入延遲。
- 建立端到端監控。
- 支援自動化搶單流程優化。

### 4. Android 離線 Outbox

外出測試時，網路中斷不應造成資料永久遺失。

建議手機端建立本地待上傳隊列：

```text
pending_upload_events
- local_id
- event_type
- payload_json
- created_at
- first_attempt_at
- last_attempt_at
- retry_count
- last_error
- next_retry_at
- upload_status
```

用途：

- A 機或 Tailscale 斷線時保留訂單、報修與軌跡。
- 網路恢復後重送。
- 避免資料洞被誤認為營運現象。

## P1 資產化資料層

### 1. 地理別名與座標 cache

目前 `address_cache` 與 `landmarks_index` 偏薄，未來應整合成可審核的地理資產。

詳見 `docs/GEO_ETA_ARCHITECTURE.md`。

建議資料表：

```text
place_aliases
- id
- raw_name
- normalized_name
- formatted_address
- lat
- lng
- provider
- place_id
- confidence
- candidate_count
- verified_by_user
- hit_count
- last_seen_at
- notes
```

### 2. 路線時間樣本

ETA 是即時決策；歷史 Routes API 結果則是時間潮汐資料來源。

詳見 `docs/GEO_ETA_ARCHITECTURE.md` 的 `route_time_samples`。

### 3. 上下車 OD 關聯

上下車點之間的關聯是調度車隊的重要參數，不應只存在單筆訂單裡。

詳見 `docs/OD_FLOW_ARCHITECTURE.md`。

核心資料流：

```text
captured_orders
  -> geocode / zone / cluster
  -> order_od_samples
  -> od_flow_edges
  -> dispatch features
```

## 進庫防錯原則

```text
原始資料永遠先保存
解析結果不可覆蓋原始文字
低信心座標不得寫入高信心 cache
不完整通知不得直接餵入 OD 聚合
所有人工修正都要保留修正來源與時間
```

## Migration 原則

週日前測試階段不應直接大改 `Reciever.py schema`。

建議分三步：

```text
1. 文件定義 schema 與資料責任邊界
2. 新增旁路表，不破壞既有 location_logs / captured_orders
3. 回放歷史資料補入新表，確認查詢與報表穩定後再接 live write
```

