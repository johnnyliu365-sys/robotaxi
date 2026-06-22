# Robotaxi 營運系統開發備份 (2026/05/06 - v2.6 影子模式升級版)

## 1. 核心組件開發進度

### 1.1 後端數據中心 (Reciever.py v2.6 - FSD Hybrid Edition)
- **深度地理編碼引擎**：整合 5/3 版 TDX (交通部)、Google Maps API 及本地 GeoJSON (車站/行政區) 索引。支援背景異步解析執行緒 `geocoding_worker`。
- **地理解析與 ETA 分流原則**：座標解析視為可累積資料資產，採 `Cache / 手動別名表 -> OSM 本地資料 -> Google Places / Geocoding API`；ETA 視為即時決策訊號，直接使用 Google Routes API 即時路況，不做長期快取。詳見 `docs/GEO_ETA_ARCHITECTURE.md`。
- **12維感測數據採集**：完整接收並儲存 `acc_x/y/z`、`gyro_x/y/z`、`yaw`、`accuracy` 及 `gyro_mag`。
- **自動化 Schema 修復**：具備 `PRAGMA table_info` 檢查機制，啟動時自動補齊 `location_logs` 與 `captured_orders` 的所有缺失欄位（解決 no such column 錯誤）。
- **高性能寫入**：開啟 SQLite `WAL` 模式與 `PRAGMA synchronous=NORMAL`，確保高頻點位寫入不阻塞。
- **GeoJSON 多邊形相容**：修正 `load_location_index` 解析邏輯，支援 Polygon 結構之自動中心點鑽取。

### 1.2 影子監控系統 (Reciever_Read.py v2.0 - Shadow Mode)
- **航向角視覺化 (Yaw Indicator)**：地圖軌跡點位根據 `yaw` 數據顯示旋轉箭頭，精確還原車頭朝向。
- **時速漸層路徑 (Speed Gradient)**：軌跡線根據速度分段變色（綠/黃/紅），直觀呈現行車動態。
- **深度數據浮窗**：滑鼠懸停顯示當時的 12 維感測數據（時速、航向、精度、狀態）。
- **時段回溯功能**：支援 `?start=` 參數進行特定事故時段的影子重現。

### 1.3 FSD 邏輯引擎 (logic_engine.py v5.8)
- **特徵工程**：提取點位間的向量速度分量 (`vx`, `vy`) 與時間循環特徵 (`sin/cos`)。
- **環境因子分析**：計算目標車輛周邊 500m 的交通密度 (Traffic) 與訂單壓力 (Pressure)。
- **序列化處理**：以 10 幀為一組 (`SEQ_LEN=10`) 進行滑動切片並自動排序。
- **自動分類標籤**：依據物理特徵自動將數據歸類至 `moving` 或 `stationary` 資料夾，並生成標準 `.npy` 訓練格式。

### 1.4 Android 端數據採集 (TrackingService.kt)
- **感測器融合 (Sensor Fusion)**：引入低通濾波器與動態重力校準，產出高純淨度 `Yaw` 與 `Gyro Mag`。
- **動態追蹤頻率**：自動識別 `MOVING` (1s 更新) 與 `STATIONARY` (180s 更新) 模式。
- **遠端維測能力**：實時回傳日誌 (remoteLog) 與 12D 張量數據。

---

## 2. 核心代碼位置
- `Reciever.py`: 數據中心、地址解析、DB 自動修復.
- `Reciever_Read.py`: 影子模式監控網頁 (Port 5001).
- `logic_engine.py`: FSD 特徵提取與訓練數據生成.
- `app/src/main/java/com/example/myapplication/TrackingService.kt`: APP 感測器融合與採集邏輯.
- `docs/GEO_ETA_ARCHITECTURE.md`: 座標解析 cache、OSM/API fallback 與即時 ETA 決策規範.
- `docs\DB_INGESTION_ARCHITECTURE.md`: Database in 證據鏈、身份、原始通知、事件時間鏈與旁路表規劃.
- `docs\OD_FLOW_ARCHITECTURE.md`: 上下車 OD 關聯、流向資產與調度特徵規劃.

---

## 3. 系統運行狀態總結 (2026/05/06)
- **資料庫狀態**：`robotaxi_monitor.db` 已完成 v2.6 結構升級，數據錄製正常。
- **數據流向**：APP (12D) -> Reciever (200 OK) -> Logic Engine (.npy) -> 影子監控 (Live View)。
- **穩定性**：已解決 404 路由缺失與 GeoJSON 索引崩潰問題，系統進入完全自動化運營模式。

---

## 4. 2026/05/06 最新進度更新 (v2.7 運維與修復強化)

### 4.1 重要修復與優化
- **地址解析門牌修復 (Reciever.py)**：修正了 `unicode_filters` 誤刪 `0-9` 數字的問題。現在已能正確保留門牌號碼，不再發生地址數字消失的情況。
- **轉彎軌跡平滑化 (APP 端)**：在 `TrackingService.kt` 引入動態升頻邏輯。偵測到轉彎 (Yaw > 0.3) 時自動切換至 150ms 採樣，大幅提升轉彎點位的平滑度。
- **影子監控資產閉環 (Reciever_Read.py)**：管理面板新增「自動抓取座標」與「Emoji 一鍵轉過濾規則」功能，達成解析失敗後的快速手動修正與自動套用。

