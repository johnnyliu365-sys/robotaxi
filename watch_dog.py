import subprocess
import time
import os
import sqlite3
import sys
import requests
import platform
import json
import socket
from datetime import datetime

try:
    from dotenv import load_dotenv
    load_dotenv()
    load_dotenv(".env.agent.local", override=False)
except ImportError:
    pass

# --- 配置 ---
TARGET_SCRIPT = "Reciever.py"
DB_PATH = "robotaxi_monitor.db"
REPORT_QUEUE = "reports_to_tg.txt"
HEARTBEAT_FILE = os.getenv("WATCHDOG_HEARTBEAT_FILE", "watchdog_heartbeat.json")
LATENCY_THRESHOLD = 600  # 10 分鐘無數據視為嚴重延遲 (考慮到 STATIONARY 模式)
CHECK_INTERVAL = 30
WATCHDOG_HEARTBEAT_INTERVAL = int(os.getenv("WATCHDOG_HEARTBEAT_INTERVAL", "1800"))
WATCHDOG_AGENT_HEARTBEAT_URL = os.getenv("WATCHDOG_AGENT_HEARTBEAT_URL", "").strip()
WATCHDOG_AGENT_HEARTBEAT_SECRET = os.getenv("WATCHDOG_AGENT_HEARTBEAT_SECRET", "").strip()
WATCHDOG_HEARTBEAT_NAME = os.getenv("WATCHDOG_HEARTBEAT_NAME", "A-machine Reciever Guard").strip()
LOCATION_LATENCY_ALERT_MODE = os.getenv("LOCATION_LATENCY_ALERT_MODE", "active").strip().lower()
NET_CHECK_INTERVAL = int(os.getenv("NET_CHECK_INTERVAL", "300"))
NET_RECOVERY_COOLDOWN = int(os.getenv("NET_RECOVERY_COOLDOWN", "900"))
NET_FAILURES_BEFORE_RECOVERY = int(os.getenv("NET_FAILURES_BEFORE_RECOVERY", "2"))
NETWORK_TEST_URLS = [
    url.strip()
    for url in os.getenv("NETWORK_TEST_URLS", "https://www.google.com").split(",")
    if url.strip()
]
NETWORK_ADAPTER_NAME = os.getenv("NETWORK_ADAPTER_NAME", "").strip()
WIFI_PROFILE_NAME = os.getenv("WIFI_PROFILE_NAME", "").strip()
ALLOW_NETWORK_ADAPTER_RESET = os.getenv("ALLOW_NETWORK_ADAPTER_RESET", "0").lower() in ("1", "true", "yes")
NETWORK_RESTART_SERVICES = [
    service.strip()
    for service in os.getenv("NETWORK_RESTART_SERVICES", "").split(",")
    if service.strip()
]
CLOUDFLARED_ENABLED = os.getenv("WATCHDOG_CLOUDFLARED_ENABLED", "1").lower() in ("1", "true", "yes", "on")
CLOUDFLARED_EXE = os.getenv("WATCHDOG_CLOUDFLARED_EXE", "cloudflared-windows-amd64.exe").strip()
CLOUDFLARED_CONFIG = os.getenv("WATCHDOG_CLOUDFLARED_CONFIG", r"C:\Users\asus\.cloudflared\robotaxi-api-a.yml").strip()
CLOUDFLARED_TUNNEL_NAME = os.getenv("WATCHDOG_CLOUDFLARED_TUNNEL_NAME", "robotaxi-api-a").strip()
KEEP_AWAKE_ENABLED = os.getenv("WATCHDOG_KEEP_AWAKE_ENABLED", "1").lower() in ("1", "true", "yes", "on")
KEEP_AWAKE_SCRIPT = os.getenv("WATCHDOG_KEEP_AWAKE_SCRIPT", "keep_awake.ps1").strip()
WATCHDOG_LOG_DIR = os.getenv("WATCHDOG_LOG_DIR", "watchdog_logs").strip()
BACKEND_HEALTH_INTERVAL = int(os.getenv("WATCHDOG_BACKEND_HEALTH_INTERVAL", "60"))
BACKEND_HEALTH_TIMEOUT = int(os.getenv("WATCHDOG_BACKEND_HEALTH_TIMEOUT", "8"))
LOCAL_CLIENT_CONFIG_URL = os.getenv("WATCHDOG_LOCAL_CLIENT_CONFIG_URL", "http://127.0.0.1:5000/client_config").strip()
PUBLIC_CLIENT_CONFIG_URL = os.getenv("WATCHDOG_PUBLIC_CLIENT_CONFIG_URL", "https://api.rtx-helper.uk/client_config").strip()
HEALTH_AUTH_CODE = os.getenv("WATCHDOG_HEALTH_AUTH_CODE", "TEST999").strip()
HEALTH_DEVICE_UID = os.getenv("WATCHDOG_HEALTH_DEVICE_UID", "9d5f467c17a2e498").strip()

