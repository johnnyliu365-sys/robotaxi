# Robotaxi 實戰邏輯技能檔案 (2024/04/29 終極整合版)

## 1. 解析層：多筆訂單物理分割 (Smart Splitting)
針對多筆單訊息（整合單或預約單），系統採用前瞻性判斷 (Lookahead) 進行拆分，確保一筆訊息能產生多個獨立網格。
- **邏輯函數**：`splitIntegratedOrders(text: String)`
- **分割特徵**：
    - 代碼起頭：`G`, `C`, `M`, `W`, `K`, `M` 加上空格或中文（例如：`G板橋...`）。
    - 時間起頭：獨立的四位數時間（例如：`2000` 換行）。
- **實作邏輯**：使用 `(?m)(?=^[GCMWKM][\\s\u4e00-\u9fa5\\w])|(?m)(?=\\b\\d{4}\\b[\\n\\s])` 進行正則切割。

## 2. 解析層：地址解析與防誤導 (Precision Extraction)
針對「淡水區」被切斷導致導航至「台北市中山區」的重大 Bug 進行了強化，確保 API 抓取的地址完整。
- **邏輯函數**：`extractPickupLocationEnhanced(content: String)`
- **優先權原則**：
    1. **標籤模式**：尋找 `上車地點`、`⬆️`、`📍`、`🚩` 標籤，抓取其後的所有文字直到換行。
    2. **整行模式 (新)**：若為 `G/C/M` 開頭訂單，不再執行路名過濾，而是直接提取該行代碼後的所有剩餘內容（例如：`G 文山區木柵路...` 直接提取 `文山區木柵路...`）。
    3. **正則捕捉**：使用 `([^\\s\\n]*?(?:區|市|路|街|大道|段|號)[^\\s\\n]*)`，確保「區」與「市」不會被漏掉。
- **雜訊過濾**：若包含 `userTag` 則直接轉為標記模式；若包含 `@` 但非標記本人，或是純車卡訊息，則視為雜訊直接丟棄。

## 3. 計算層：API 優先與 5 倍數公式 (ETA Formula)
嚴格執行「API 數據絕對優先」與「無條件進位」原則，解決手動按鈕覆蓋 API 的問題。
- **邏輯函數**：`getEstimatedMinutes(...)`
- **精確公式**：`((durationInSeconds + 299) / 300) * 5`
    - *邏輯：300秒為一單位，+299 確保 1 秒也會進位。*
- **計算範例**：
    - 15分00秒 (900s) -> 15分
    - 15分01秒 (901s) -> 20分
    - 12分00秒 (720s) -> 15分
- **決策邏輯**：只要 API 回傳 `mins >= 0`，系統立即鎖定該值並 ready；僅在 API 回傳 `-1`（失敗）時才啟用 UI 的 10/15/20 分備用鈕。

## 4. 執行層：雙重模式隔離 (Operation Modes)
解決了「一個訂單出現兩個格子」的問題，並嚴格區分動作。
- **標記通知 (黃色格子)**：只要命中 `userTag`，系統**僅執行跳轉**。在 `OrderAccessibilityService` 中會由 `isProcessingTag` 攔截，確保不打字、不計時。
- **搶單自動化 (白色格子)**：執行完整流程。
- **偵錯模式 (Debug Mode)**：在貼完地址與 ETA 後**阻斷**。不執行 `findSendButton().click()`，不執行 `sendCarCardFinal`。

## 5. 穩定性與 UI (Stability)
- **唯一 ID 機制**：`"ORD_" + groupName + "_" + content.hashCode()`。解決了同一秒多則訊息被覆蓋或重複的問題。
- **分組顯示**：透過 `groupedOrders = orders.groupBy { it.groupName }` 維持監控網格的整潔度。
- **高頻追蹤**：點擊新單後，`TrackingService` 採樣頻率自動提升至 **30秒/次**。

---

## 6. 2026/05/26 Parser 方向：Evidence First，Decision Later

### 6.1 最高原則
- Parser 只能抽取證據，不能創造事實。
- 缺失資訊不可被補完，只能被重新取得。
- Wrong-send rate 的重要性高於 parser success rate：寧可不自動送出，也不可將錯誤資訊送進群組。

