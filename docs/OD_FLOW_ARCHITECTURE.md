# Robotaxi OD Flow 上下車關聯架構

## 核心原則

訂單的上車點與下車點關聯，是車隊調度的核心資料資產。

它回答的不是單筆訂單「從哪到哪」而已，而是：

```text
哪裡的單會把車帶去哪裡？
某個區域接單後，車隊會被抽往哪個方向？
哪些單會造成車輛離開熱區？
哪些下車區域有下一單機會？
某個時段某方向是否值得接？
```

本文件受 `docs/FIRST_PRINCIPLES.md` 約束：OD 關聯必須由真實訂單、真實座標、真實 ETA/路線樣本與真實後續事件推導，不得用人工想像補值。

## 與 ETA / 時間潮汐的關係

```text
OD Flow：描述車輛被訂單帶往哪個方向與區域
時間潮汐：描述該方向在某時段的交通成本
即時 ETA：司機當下決策，以當次 Routes API 為準
```

三者互補，但不能互相替代：

- OD Flow 不直接覆蓋 ETA。
- 時間潮汐不憑空假設 OD 熱度。
- 即時 ETA 不代表長期流向價值。

## 資料分層

### 1. 原始 OD 樣本

每一筆可驗證訂單形成一筆 OD 樣本。

建議資料表：

```text
order_od_samples
- id
- order_id
- auth_code
- user_id
- device_uid
- vehicle_id
- driver_id
- group_name
- dispatcher
- pickup_raw
- destination_raw
- pickup_normalized
- destination_normalized
- pickup_lat
- pickup_lng
- destination_lat
- destination_lng
- pickup_zone
- destination_zone
- pickup_cluster_id
- destination_cluster_id
- pickup_place_id
- destination_place_id
- captured_at
- order_time_text
- parser_version
- parser_confidence
- geocode_confidence
- geocode_provider
- source_notification_event_id
- review_status
- created_at
```

原則：

- 這層保存事實與解析結果，不直接做策略判斷。
- 原始文字不得被正規化結果覆蓋。
- 座標低信心時仍可保留樣本，但不可進高信心聚合。
- 行政區泛地名可保留為 zone 級 OD，不強行解析到單一座標。

### 2. 聚合 OD 邊

多筆 OD 樣本累積成方向性流量邊。

建議資料表：

```text
od_flow_edges
- id
- pickup_zone
- destination_zone
- pickup_cluster_id
- destination_cluster_id
- hour_bucket
- weekday
- heading_bucket
- sample_count
- unique_driver_count
- avg_distance_km
- median_distance_km
- median_eta_sec
- p90_eta_sec
- avg_route_duration_sec
- outbound_weight
- heat_drain_score
- next_order_probability
- return_probability
- avg_revenue_estimate
- revenue_per_min_estimate
- confidence
- first_seen_at
- last_seen_at
- updated_at
```

調度意義：

- `outbound_weight`：此 OD 是否把車帶離目前熱區。
- `heat_drain_score`：此 OD 對車隊熱區供給的抽離程度。
- `next_order_probability`：下車後短時間內接到下一單的機率。
- `return_probability`：下車區是否容易回到原服務區或高需求區。
- `revenue_per_min_estimate`：結合金額規則、ETA 與距離後的效率估計。

## 後續事件關聯

OD Flow 的價值不只來自 A -> B，也來自下車後發生什麼。

建議建立後續事件觀測：

```text
post_dropoff_events
- id
- source_order_id
- vehicle_id
- destination_zone
- dropoff_estimated_at
- next_order_id
- next_order_captured_at
- minutes_to_next_order
- next_pickup_zone
- empty_movement_km
- returned_to_hot_zone
- created_at
```

用途：

- 驗證某個下車區是否真的有下一單。
- 衡量空車回補成本。
- 找出「看似好單但會把車帶去低需求區」的 OD。

## 與金額規則的關係

金額規則可以先使用鳥飛距離，例如使用者指定的 `11.33 km` 作為判斷基準。

但 OD Flow 不應只依賴鳥飛距離：

```text
短鳥飛距離 + 高塞車時間 = 低效率
長鳥飛距離 + 高回流機率 = 可能值得
短距離 + 下車低需求區 = 可能造成車輛流失
```

因此調度評估應逐步結合：

```text
鳥飛距離
Routes API duration / distance
時間潮汐
下車區下一單機率
預估金額
空車回補成本
```

## 建立流程

```text
1. parser 產生 pickup_raw / destination_raw
2. geocode worker 解析座標與 zone
3. 低信心資料進 review，不進高信心聚合
4. 生成 order_od_samples
5. 定期聚合 od_flow_edges
6. 透過 post_dropoff_events 驗證下車後結果
7. 調度策略只使用已達信心門檻的 OD 特徵
```

## 防錯規則

```text
不完整通知不可進高信心 OD
只有上車或只有下車不可形成 OD edge
上車/下車被 parser 偷接錯時，該樣本必須剔除或人工修正
行政區級 OD 與精確座標 OD 必須分層，不可混算
人工修正後要保留修正前後版本
```

## 實作階段

### Phase 1：文件與回放

- 從既有 `captured_orders` 回放產生候選 `order_od_samples`。
- 只處理上下車皆有且座標可信的樣本。
- 不改 live schema。

### Phase 2：旁路表

- 新增 `order_od_samples`、`od_flow_edges`、`post_dropoff_events`。
- live write 先寫旁路表，不破壞既有 `captured_orders`。

### Phase 3：調度特徵

- 產生 zone -> zone 與 cluster -> cluster 流量圖。
- 加入時間潮汐與 route samples。
- 提供車隊調度建議，但不覆蓋即時 ETA。

