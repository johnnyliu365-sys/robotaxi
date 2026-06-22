# Google Maps API 申請文字版摘要

若管理員要求自備 Google Maps API Key，請先準備：

- Google 帳號。
- 信用卡或可網路刷卡的簽帳卡。
- 可接收 Google 驗證訊息的手機或信箱。

## 申請重點

1. 進入 Google Cloud / Google Maps Platform。
2. 建立或選擇專案。
3. 啟用 Billing 付款方式。
4. 啟用 `Distance Matrix API`、`Geocoding API`、`Routes API`。
5. 建立 API Key。
6. 測試階段請先將 `Application restrictions` 設為 `None`，避免手機 REST 請求被擋。
7. `API restrictions` 建議限制在 `Distance Matrix API`、`Geocoding API`、`Routes API`。
8. 設定每日用量上限與預算提醒。

## 注意

如果沒有卡片，Google API Key 申請通常會卡在 Billing 設定，ETA 功能可能無法測試。

如果 API Key 已填但 ETA 失敗，常見原因是 Billing 未啟用、Distance Matrix API 未啟用、API Key 限制設錯、手機定位失敗，或目的地文字 Google 無法判斷。
