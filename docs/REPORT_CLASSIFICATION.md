# Robotaxi 報修資料分類規格

版本：2026-05-09-beta1

本文件定義封閉測試期間的報修分類方式。目標是把「APP 壞了」拆成可處理、可重播、可驗證的工程案例，避免解析錯誤、通知截斷、GPS 偏移、API 失敗與權限問題混在一起。

## 分類原則

報修資料必須盡量保留可驗證證據，但避免在 Telegram 或公開文件中散布乘客姓名、電話、完整私人資訊或大量 GPS 軌跡。

每筆報修至少要能回答：

- 發生在哪個 APP 版本。
- 發生在哪個 driver token / device UID。
- 原始通知或使用情境是什麼。
- APP 當時解析成什麼。
- 正確結果應該是什麼。
- 這是解析、通知、GPS、API、權限、網路、UI 還是使用者操作問題。

## 嚴重程度

```text
S0_CRITICAL
資料外洩、錯誤自動操作、可能造成法律/安全重大風險、系統大量失控。

S1_HIGH
錯抓訂單、上下車點錯配、整合單切割錯誤、token/UID 驗證失效、主要資料流中斷。

S2_MEDIUM
單一功能失準但可手動判斷，例如 ETA 失敗、地標無法解析、GPS 明顯漂移、報修未分類。

S3_LOW
顯示文字、UI 不直覺、非核心資訊缺失、可延後處理的小問題。
```

## 報修主分類

```text
PARSER_MISPARSE
派單文字有抓到，但上車、下車、時間、備註或群組來源解析錯。

PARSER_MISSING_FIELD
有清楚訂單，但上車點或下車點被漏抓。

PARSER_FALSE_POSITIVE
不是正式訂單，卻被判定成可搶訂單。例如司機回報、@派單後貼單、閒聊、報修文字。

PARSER_FALSE_NEGATIVE
是正式訂單，但 APP 沒顯示到網格或被錯誤忽略。

INTEGRATED_SPLIT_ERROR
整合單、多筆單、連續地址切割錯誤，把上一筆上車點與下一筆下車點湊在一起。

NOTIFICATION_TRUNCATED
LINE 通知內容被截斷，APP 只能看到不完整地址或缺少下車地。

NOTIFICATION_DELAY
通知已跳出，但 APP 網格顯示延遲過久。

REPLY_LATENCY
點擊搶單後，自動開 LINE、貼上或送出速度過慢。

PLACE_ALIAS_UNKNOWN
店名、地標、行政區泛地名、縮寫或別名無法對應到可用座標。

GEOCODE_FAIL
地址或地標解析座標失敗，包括 Cache、OSM、Google API 都無法取得可信座標。

ETA_FAIL
座標存在，但 ETA、距離或路線方向 API 請求失敗或結果不可用。

GPS_OFFSET
GPS 軌跡偏移、轉彎點位飄到路外、定位精度不足。

GPS_GAP_OR_JUMP
軌跡中斷、瞬移、大量點位遺失或時間戳不連續。

SENSOR_ANOMALY
Yaw、gyro、acc 等感測器資料異常，導致方向、轉彎或軌跡修正不可靠。

PERMISSION_BACKGROUND
通知權限、無障礙權限、定位權限、背景執行或電池最佳化導致功能失效。

NETWORK_UPLOAD_FAIL
APP 或 B 機資料無法上傳/同步，可能是 Wi-Fi、Tailscale、A 機 API 或 timeout 問題。

TOKEN_AUTH_FAIL
driver token、device UID、版本檢查或同意版本驗證失敗。

BUSINESS_RULE_BLOCKED
系統正常運作，但依照安全、權限或業務規則故意阻擋流程繼續。例如只跳轉不搶、不符合鎖定群組、派單員不符、缺少必要設定。

SYSTEM_UNEXPECTED_ERROR
程式、系統、資料庫、API 或執行環境出現本來不應該發生的例外或錯誤。例如 crash、HTTP 500、DB 寫入失敗、JSON parse error、未捕捉 exception。

UI_USABILITY
司機看不懂、找不到、容易誤觸、文字太小、提示不清楚或操作流程不順。

DUPLICATE_ORDER
同一張單重複出現、重複上傳或重複進入網格。

UNKNOWN
證據不足，暫時無法歸類。
```

## 建議資料欄位