### 6.2 Parser 前置門檻：Source Quality
通知內容送入 parser 前，必須先判斷來源品質：

| Source Quality | 定義 | 可否自動送出 |
|---|---|---|
| `SOURCE_COMPLETE` | 至少一個結構化通知欄位具備完整可解析內容 | 可依 parser 與 automation 決策 |
| `SOURCE_SUSPECTED_TRUNCATED` | 所有候選皆缺段落或帶截斷跡象 | 不可 |
| `SOURCE_GROUP_SUMMARY` | LINE / Android 僅提供群組摘要而非單筆原文 | 不可 |
| `SOURCE_CORRUPTED` | 內容互相矛盾、混入無法歸屬之拼接訊息 | 不可 |

### 6.3 通知原文選擇規則
1. 第一時間擷取 `EXTRA_TEXT`、`EXTRA_BIG_TEXT`、`EXTRA_TEXT_LINES`、`EXTRA_MESSAGES`、`EXTRA_HISTORIC_MESSAGES`、`title`、`subText`、`conversationTitle` 供證據判定。
2. 若存在不含 `...` 或 `…` 的候選，不得選擇帶省略號的候選。
3. 完整度相同時，候選優先序為：
   `EXTRA_MESSAGES > EXTRA_BIG_TEXT > EXTRA_TEXT > EXTRA_TEXT_LINES > EXTRA_HISTORIC_MESSAGES > tickerText`。
4. `tickerText` 僅作最後 fallback 或偵錯證據，不應覆蓋完整 structured field。

### 6.4 群組與派單員身份分離
- 群組名稱候選來源：`conversationTitle`、`subText`、`title` 的群組前段。
- 群組候選只有在可匹配使用者已設定 `groupMappings` 時才被接受，避免錯群組綁定錯車卡。
- 派單員名稱由 `title` 的名稱段取得，不得用派單員名稱代替群組。
- 例：`title=小伊`、`subText=【主】MG&MD 🈲聊` 應解析為 `group=【主】MG&MD 🈲聊`、`dispatcher=小伊`。

### 6.5 Evidence Packet 與 Decision Layer
Parser 的目標輸出應接近：

```kotlin
ParsedOrder(
    pickupText = "...",
    dropoffText = "...",
    pickupConfidence = HIGH,
    dropoffConfidence = LOW,
    pickupCoord = null,
    dropoffCoord = null,
    rawText = "...",
    riskFlags = listOf("DROPOFF_UNGEOCODED", "NOTIFICATION_TRUNCATED"),
    dropoffCandidates = listOf(...)
)
```

短期決策層至少區分：

| Decision | 使用時機 |
|---|---|
| `AUTO` | 來源完整，關鍵欄位可信，允許後續自動流程 |
| `HOLD` | 尚待 ETA / 座標或安全條件確認 |
| `JUMP_ONLY` | 可讓使用者查看原文，但不可自動貼送內容 |
| `MANUAL_REVIEW` | 截斷、拼接不明或資料不足 |
| `REJECT` | 車卡、聊天雜訊、標記回報等明確非訂單 |

### 6.6 防污染與監測 KPI
- `SOURCE_SUSPECTED_TRUNCATED` / `SOURCE_CORRUPTED` 資料不得進入 alias、landmark cache 或 parser 規則資料集。
- 報表須分離統計：
  - `source_truncation_rate`：來源通知截斷率。
  - `parser_failure_rate_on_complete_source`：完整原文中的 parser 失敗率。
  - `automation_failure_rate`：mention、點擊、發送等執行層失敗率。
- 報修同步資料應以原始 `timestamp` 或 `log id` 歸檔，不得將跨日重同步筆數視為當日 parser 失敗量。

### 6.7 效能規範
- 通知 callback 只做必要欄位快照與時間戳記錄，不在其中進行大量 `Raw extras` 字串格式化。
- 完整 forensic dump 只於截斷、parser failure、疑似訂單遭丟棄或 debug mode 時生成。
- 此做法保留 observability，同時降低尖峰通知期間對網格反應速度的干擾。
