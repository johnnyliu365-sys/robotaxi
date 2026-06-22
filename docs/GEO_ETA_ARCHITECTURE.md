# Robotaxi 地理解析與 ETA 架構決策

## 核心原則

座標解析是可累積的資料資產；ETA 是即時決策訊號。

本文件受 `docs/FIRST_PRINCIPLES.md` 約束：所有地理解析、ETA 與時間潮汐設計都必須回到物理世界限制、真實 API 樣本、錯誤代價與可驗證資料，不得用人工想像或工具推測替代。

因此兩者不得混成同一條快取策略：

```text
座標解析：Cache / 手動別名表 -> OSM 本地資料 -> Google Places / Geocoding API
ETA：目前 GPS + 目標座標 -> Google Routes API 即時查詢
```

## ETA 策略

ETA 用於司機判斷是否接單，核心價值是即時路況，因此應直接使用 Google traffic-aware routing。

設計原則：

- ETA 不走 OSM。
- ETA 不使用長期快取。
- 每次司機需要判斷接單時，直接用 Google Routes API 查詢。
- 可接受極短期快取，例如 30 到 90 秒，用於防止同一張單被重複點擊造成重複請求。
- 若 API 失敗，才使用 UI 備援值，例如 `準`、`10`、`15`、`20`。

用量假設：

```text
一台車 12 小時營運
每單 30 分鐘抵達/完成
理論極限約 24 筆
實務含等客、空車、塞車、取消與休息，一日 20 筆已屬寬鬆估計
```

結論：ETA 請求量由物理世界限制，不需要為了省 API 而犧牲即時路況準確性。

## 時間潮汐參數

時間潮汐參數用於調度方針，不得由人工經驗值或固定假設杜撰。

時間潮汐與 `docs/OD_FLOW_ARCHITECTURE.md` 互補：OD Flow 描述車會被訂單帶往哪裡，時間潮汐描述該方向在某時段的交通成本。

它必須由每一時段的實際 Google Routes API 請求結果，搭配地圖路線方向推導：

```text
origin / destination
  -> Google Routes API
  -> duration、distance、polyline、route direction
  -> hour bucket / weekday 聚合
  -> 時間潮汐參數
```

設計原則：

- 時間潮汐只能從真實 API route samples 產生。
- 必須保存請求時間、OD 座標、OD 分區、路線方向、duration、distance 與 provider。
- 可按小時、星期、方向、行政區或營運區聚合。
- 不可用「早上往市區塞、晚上往郊區塞」這類人工規則直接填值。
- 時間潮汐是調度特徵，不可覆蓋司機點擊當下的即時 ETA。
- 即時 ETA 仍以當次 Google Routes API 結果為準。

建議資料表：

```text
route_time_samples
- id
- sampled_at
- hour_bucket
- weekday
- origin_lat
- origin_lng
- dest_lat
- dest_lng
- origin_zone
- dest_zone
- route_polyline
- route_heading_deg
- heading_bucket
- duration_sec
- distance_m
- traffic_ratio
- provider: google_routes
- request_context: eta_click / background_probe / replay
- source_order_id
- created_at
```

欄位說明：

- `route_polyline` 用於回放與重新計算方向。
- `route_heading_deg` 可由 polyline 起終段或主要路線向量推導。
- `heading_bucket` 可分為 N、NE、E、SE、S、SW、W、NW，或依台北/新北走廊自訂。
- `traffic_ratio` 應由實際 `duration_sec` 與無交通基準或歷史中位數比較取得；沒有基準時先留空，不硬填。
- `request_context` 用於區分司機實際點擊、背景探測、歷史回放，避免不同來源混淆。

## 座標解析策略

座標解析的目標是把地址、店名、地標、縮寫轉成穩定座標。這些結果可重複使用，應視為資產累積。

查詢順序：

```text
1. 手動確認別名 / place cache
2. 本地 OSM / local_osm_assets.db
3. Google Places Text Search 或 Geocoding API
4. 低信心或多候選 -> 人工 review
```

適用情境：

- 明確地址：先查 cache，miss 後可走 OSM，再用 Google Geocoding 補強。
- 店家名稱/地標：先查手動別名與 cache，miss 後可查 OSM；若低信心或多候選，升級 Google Places。
- 行政區泛地名：可保留為 destination text，供鳥飛距離與金額規則判斷，但不得強行解析成單一店家座標。
- 不完整片段，例如 `中山北`、`忠孝東路四`：不得寫入高信心 cache，應進報修或人工確認。

## Cache 資料模型

建議集中於 A 機資料庫管理，避免手機端各自累積不一致資產。

```text
place_aliases
- raw_name
- normalized_name
- formatted_address
- lat
- lng
- provider: manual / osm / google_places / google_geocoding
- confidence
- hit_count
- last_seen_at
- verified_by_user
- notes
```

信心規則：

- `manual` 且 `verified_by_user=true` 最高。
- Google Places 可保存 `place_id`，下次優先用 place_id 或 cache。
- OSM 結果需通過服務區、名稱相似度、行政區一致性檢查。
- 多候選、跨縣市、名稱相似度不足時，不得自動決定。

## 執行時資料流

```text
LINE 通知
  -> Android OrderParser 先解析文字
  -> 網格立即顯示，不等待地理 API
  -> A 機背景補座標並更新 cache
  -> 司機點擊需要 ETA 時
  -> 手機使用目前 GPS + 目標座標
  -> Google Routes API 即時回傳 ETA
  -> AccessibilityService 貼上路名 + ETA
  -> A 機將可信 OD 寫入 order_od_samples
  -> 定期聚合 od_flow_edges 供調度策略使用
```

重要限制：

- 網格顯示不得等待 OSM 或 Google API。
- ETA 不應使用過期路況。
- 座標解析失敗不等於訂單解析失敗，但會降低 ETA 可用性。
- 座標低信心時，APP 應保留文字並避免自動做錯座標決策。
- OD 聚合只使用可信的上車/下車關聯；不完整通知與低信心座標不得進高信心流向圖。

## 與現有 A/B 架構關係

```text
A 機：Reciever.py、robotaxi_monitor.db、place cache、地理解析 worker
B 機：logic_engine.py、Codex 測試/規則工作副本
Android：通知解析、網格顯示、點擊後即時 ETA
```

A 機負責累積地理資產；Android 負責即時決策與低延遲互動；B 機不應直接成為 live 座標解析主服務。