```text
report_id
created_at
report_source              # AUTO_REPORT / MANUAL_REPORT / TELEGRAM / SERVER_MONITOR
report_type                # 上方主分類
severity                   # S0_CRITICAL / S1_HIGH / S2_MEDIUM / S3_LOW
review_status              # 見下方審核狀態

driver_token
device_uid
app_version
consent_version
group_name

order_id
raw_text_hash
sanitized_excerpt
parsed_pickup
parsed_destination
expected_pickup
expected_destination
parser_rules
failure_reason

gps_start_ts
gps_end_ts
lat
lng
accuracy
api_provider
api_error_code

reviewer_note
linked_test_name
fixed_in_version
```

## 審核狀態

```text
new
新進報修，尚未處理。

needs_human
需要人工判讀，不能直接寫入規則。

accepted_test
案例清楚、可驗證，已加入測試或準備加入測試。

fixed
已修正，並通過對應測試或重播驗證。

ignored_non_order
確認不是正式訂單，應忽略。

duplicate
與既有報修重複。

cannot_reproduce
目前無法重現，保留證據但不立刻改規則。

blocked_missing_raw
缺少原始通知、版本、截圖或正確答案，暫時不能處理。

rule_blocked
系統依業務或安全規則正常阻擋，需確認規則是否合理；若規則正確，不應改 parser。
```

## 處理流程

```text
1. 收到報修
2. 自動補上 driver_token、device_uid、app_version、時間戳
3. 依報修時間戳回查原本全文，優先使用 `原文全文`
4. 若只有 `內容`，先視為失敗摘要，不視為完整 ground truth
5. 依關鍵訊號先分類 report_type
6. 遮蔽電話、姓名與不必要私人資訊
7. 人工確認正確上車點與下車點
8. 清楚案例加入測試或 replay
9. 修正規則或標記為非訂單/待人工
10. 跑 testDebugUnitTest 或 replay
11. 更新 review_status 與 fixed_in_version
```

## 原文對照規則

報修分類不是只看 `AUTO_REPORT` 的失敗摘要。正確流程是：

```text
解析失敗訂單
-> 讀取報修 timestamp / group / auth_code
-> 查找同時間附近的原始通知全文
-> 用原文全文判斷正確上下車
-> 再決定是否補 parser 測試或只標 needs_human
```

欄位優先順序：

```text
原文全文 > 解析片段 > 內容
```

`內容` 可能只是已清洗過或被通知截斷的片段，不能單獨作為 parser ground truth。

## 分類到工程動作的對應

```text
PARSER_MISPARSE / PARSER_MISSING_FIELD / PARSER_FALSE_POSITIVE / PARSER_FALSE_NEGATIVE
-> 優先補 OrderParserTest，再修 OrderParser。

INTEGRATED_SPLIT_ERROR
-> 補整合單切割測試，避免跨單湊上下車。

NOTIFICATION_TRUNCATED / NOTIFICATION_DELAY
-> 檢查 NotificationService 擷取欄位、候選文字排序、網格加入時間戳。

REPLY_LATENCY
-> 檢查 AccessibilityService 點擊、開 LINE、輸入框等待與貼上流程。

PLACE_ALIAS_UNKNOWN
-> 加入 place_aliases 或人工別名審核，不應只靠正則硬猜。

GEOCODE_FAIL
-> 檢查 Cache -> OSM -> Google API fallback 與錯誤紀錄。

ETA_FAIL
-> 檢查 Google Routes API key、quota、座標有效性與 timeout。

GPS_OFFSET / GPS_GAP_OR_JUMP / SENSOR_ANOMALY
-> 標記為軌跡品質問題，不要混入派單解析錯誤。

PERMISSION_BACKGROUND
-> 檢查手機權限、背景執行、電池最佳化與通知監聽狀態。

NETWORK_UPLOAD_FAIL
-> 檢查 A/B 機、Tailscale、watchdog、離線 outbox。

TOKEN_AUTH_FAIL
-> 檢查 token/UID 綁定、舊版 APP、同意版本與撤銷狀態。

BUSINESS_RULE_BLOCKED
-> 檢查業務規則是否符合產品設計；若符合，標記為正常阻擋，不改 parser。

SYSTEM_UNEXPECTED_ERROR
-> 優先查 log、stack trace、HTTP response、DB 狀態與裝置狀態，確認根因後再修系統層。
```

## 司機報修最小格式

測試期間，司機不需要懂分類，只要回報下列資訊：

```text
1. 截圖或原始派單文字
2. APP 顯示的上車/下車結果
3. 正確上車點
4. 正確下車點
5. 問題類型：沒出現 / 抓錯 / 慢 / GPS怪 / ETA怪 / 其他
```

如果司機只回傳「這張錯了」，系統應先標記為 `blocked_missing_raw` 或 `needs_human`，不要直接改規則。
