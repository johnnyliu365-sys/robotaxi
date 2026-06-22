# WatchDog Heartbeat

## Goal

A 機可能自行重開機或 `watch_dog.py` 停止時，B 機 `watchdog_agent.py` 必須能發現 A 機守衛沒有回報，並透過 Telegram 通知管理者查看 A 機。

## Behavior

- A 機 `watch_dog.py` 每 30 分鐘送出一次 heartbeat。
- B 機 `watchdog_agent.py` 接收 heartbeat。
- B 機超過 40 分鐘未收到 heartbeat 時，透過 Telegram 發送告警。
- heartbeat 恢復後，B 機會發送恢復通知。
- `/status` 會顯示 A 機 WatchDog 最後回報時間與 Reciever 狀態。

## B Machine Settings

在 B 機 `.env.agent.local` 加入：

```text
SLAVE_HEARTBEAT_ENABLED=1
SLAVE_HEARTBEAT_HOST=0.0.0.0
SLAVE_HEARTBEAT_PORT=8765
SLAVE_HEARTBEAT_PATH=/watchdog_heartbeat
SLAVE_HEARTBEAT_TIMEOUT=2400
SLAVE_HEARTBEAT_ALERT_COOLDOWN=1800
SLAVE_HEARTBEAT_SECRET=replace_with_shared_secret
```

然後啟動：

```powershell
python watchdog_agent.py
```

如果 Windows 防火牆阻擋，需允許 B 機 TCP 8765 只對 Tailscale 網段或 A 機 Tailscale IP 開放。

## A Machine Settings

在 A 機 `.env.agent.local` 加入：

```text
WATCHDOG_HEARTBEAT_INTERVAL=1800
WATCHDOG_AGENT_HEARTBEAT_URL=http://B_MACHINE_TAILSCALE_IP:8765/watchdog_heartbeat
WATCHDOG_AGENT_HEARTBEAT_SECRET=replace_with_shared_secret
WATCHDOG_HEARTBEAT_NAME=A-machine Reciever Guard
```

然後啟動：

```powershell
python watch_dog.py
```

`WATCHDOG_AGENT_HEARTBEAT_SECRET` 必須與 B 機 `SLAVE_HEARTBEAT_SECRET` 相同。

## Local Fallback

`watch_dog.py` 每次 heartbeat 都會同步寫入：

```text
watchdog_heartbeat.json
```

如果兩支 watchdog 在同一資料夾或共享資料夾運作，`watchdog_agent.py` 也會讀取這個檔案作為 fallback。

## Telegram Alert

逾時訊息會包含：

- 最後回報時間
- 逾時分鐘數
- A 機來源名稱
- 建議檢查 A 機是否重開機、`watch_dog.py` 是否停止、Tailscale/網路是否中斷