def open_process_log(name):
    try:
        os.makedirs(WATCHDOG_LOG_DIR, exist_ok=True)
        path = os.path.join(WATCHDOG_LOG_DIR, f"{name}.log")
        return open(path, "a", encoding="utf-8", buffering=1)
    except Exception as e:
        print(f"[{datetime.now()}] open process log failed for {name}: {e}")
        return None

def start_managed_process(name, command):
    log_file = open_process_log(name)
    print(f"[{datetime.now()}] Starting {name}: {' '.join(command)}")
    try:
        return subprocess.Popen(
            command,
            stdout=log_file or subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            shell=False,
        )
    except Exception as e:
        if log_file:
            try:
                log_file.close()
            except Exception:
                pass
        print(f"[{datetime.now()}] start {name} failed: {e}")
        report_to_agent(f"WatchDog start {name} failed: {e}")
        return None

def ensure_process(name, process, start_func):
    if process is not None and process.poll() is None:
        return process
    exit_code = process.returncode if process is not None else "not_started"
    msg = f"{name} stopped (Exit Code: {exit_code}); restarting"
    print(f"[{datetime.now()}] {msg}")
    report_to_agent(msg)
    return start_func()

def stop_process(name, process, timeout=8):
    if process is None or process.poll() is not None:
        return
    print(f"[{datetime.now()}] Stopping {name} pid={process.pid}")
    try:
        process.terminate()
        process.wait(timeout=timeout)
    except Exception:
        try:
            process.kill()
        except Exception as e:
            print(f"[{datetime.now()}] kill {name} failed: {e}")

def restart_process(name, process, start_func):
    stop_process(name, process)
    time.sleep(2)
    return start_func()

def client_config_health(url):
    headers = {
        "X-Auth-Code": HEALTH_AUTH_CODE,
        "X-Device-Uid": HEALTH_DEVICE_UID,
    }
    try:
        res = requests.get(url, headers=headers, timeout=BACKEND_HEALTH_TIMEOUT)
        if res.status_code == 200:
            try:
                data = res.json()
            except Exception:
                return False, f"HTTP 200 non-json from {url}"
            if data.get("status") == "success":
                return True, "success"
            return False, f"HTTP 200 bad status from {url}: {str(data)[:160]}"
        return False, f"HTTP {res.status_code} from {url}: {res.text[:160]}"
    except Exception as e:
        return False, f"{url} failed: {e}"

def start_cloudflared():
    if not CLOUDFLARED_ENABLED:
        return None
    exe = CLOUDFLARED_EXE
    if not os.path.isabs(exe):
        exe = os.path.join(os.getcwd(), exe)
    if not os.path.exists(exe):
        print(f"[{datetime.now()}] cloudflared executable missing: {exe}")
        report_to_agent(f"cloudflared executable missing: {exe}")
        return None
    if not os.path.exists(CLOUDFLARED_CONFIG):
        print(f"[{datetime.now()}] cloudflared config missing: {CLOUDFLARED_CONFIG}")
        report_to_agent(f"cloudflared config missing: {CLOUDFLARED_CONFIG}")
        return None
    return start_managed_process(
        "cloudflared",
        [exe, "tunnel", "--config", CLOUDFLARED_CONFIG, "run", CLOUDFLARED_TUNNEL_NAME],
    )