### 4.2 雙重哨兵監控系統 (全新組件)
- **Master Agent (watchdog_agent.py)**：監控運算引擎存活、執行 5 分鐘網路巡檢，並統一推送 Telegram 警報。
- **Slave Guard (watch_dog.py)**：專職守護數據中心 (Reciever.py)，並新增 **數據延遲監測機制**。若 10 分鐘未收到 APP 數據將主動報警。

### 4.3 核心代碼位置新增
- `watchdog_agent.py`: 系統監控總管 (Master).
- `watch_dog.py`: Reciever 數據流守衛 (Slave).

---

## 5. 未來代辦事項 (v3.0 預計優化)
- [ ] **後端軌跡補間 (Interpolation)**：在視覺端或運算端實作補間算法，消除 GPS 1Hz 更新的瞬移感。
- [ ] **航位推算 (Dead Reckoning)**：利用 `vx/vy` 與 `Yaw` 數據進行慣性插值。
- [ ] **AI 時序對齊**：將數據重採樣為固定 100ms 一幀的標準序列，提升 AI 模型訓練精度。
- [ ] **地理資產資料表**：建立 `place_aliases` 類 cache 表，集中管理店名、地標、縮寫、OSM/Google 結果與人工確認狀態。
- [ ] **Database in 證據鏈**：新增原始通知、身份/設備、事件時間鏈與離線 outbox 規劃，支援回放與延遲分析。
- [ ] **OD Flow 調度資產**：建立 `order_od_samples` 與 `od_flow_edges`，累積上下車關聯、流向、回流率與下一單機率。

---
**本備份已包含 2026/05/06 影子模式升級、地址解析修復及雙重哨兵監控系統，核心功能架構穩定運行中。**

---

## 6. 2026/05/26 開發進度同步 (通知證據鏈與 B 機模組化)

> 本節記錄 2026/05/25 晚間至 2026/05/26 文件同步時已完成或已確認的工作。舊章節保留為歷史版本，不代表目前全部行為。

### 6.1 B 機 Logic Engine 模組根目錄
- 已建立 `Logic_engine/` 作為 B 機運算模組根目錄，包含 `logic_engine.py`、`watchdog_agent.py`、`.env`、`.env.agent.local`、狀態檔與監控輔助檔。
- 模組內 `logic_engine.py` 與 `watchdog_agent.py` 已改為以自身資料夾 `BASE_DIR` 讀取環境與狀態，避免從不同工作目錄啟動後讀寫位置漂移。
- `training_data/` 與 `demand_analysis/` 在模組下以 junction 連回既有資料目錄，避免複製大型歷史資料。其中 `demand_analysis/order_records.csv` 已超過 10GB，不應在模組整理時重複搬運。
- 新增 `Logic_engine/run_watchdog_agent.ps1` 與 `Logic_engine/README_MODULE.md` 作為啟動與維護入口。

### 6.2 Android 通知辨識可靠性修正
- **群組身份解析**：新增 `NotificationIdentityResolver.kt`。LINE collapsed notification 若為 `title=小伊`、`subText=【主】MG&MD 🈲聊`，現在會以已鎖定群組清單比對出群組 `【主】MG&MD 🈲聊`，並保留 `小伊` 為派單員；不會將派單員誤認為群組後於 parser 前丟棄。
- **通知全文候選選取**：新增 `NotificationTextSelector.kt`。若 `tickerText` 帶有 `...` / `…`，而 `EXTRA_MESSAGES`、`EXTRA_BIG_TEXT` 或 `EXTRA_TEXT` 存有完整內容，必須選完整內容後才送 parser。
- **選取優先序**：完整度相同時使用 `EXTRA_MESSAGES > EXTRA_BIG_TEXT > EXTRA_TEXT > EXTRA_TEXT_LINES > tickerText`，避免短摘要覆蓋可解析原文。
- **偵錯效能**：`OrderNotificationService.kt` 的完整 Notification Evidence / Raw extras dump 改為按需格式化。正常成功訂單只保留必要快照；只有截斷、解析失敗、疑似訂單遭丟棄或 debug mode 才建立長偵錯內容。
- **延遲觀測**：`receivedAt` 已提前至通知 callback 進入點，後續 `SCAN_LATENCY` 可較完整衡量通知到網格的時間。

### 6.3 已確認數據現象
- `demand_analysis/manual_reports_2026-05-25.txt` 內共寫入 574 筆，但只有 59 筆 timestamp 屬於 `2026-05-25`；其餘為跨日重新同步的舊資料。
- 原因是目前 `logic_engine.py` 的 `pull_manual_reports()` 每天建立新檔，但向 A 機請求 `/get_logs?tag=...` 時沒有 `since_ts` 或 `last_id` 條件，導致每日檔案會混入歷史報修。
- 2026/05/25 真實 59 筆自動報修中，51 筆被標為 `notification_truncated`，8 筆為 `missing_pickup`。
- 51 筆截斷樣本中，至少 15 筆已確認是 APP 先前錯選截斷 `tickerText`，而 `EXTRA_TEXT` / `EXTRA_MESSAGES` 其實仍有完整地址；此類假截斷已由通知候選選取修正處理。

### 6.4 驗證與待辦
- 已通過 `.\gradlew.bat testDebugUnitTest` 與 `.\gradlew.bat assembleDebug`。
- [ ] 修改 `logic_engine.py` 報修同步為以 `log id` 或 `since_ts` 跨日增量拉取，避免每日報修統計污染。
- [ ] 新 APK 實機觀察更新後的 `notification_truncated` 比率，區分可救回假截斷與 LINE/OEM 真截斷。
- [ ] 報表 KPI 分離為：來源截斷率、完整來源 parser 失敗率、自動化失敗率，禁止混算。
