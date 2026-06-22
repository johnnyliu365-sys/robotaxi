# Logic_engine module

此資料夾是 B 機運算引擎與 Master Watchdog 的模組根目錄。

## Included

- `logic_engine.py`: B 機運算引擎。
- `watchdog_agent.py`: Master Watchdog，負責啟動與監控 `logic_engine.py`。
- `.env`: Logic Engine 環境設定。
- `.env.agent.local`: Telegram / Watchdog 本機環境設定。
- `last_processed_ts.txt`: A 機資料同步狀態。
- `reports_to_tg.txt`: Watchdog Telegram 轉發佇列。
- `taiwan_stations.geojson`: Logic Engine hub/station 特徵資料。
- `robotaxi_monitor.db`, `robotaxi_server.log`: 本機輔助觀測檔。
- `training_data`: junction 到原本根目錄資料夾。
- `demand_analysis`: junction 到原本根目錄資料夾，避免複製 10GB+ 的 `order_records.csv`。

## Run

建議從此資料夾執行：

```powershell
cd C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication\Logic_engine
python watchdog_agent.py
```

或直接執行：

```powershell
python C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication\Logic_engine\watchdog_agent.py
```

模組內的 `logic_engine.py` 與 `watchdog_agent.py` 已改成以此資料夾為基準讀取 env、狀態檔與資料夾。