def start_keep_awake():
    if not KEEP_AWAKE_ENABLED:
        return None
    script = KEEP_AWAKE_SCRIPT
    if not os.path.isabs(script):
        script = os.path.join(os.getcwd(), script)
    if not os.path.exists(script):
        print(f"[{datetime.now()}] keep_awake script missing: {script}")
        report_to_agent(f"keep_awake script missing: {script}")
        return None
    return start_managed_process(
        "keep_awake",
        ["powershell", "-ExecutionPolicy", "Bypass", "-NoProfile", "-File", script],
    )

def report_to_agent(message):
    """將消息寫入隊列供 Master Agent 轉發至 Telegram"""
    timestamp = datetime.now().strftime("%H:%M:%S")
    try:
        with open(REPORT_QUEUE, "a", encoding="utf-8") as f:
            f.write(f"[{timestamp}] {message}\n")
    except Exception as e:
        print(f"寫入報告隊列失敗: {e}")

def build_heartbeat_payload(process, net_failure_count):
    return {
        "source": WATCHDOG_HEARTBEAT_NAME,
        "host": socket.gethostname(),
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "target_script": TARGET_SCRIPT,
        "target_running": process.poll() is None if process else False,
        "target_pid": process.pid if process and process.poll() is None else None,
        "db_exists": os.path.exists(DB_PATH),
        "net_failure_count": net_failure_count,
        "location_latency_alert_mode": LOCATION_LATENCY_ALERT_MODE,
    }

def write_heartbeat_file(payload):
    try:
        with open(HEARTBEAT_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        return True, ""
    except Exception as e:
        return False, f"寫入 heartbeat 檔案失敗: {e}"

def post_heartbeat_to_agent(payload):
    if not WATCHDOG_AGENT_HEARTBEAT_URL:
        return True, "WATCHDOG_AGENT_HEARTBEAT_URL 未設定，僅寫入本地 heartbeat 檔"

    headers = {}
    if WATCHDOG_AGENT_HEARTBEAT_SECRET:
        headers["X-Robotaxi-Heartbeat-Secret"] = WATCHDOG_AGENT_HEARTBEAT_SECRET

    try:
        res = requests.post(WATCHDOG_AGENT_HEARTBEAT_URL, json=payload, headers=headers, timeout=10)
        if res.status_code >= 300:
            return False, f"heartbeat HTTP {res.status_code}: {res.text[:160]}"
        return True, "heartbeat delivered"
    except Exception as e:
        return False, f"heartbeat POST 失敗: {e}"

def send_heartbeat(process, net_failure_count):
    payload = build_heartbeat_payload(process, net_failure_count)
    file_ok, file_msg = write_heartbeat_file(payload)
    post_ok, post_msg = post_heartbeat_to_agent(payload)

    if not file_ok:
        print(f"[{datetime.now()}] {file_msg}")
    if not post_ok:
        print(f"[{datetime.now()}] {post_msg}")

    return file_ok and post_ok, post_msg if not post_ok else file_msg

def check_db_latency():
    if LOCATION_LATENCY_ALERT_MODE in ("0", "off", "false", "no", "disabled"):
        return None

    """檢查 Reciever 接收 APP 數據的延遲狀況"""
    if not os.path.exists(DB_PATH):
        return "資料庫檔案不存在，請檢查 Reciever 是否正確啟動"

    try:
        # 使用唯讀模式開啟以避免鎖定問題
        conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        cursor = conn.cursor()
        if LOCATION_LATENCY_ALERT_MODE == "active" and not is_tracking_probe_active(cursor):
            conn.close()
            return None
        # 檢查最後一筆定位日誌
        cursor.execute("SELECT timestamp FROM location_logs ORDER BY id DESC LIMIT 1")
        row = cursor.fetchone()
        conn.close()

        if row:
            last_ts = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
            diff = (datetime.now() - last_ts).total_seconds()
            if diff > LATENCY_THRESHOLD:
                return f"數據接收延遲嚴重！已有 {int(diff/60)} 分鐘未收到 APP 上傳點位。"
        else:
            return "資料庫中尚無定位日誌。"
    except Exception as e:
        return f"監控資料庫失敗: {e}"

def is_tracking_probe_active(cursor):
    """Only alert about stale location when the app-side probe is expected to upload."""
    try:
        cursor.execute("""
            SELECT message FROM system_logs
            WHERE tag = 'TRACKING_LOG'
            ORDER BY id DESC
            LIMIT 1
        """)
        row = cursor.fetchone()
    except sqlite3.Error:
        return False

    if not row:
        return False

    message = (row[0] or "").lower()
    inactive_markers = [
        "app task removed",
        "stop sensor/location upload",
        "location permission missing",
        "destroyed",
        "服務已關閉",
    ]
    return not any(marker in message for marker in inactive_markers)

def check_network():
    """檢測網路連通性"""
    for url in NETWORK_TEST_URLS:
        try:
            requests.get(url, timeout=5)
            return True
        except requests.RequestException:
            continue
    return False

def run_recovery_command(command, timeout=30):
    """執行單一修復命令，回傳是否成功與摘要。"""
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            shell=False
        )
        output = (result.stdout or result.stderr or "").strip().replace("\r", " ").replace("\n", " ")
        label = " ".join(command)
        if len(output) > 180:
            output = output[:180] + "..."
        return result.returncode == 0, f"{label} -> exit {result.returncode}" + (f" | {output}" if output else "")
    except Exception as e:
        return False, f"{' '.join(command)} -> failed: {e}"

