# Robotaxi 常用指令

這份文件放常用操作。  
CMD 指令後方用 `& rem` 當註解；PowerShell 指令後方用 `#` 當註解。

## 0. 進入專案目錄

```cmd
cd /d C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication & rem 切到 B 機 Robotaxi 專案根目錄
```

## 1. Git 狀態檢查

```cmd
git status --short & rem 顯示目前哪些檔案有變動，最常用
git diff --stat & rem 顯示每個變更檔案改了多少行
git diff --name-only & rem 只列出有變更的檔名，方便給 Codex 判斷範圍
git diff & rem 顯示尚未提交的完整差異，適合請 Codex review
```

## 2. Git Commit

```cmd
git add . & rem 把目前未被 .gitignore 排除的變更加入暫存區
git status --short & rem commit 前再次確認會提交哪些檔案
git commit -m "fix assignment matching" & rem 建立提交，訊息請改成這次修改內容
git log --oneline -5 & rem 查看最近 5 次 commit
```

## 3. Git 分支

```cmd
git branch & rem 查看目前所在分支
git checkout -b fix-assignment-logic & rem 開新分支做高風險修改，例如掛單邏輯
git diff master...HEAD --stat & rem 看目前分支相對 master 改了哪些檔案
git diff master...HEAD --name-only & rem 只列出目前分支相對 master 改動檔名
```

## 4. Android 單元測試

```powershell
cd "C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication" # 切到 Android 專案根目錄
$env:JAVA_HOME='C:\Program Files\Android\Android Studio\jbr' # 指定 Android Studio 內建 JDK
$env:ANDROID_HOME='C:\Users\GameBoy\AppData\Local\Android\Sdk' # 指定 Android SDK
$env:ANDROID_SDK_ROOT=$env:ANDROID_HOME # 給 Gradle/工具鏈使用
$env:PATH="$($env:JAVA_HOME)\bin;$($env:ANDROID_HOME)\platform-tools;$env:PATH" # 把 JDK/adb 加到 PATH
.\gradlew.bat testDebugUnitTest # 執行 Android debug 單元測試
```

## 5. Android Debug APK

```powershell
cd "C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication" # 切到專案根目錄
$env:JAVA_HOME='C:\Program Files\Android\Android Studio\jbr' # 指定 JDK
$env:ANDROID_HOME='C:\Users\GameBoy\AppData\Local\Android\Sdk' # 指定 Android SDK
$env:ANDROID_SDK_ROOT=$env:ANDROID_HOME # 指定 SDK root
$env:PATH="$($env:JAVA_HOME)\bin;$($env:ANDROID_HOME)\platform-tools;$env:PATH" # 更新 PATH
.\gradlew.bat assembleDebug # 產出 Debug APK
```

Debug APK 預設輸出位置：

```text
C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication\app\build\outputs\apk\debug\app-debug.apk
```

## 6. Android Release / R8

```powershell
cd "C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication" # 切到專案根目錄
$env:JAVA_HOME='C:\Program Files\Android\Android Studio\jbr' # 指定 JDK
$env:ANDROID_HOME='C:\Users\GameBoy\AppData\Local\Android\Sdk' # 指定 Android SDK
$env:ANDROID_SDK_ROOT=$env:ANDROID_HOME # 指定 SDK root
$env:PATH="$($env:JAVA_HOME)\bin;$($env:ANDROID_HOME)\platform-tools;$env:PATH" # 更新 PATH
.\gradlew.bat assembleRelease # 產出 Release/R8 APK
```

## 7. 後端 Runtime 單元測試

```cmd
cd /d C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication & rem 切到 B 機 Robotaxi 專案根目錄
C:\Users\GameBoy\AppData\Local\Programs\Python\Python311\python.exe -m unittest backend_runtime_context.tests.test_runtime_context & rem 測試掛單/runtime 狀態機
```

## 8. 後端 Watchdog / Reciever

```cmd
cd /d C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication & rem 切到 B 機 Robotaxi 專案根目錄
start_robotaxi_watchdog.cmd & rem 啟動或重啟 watchdog，讓它拉起 Reciever.py
type watchdog_heartbeat.json & rem 查看 watchdog 是否認為 Reciever 還活著
```

## 9. 後端 API 健康檢查

```powershell
$headers=@{"X-Auth-Code"="TEST999";"X-Device-Uid"="9d5f467c17a2e498"} # TEST999 測試 header
Invoke-RestMethod "http://127.0.0.1:5000/client_config" -Headers $headers # 檢查本機 Reciever 是否回應
Invoke-RestMethod "https://dev-api.rtx-helper.uk/client_config" -Headers $headers # 檢查 B 機 dev-api tunnel 是否回應
Invoke-RestMethod "https://api.rtx-helper.uk/client_config" -Headers $headers # 檢查 A 機正式 api tunnel 是否回應
```

## 10. 掛單 Replay / 診斷

```cmd
cd /d C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication & rem 切到專案根目錄
C:\Users\GameBoy\AppData\Local\Programs\Python\Python311\python.exe replay_runtime_from_system_logs.py --db robotaxi_monitor.db --since "2026-06-18 00:00:00" --until "2026-06-19 00:00:00" --replay-db runtime_exports\runtime_replay.db --out-md runtime_exports\runtime_replay.md --out-json runtime_exports\runtime_replay.json & rem 用 system_logs 重跑 runtime 掛單流程
C:\Users\GameBoy\AppData\Local\Programs\Python\Python311\python.exe diagnose_replay_dispatch_matching.py --db runtime_exports\runtime_replay.db --out-md runtime_exports\dispatch_matching.md --out-json runtime_exports\dispatch_matching.json & rem 分析派單/搶單為何沒有掛上
```

## 11. 肥單 / 報修診斷

```cmd
cd /d C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication & rem 切到專案根目錄
C:\Users\GameBoy\AppData\Local\Programs\Python\Python311\python.exe diagnose_fat_manual_report.py & rem 檢查人工報修是否被錯誤分類成肥單
C:\Users\GameBoy\AppData\Local\Programs\Python\Python311\python.exe analyze_manual_reports_20260613.py & rem 分析指定日期人工報修資料
```

## 12. 軌跡 / 地圖檢視

```cmd
cd /d C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication & rem 切到專案根目錄
C:\Users\GameBoy\AppData\Local\Programs\Python\Python311\python.exe rebuild_clean_location_tracks.py & rem 重建清洗後的定位軌跡
C:\Users\GameBoy\AppData\Local\Programs\Python\Python311\python.exe Reciever_Read.py & rem 啟動軌跡/訂單地圖檢視網頁
```

常用網頁：

```text
http://127.0.0.1:5001/map?token=TABLET_VIEW_999&v=20260621
```

## 13. 檢查是否誤把大資料放進 Git

```cmd
git ls-files | findstr /i "training_data robotaxi_ml runtime_exports .db .log .apk .aab .pt reports_to_tg" & rem 檢查是否有訓練資料、DB、log、APK、模型權重被 Git 追蹤
git ls-files -c -i --exclude-standard & rem 檢查是否有已追蹤但現在應該被 ignore 的檔案
```

正常狀態：

```text
git status --short
```

應該沒有輸出，代表工作區乾淨。
