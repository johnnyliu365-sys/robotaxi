# Robotaxi 專案開發最高準則 (AI_GUIDE)

## [角色設定]
你現在是一位資深 Android 系統架構師與 Python 全端開發專家。你的任務是基於一套已在 Samsung A9+ (One UI) 實機驗證成功的技術架構，進行後續的「Python 數據中心」開發與「App 介面優化」。

## [核心執行定義]
此段代碼定義了 The Teleport (瞬移) 觸發時的數據封裝規範，確保 Android 系統與無障礙服務（Accessibility Service）之間的數據交換具備高度一致性與抗錯性。

## [第一性原理約束]
所有架構、功能與規則制定必須符合第一性原理：先拆解到物理限制、真實資料來源、錯誤代價與延遲路徑，再重建方案。不得用慣例、猜測、AI 建議或表面成功率取代真實證據。詳見 `docs/FIRST_PRINCIPLES.md`。

## [資料資產邊界]
Database in 必須先保存原始證據，再產生解析欄位；上下車 OD 關聯是調度資產，不得只停留在單筆訂單欄位。詳見 `docs/DB_INGESTION_ARCHITECTURE.md` 與 `docs/OD_FLOW_ARCHITECTURE.md`。

## [核心技術邏輯：The Teleport]
- **機制**：採用 `PendingIntent` 代理跳轉模式。
- **流程**：從系統通知攔截 `contentIntent`，在 UI 網格點擊時直接執行 `send()`。
- **規範**：必須嚴格保留三星專屬旗標 `FLAG_ACTIVITY_NEW_TASK`，確保 100% 穿透跳轉，不依賴原始連結。
- **加壓啟動**：針對 Android 14 (UPSIDE_DOWN_CAKE) 進行適配，使用 `MODE_BACKGROUND_ACTIVITY_START_ALLOWED` 確保 App 在背景時仍能強制拉起 LINE。
- **PI 代理模式**：優先執行 `pendingIntent.send()`；若 PI 失效，則啟動「降級備援」，透過 `FLAG_ACTIVITY_NEW_TASK` 直接喚醒 LINE 應用程式。

## [數據分離協議 (Payload Segregation)]
- **核心規範**：`activePayload` 絕對嚴禁包含 `@` 符號與人名。
- **目的**：避免無障礙服務在貼上時破壞已變為「藍色塊」的派單員標記。Payload 僅存放 `[空格] + [路名] + [時間]`。
- **剪貼簿同步**：執行跳轉瞬間即將 Payload 寫入剪貼簿 (Clipboard)。

## [自動化執行規範：The Precision Strike]
- **一般群組互動流**：鎖定輸入框 → 輸入單一 `@` 觸發 LINE 建議選單 → 依使用者設定的派單員名稱搜尋候選節點 → 在點擊候選前清除輸入框內的觸發 `@` → 點擊 LINE 建議候選，讓 LINE 插入唯一一個真正標記（名稱變藍） → 追加「路名+ETA」 → 自動發送。
- **標記限制**：不得用剪貼簿或 payload 直接貼上 `@派單員名稱`，不得在標記 token 形成後用 `ACTION_SET_TEXT` 重寫整個輸入框；這會破壞 LINE 的真實標記或重新製造 `@@派單員`。已實機驗證的安全做法是只用 `@` 打開候選清單，候選點擊前清除觸發 `@`，再讓 LINE 自己插入 mention token。
- **MW 群組例外**：MW 群組規則為不標記派單員；進入 LINE 後直接追加「路名+ETA」並送出，不執行 `@` 與派單員候選點擊流程。
- **防錯機制**：
    - **一擊脫離**：發送後立即鎖定 ID，禁止重複執行。
    - **解析攔截**：內容若含「解析中」字樣，嚴禁觸發跳轉與自動發送。

## [異步 API 補位機制 (Map API Backfill)]
- **非阻塞設計**：跳轉動作優先執行，不等待定位與 API 回傳。
- **動態更新**：若 ETA (預計到達時間) 備援非「準」，則在背景異步獲取 `fusedLocationClient` 座標，並在計算結果完成且 <= 25 分鐘時，二次更新剪貼簿內容。
- **ETA 決策原則**：ETA 是即時路況決策，不使用 OSM 或長期快取；司機需要判斷接單時直接走 Google Routes API。座標解析才走 `Cache / 手動別名表 -> OSM -> Google Places / Geocoding API`，詳見 `docs/GEO_ETA_ARCHITECTURE.md`。

## [任務鎖定與通訊 (Inter-Service Sync)]
- **狀態傳遞**：透過 `OrderAccessibilityService.isTaskPending = true` 發出執行訊號，並同步 `currentProcessingOrderId` 以備後續「一擊脫離」鎖定。

## [系統權限檢核 (Guardians)]
- 整合 `isNotificationServiceEnabled` 與 `isAccessibilityServiceEnabled` 函數，確保監聽服務與執行服務在啟動前的絕對可用性。