def recover_network():
    """嘗試恢復網路。預設只做低風險修復；重啟網卡需明確開關。"""
    commands = []
    if platform.system().lower() == "windows":
        commands.append(["ipconfig", "/flushdns"])
        if ALLOW_NETWORK_ADAPTER_RESET and NETWORK_ADAPTER_NAME:
            commands.append(["netsh", "interface", "set", "interface", f"name={NETWORK_ADAPTER_NAME}", "admin=disabled"])
            commands.append(["netsh", "interface", "set", "interface", f"name={NETWORK_ADAPTER_NAME}", "admin=enabled"])
        if WIFI_PROFILE_NAME and NETWORK_ADAPTER_NAME:
            commands.append(["netsh", "wlan", "connect", f"name={WIFI_PROFILE_NAME}", f"ssid={WIFI_PROFILE_NAME}", f"interface={NETWORK_ADAPTER_NAME}"])
        commands.append(["ipconfig", "/renew"])
        for service in NETWORK_RESTART_SERVICES:
            commands.append([
                "powershell",
                "-NoProfile",
                "-Command",
                f"Restart-Service -Name '{service}' -Force"
            ])
    else:
        commands.append(["sh", "-c", "command -v systemctl >/dev/null && systemctl restart NetworkManager || true"])

    results = []
    for command in commands:
        print(f"[{datetime.now()}] Network recovery command: {' '.join(command)}")
        ok, summary = run_recovery_command(command)
        print(f"[{datetime.now()}] {summary}")
        results.append(("✅" if ok else "⚠️") + " " + summary)
        if command[:4] == ["netsh", "interface", "set", "interface"]:
            time.sleep(5)
        if command[:3] == ["netsh", "wlan", "connect"]:
            time.sleep(10)

    time.sleep(5)
    recovered = check_network()
    print(f"[{datetime.now()}] Network recovery final status: {'recovered' if recovered else 'still offline'}")
    return recovered, "\n".join(results[-6:])

def start_reciever():
    print(f"[{datetime.now()}] 🔄 正在啟動數據中心 {TARGET_SCRIPT}...")
    return subprocess.Popen([sys.executable, TARGET_SCRIPT])

def main():
    print("═"*50)
    print("  Robotaxi WatchDog (Reciever Guard) 啟動")
    print(f"  監控對象: {TARGET_SCRIPT}")
    print(f"  延遲閾值: {LATENCY_THRESHOLD}s")
    print(f"  Heartbeat: 每 {WATCHDOG_HEARTBEAT_INTERVAL}s 回報")
    print(f"  Heartbeat URL: {WATCHDOG_AGENT_HEARTBEAT_URL or '(未設定，僅寫入本地檔)'}")
    print("═"*50)

    process = start_reciever()
    cloudflared_process = start_cloudflared()
    keep_awake_process = start_keep_awake()
    report_to_agent("🛡️ WatchDog 已就緒，正在守護 Reciever 數據流...")
    net_failure_count = 0
    last_recovery_attempt = 0
    last_net_check = 0
    last_heartbeat = 0
    last_backend_health = 0

    while True:
        try:
            # 1. 監控 Reciever 存活狀態
            if process.poll() is not None:
                exit_code = process.returncode
                msg = f"🚨 *Reciever 停止運行* (Exit Code: {exit_code})\n🔄 正在執行自動恢復程式..."
                print(msg)
                report_to_agent(msg)
                process = start_reciever()
                time.sleep(5)
                if process.poll() is None:
                    report_to_agent("✅ Reciever 已重啟並恢復監聽 (Port 5000)")

            # 1b. Keep public gateway and anti-sleep helper alive.
            if CLOUDFLARED_ENABLED:
                cloudflared_process = ensure_process("cloudflared", cloudflared_process, start_cloudflared)
            if KEEP_AWAKE_ENABLED:
                keep_awake_process = ensure_process("keep_awake", keep_awake_process, start_keep_awake)

            now = time.time()
            if now - last_backend_health > BACKEND_HEALTH_INTERVAL:
                local_ok, local_msg = client_config_health(LOCAL_CLIENT_CONFIG_URL)
                if not local_ok:
                    report_to_agent(f"WatchDog local /client_config unhealthy; restarting Reciever\n{local_msg}")
                    print(f"[{datetime.now()}] local /client_config unhealthy: {local_msg}")
                    process = restart_process("Reciever", process, start_reciever)
                    time.sleep(5)
                elif CLOUDFLARED_ENABLED and PUBLIC_CLIENT_CONFIG_URL:
                    public_ok, public_msg = client_config_health(PUBLIC_CLIENT_CONFIG_URL)
                    if not public_ok:
                        report_to_agent(f"WatchDog public /client_config unhealthy; restarting cloudflared\n{public_msg}")
                        print(f"[{datetime.now()}] public /client_config unhealthy: {public_msg}")
                        cloudflared_process = restart_process("cloudflared", cloudflared_process, start_cloudflared)
                last_backend_health = time.time()

            # 2. 檢測數據傳輸延遲
            latency_msg = check_db_latency()
            if latency_msg and "數據接收延遲嚴重" in latency_msg:
                print(f"[{datetime.now()}] {latency_msg}")
                report_to_agent(f"⏳ {latency_msg}")

            # 3. 監控網路狀態並重連
            now = time.time()
            if now - last_net_check > NET_CHECK_INTERVAL:
                if not check_network():
                    net_failure_count += 1
                    print(f"[{datetime.now()}] ⚠️ 偵測到斷網，嘗試執行自動重連...")
                    report_to_agent(f"⚠️ WatchDog 偵測到網路斷線 ({net_failure_count}/{NET_FAILURES_BEFORE_RECOVERY})")
                    if (
                        net_failure_count >= NET_FAILURES_BEFORE_RECOVERY
                        and now - last_recovery_attempt > NET_RECOVERY_COOLDOWN
                    ):
                        last_recovery_attempt = now
                        print(f"[{datetime.now()}] 🔄 開始執行網路自動修復")
                        recovered, recovery_log = recover_network()
                        if recovered:
                            net_failure_count = 0
                            report_to_agent(f"✅ WatchDog 網路已恢復\n{recovery_log}")
                        else:
                            report_to_agent(f"❌ WatchDog 網路修復後仍失敗\n{recovery_log}")
                else:
                    if net_failure_count:
                        report_to_agent("✅ WatchDog 網路已自行恢復")
                    net_failure_count = 0
                last_net_check = now

            # 4. 定期向 Master Watchdog Agent 回報 A 機守衛仍在工作
            if now - last_heartbeat > WATCHDOG_HEARTBEAT_INTERVAL:
                ok, heartbeat_msg = send_heartbeat(process, net_failure_count)
                if ok:
                    print(f"[{datetime.now()}] WatchDog heartbeat sent")
                else:
                    print(f"[{datetime.now()}] WatchDog heartbeat failed: {heartbeat_msg}")
                last_heartbeat = now

        except Exception as e:
            print(f"WatchDog 循環異常: {e}")

        time.sleep(CHECK_INTERVAL)

if __name__ == "__main__":
    main()
