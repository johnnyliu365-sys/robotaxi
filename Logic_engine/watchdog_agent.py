import subprocess
import time
import os
import requests
import sys
import platform
import json
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

def module_path(path):
    return path if os.path.isabs(path) else os.path.join(BASE_DIR, path)

# --- 安全載入 dotenv ---
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE_DIR, ".env"))
    load_dotenv(os.path.join(BASE_DIR, ".env.agent.local"), override=False)
except ImportError:
    pass

# --- 配置 ---
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
TARGET_SCRIPT = module_path(os.getenv("LOGIC_ENGINE_SCRIPT", "logic_engine.py"))
REPORT_QUEUE = module_path(os.getenv("REPORT_QUEUE", "reports_to_tg.txt"))
CHECK_INTERVAL = 15
SLAVE_HEARTBEAT_FILE = module_path(os.getenv("SLAVE_HEARTBEAT_FILE", "watchdog_heartbeat.json"))
SLAVE_HEARTBEAT_ENABLED = os.getenv("SLAVE_HEARTBEAT_ENABLED", "1").strip().lower() not in ("0", "false", "no", "off")
SLAVE_HEARTBEAT_HOST = os.getenv("SLAVE_HEARTBEAT_HOST", "0.0.0.0").strip()
SLAVE_HEARTBEAT_PORT = int(os.getenv("SLAVE_HEARTBEAT_PORT", "8765"))
SLAVE_HEARTBEAT_PATH = os.getenv("SLAVE_HEARTBEAT_PATH", "/watchdog_heartbeat").strip()
SLAVE_HEARTBEAT_TIMEOUT = int(os.getenv("SLAVE_HEARTBEAT_TIMEOUT", "2400"))
SLAVE_HEARTBEAT_ALERT_COOLDOWN = int(os.getenv("SLAVE_HEARTBEAT_ALERT_COOLDOWN", "1800"))
SLAVE_HEARTBEAT_SECRET = os.getenv("SLAVE_HEARTBEAT_SECRET", "").strip()
NET_CHECK_INTERVAL = int(os.getenv("NET_CHECK_INTERVAL", "300"))  # 預設 5 分鐘檢測一次網路
NET_RECOVERY_COOLDOWN = int(os.getenv("NET_RECOVERY_COOLDOWN", "900"))
NET_FAILURES_BEFORE_RECOVERY = int(os.getenv("NET_FAILURES_BEFORE_RECOVERY", "2"))
NETWORK_TEST_URLS = [
    url.strip()
    for url in os.getenv("NETWORK_TEST_URLS", "https://www.google.com,https://api.telegram.org").split(",")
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
slave_heartbeat_lock = threading.Lock()
slave_heartbeat_state = {
    "last_seen": None,
    "last_payload": None,
    "last_file_mtime": 0,
    "missing_alert_active": False,
    "last_alert_at": 0,
}

def send_tg_msg(message):
    if not TOKEN or not CHAT_ID:
        print(f"[Console Log] {message}")
        return False
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    try:
        res = requests.post(url, json={"chat_id": CHAT_ID, "text": message, "parse_mode": "Markdown"}, timeout=5)
        if res.status_code >= 300:
            print(f"Telegram send failed: HTTP {res.status_code} {res.text[:160]}")
            return False
        return True
    except Exception as e:
        print(f"Telegram send failed: {e}")
        return False

def update_slave_heartbeat(payload):
    now = time.time()
    with slave_heartbeat_lock:
        was_missing = slave_heartbeat_state["missing_alert_active"]
        slave_heartbeat_state["last_seen"] = now
        slave_heartbeat_state["last_payload"] = payload
        slave_heartbeat_state["missing_alert_active"] = False
    return was_missing

class SlaveHeartbeatHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != SLAVE_HEARTBEAT_PATH:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"not found")
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0

        if length <= 0 or length > 65536:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"bad request")
            return

        body = self.rfile.read(length)
        try:
            payload = json.loads(body.decode("utf-8"))
        except Exception:
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b"invalid json")
            return

        if SLAVE_HEARTBEAT_SECRET:
            header_secret = self.headers.get("X-Robotaxi-Heartbeat-Secret", "")
            if header_secret != SLAVE_HEARTBEAT_SECRET:
                self.send_response(403)
                self.end_headers()
                self.wfile.write(b"forbidden")
                return

        was_missing = update_slave_heartbeat(payload)
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")
        if was_missing:
            send_tg_msg(f"✅ *A 機 WatchDog heartbeat 已恢復*\n來源: `{payload.get('source', 'unknown')}`\n時間: `{payload.get('timestamp', '')}`")

    def log_message(self, format, *args):
        return

def start_slave_heartbeat_server():
    if not SLAVE_HEARTBEAT_ENABLED:
        return None

    try:
        server = HTTPServer((SLAVE_HEARTBEAT_HOST, SLAVE_HEARTBEAT_PORT), SlaveHeartbeatHandler)
    except OSError as e:
        print(f"Slave heartbeat server start failed: {e}")
        send_tg_msg(f"⚠️ *Master 無法啟動 A 機 heartbeat 接收器*\n`{e}`")
        return None

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(f"  A 機 Heartbeat 接收器: http://{SLAVE_HEARTBEAT_HOST}:{SLAVE_HEARTBEAT_PORT}{SLAVE_HEARTBEAT_PATH}")
    return server

def load_slave_heartbeat_file_if_updated():
    if not os.path.exists(SLAVE_HEARTBEAT_FILE):
        return

    try:
        mtime = os.path.getmtime(SLAVE_HEARTBEAT_FILE)
        with slave_heartbeat_lock:
            if mtime <= slave_heartbeat_state["last_file_mtime"]:
                return
            slave_heartbeat_state["last_file_mtime"] = mtime
        with open(SLAVE_HEARTBEAT_FILE, "r", encoding="utf-8") as f:
            payload = json.load(f)
        update_slave_heartbeat(payload)
    except Exception as e:
        print(f"讀取 slave heartbeat 檔案失敗: {e}")

def get_slave_heartbeat_snapshot():
    with slave_heartbeat_lock:
        return {
            "last_seen": slave_heartbeat_state["last_seen"],
            "last_payload": slave_heartbeat_state["last_payload"],
            "missing_alert_active": slave_heartbeat_state["missing_alert_active"],
            "last_alert_at": slave_heartbeat_state["last_alert_at"],
        }

def check_slave_heartbeat(agent_started_at):
    if not SLAVE_HEARTBEAT_ENABLED:
        return

    load_slave_heartbeat_file_if_updated()
    now = time.time()
    snapshot = get_slave_heartbeat_snapshot()
    last_seen = snapshot["last_seen"]
    baseline = last_seen if last_seen is not None else agent_started_at
    age = now - baseline
    if age <= SLAVE_HEARTBEAT_TIMEOUT:
        return

    should_alert = (
        not snapshot["missing_alert_active"]
        or now - snapshot["last_alert_at"] > SLAVE_HEARTBEAT_ALERT_COOLDOWN
    )
    if not should_alert:
        return

    payload = snapshot["last_payload"] or {}
    last_seen_text = (
        datetime.fromtimestamp(last_seen).strftime("%Y-%m-%d %H:%M:%S")
        if last_seen is not None
        else "尚未收到"
    )
    source = payload.get("source", "A-machine WatchDog")
    message = (
        "🚨 *A 機 WatchDog heartbeat 逾時*\n"
        f"來源: `{source}`\n"
        f"最後回報: `{last_seen_text}`\n"
        f"逾時: `{int(age / 60)} 分鐘`\n"
        "請查看 A 機是否重開機、watch_dog.py 是否停止、Tailscale/網路是否中斷。"
    )
    send_tg_msg(message)
    with slave_heartbeat_lock:
        slave_heartbeat_state["missing_alert_active"] = True
        slave_heartbeat_state["last_alert_at"] = now

def format_slave_heartbeat_status():
    load_slave_heartbeat_file_if_updated()
    snapshot = get_slave_heartbeat_snapshot()
    last_seen = snapshot["last_seen"]
    payload = snapshot["last_payload"] or {}
    if last_seen is None:
        return "A 機 WatchDog: 尚未收到 heartbeat"

    age_seconds = int(time.time() - last_seen)
    status = "🟢 正常" if age_seconds <= SLAVE_HEARTBEAT_TIMEOUT else "🔴 逾時"
    return (
        f"A 機 WatchDog: {status}\n"
        f"最後回報: {datetime.fromtimestamp(last_seen).strftime('%Y-%m-%d %H:%M:%S')}\n"
        f"距今: {int(age_seconds / 60)} 分鐘\n"
        f"來源: {payload.get('source', 'unknown')}\n"
        f"Reciever: {'🟢 運行' if payload.get('target_running') else '🔴 停止或未知'}"
    )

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

def get_tg_updates(offset=None):
    if not TOKEN: return []
    url = f"https://api.telegram.org/bot{TOKEN}/getUpdates"
    try:
        res = requests.get(url, params={"offset": offset, "timeout": 5}, timeout=10).json()
        return res.get("result", [])
    except:
        return []

def normalize_tg_command(text):
    """支援 /status、/status@BotName 以及前後空白。"""
    command = text.strip().split()[0].lower()
    if "@" in command:
        command = command.split("@", 1)[0]
    return command

def start_logic_engine():
    print(f"[{datetime.now()}] 🔄 正在啟動運算引擎 {TARGET_SCRIPT}...")
    return subprocess.Popen([sys.executable, TARGET_SCRIPT], cwd=BASE_DIR)

def main():
    print("═"*50)
    print("  Robotaxi Master Watchdog Agent 啟動")
    print(f"  核心監控: {TARGET_SCRIPT}")
    print("═"*50)

    process = start_logic_engine()
    print(f"  網路巡檢: 每 {NET_CHECK_INTERVAL} 秒一次")
    print(f"  斷線修復門檻: {NET_FAILURES_BEFORE_RECOVERY} 次")
    print(f"  Wi-Fi 介面: {NETWORK_ADAPTER_NAME or '(未設定)'}")
    print(f"  Wi-Fi Profile: {WIFI_PROFILE_NAME or '(未設定)'}")
    print(f"  重啟網卡: {'啟用' if ALLOW_NETWORK_ADAPTER_RESET else '停用'}")
    print(f"  重啟服務: {', '.join(NETWORK_RESTART_SERVICES) if NETWORK_RESTART_SERVICES else '(未設定)'}")
    heartbeat_server = start_slave_heartbeat_server()
    send_tg_msg(
        f"🚀 *Master Watchdog Agent 啟動*\n"
        f"監控對象: `{TARGET_SCRIPT}`\n"
        f"網路巡檢: 每 {NET_CHECK_INTERVAL} 秒一次\n"
        f"A 機 heartbeat 逾時門檻: `{int(SLAVE_HEARTBEAT_TIMEOUT / 60)} 分鐘`"
    )

    last_net_check = 0
    net_failure_count = 0
    last_recovery_attempt = 0
    last_update_id = None
    agent_started_at = time.time()

    if not os.path.exists(REPORT_QUEUE):
        open(REPORT_QUEUE, 'w').close()

    while True:
        try:
            # 1. 監控 logic_engine 存活
            if process.poll() is not None:
                exit_code = process.returncode
                msg = f"❌ *Logic Engine 崩潰* (代碼: {exit_code})\n🔄 正在嘗試自動恢復..."
                print(msg)
                send_tg_msg(msg)
                process = start_logic_engine()
                time.sleep(5)
                if process.poll() is None:
                    send_tg_msg("✅ Logic Engine 已恢復運行")

            # 2. 定期檢測網路
            now = time.time()
            if now - last_net_check > NET_CHECK_INTERVAL:
                if not check_network():
                    net_failure_count += 1
                    print(f"[{datetime.now()}] ⚠️ 偵測到網路斷線")
                    send_tg_msg(f"⚠️ *Master 偵測到網路斷線* ({net_failure_count}/{NET_FAILURES_BEFORE_RECOVERY})")
                    if (
                        net_failure_count >= NET_FAILURES_BEFORE_RECOVERY
                        and now - last_recovery_attempt > NET_RECOVERY_COOLDOWN
                    ):
                        last_recovery_attempt = now
                        print(f"[{datetime.now()}] 🔄 開始執行網路自動修復")
                        send_tg_msg("🔄 Master 正在執行網路自動修復...")
                        recovered, recovery_log = recover_network()
                        if recovered:
                            net_failure_count = 0
                            send_tg_msg(f"✅ Master 網路已恢復\n```text\n{recovery_log}\n```")
                        else:
                            send_tg_msg(f"❌ Master 網路修復後仍失敗\n```text\n{recovery_log}\n```")
                else:
                    if net_failure_count:
                        send_tg_msg("✅ Master 網路已自行恢復")
                    net_failure_count = 0
                last_net_check = now

            # 3. 檢查 A 機 WatchDog heartbeat 是否逾時
            check_slave_heartbeat(agent_started_at)

            # 4. 讀取並轉發來自 watch_dog.py 的報告
            if os.path.exists(REPORT_QUEUE) and os.path.getsize(REPORT_QUEUE) > 0:
                with open(REPORT_QUEUE, "r", encoding="utf-8") as f:
                    reports = f.readlines()

                if reports:
                    for r in reports:
                        if r.strip():
                            send_tg_msg(f"📢 *來自 WatchDog 的報告*:\n{r.strip()}")
                    open(REPORT_QUEUE, "w").close() # 清空隊列

            # 5. Telegram 遠端指令
            updates = get_tg_updates(last_update_id)
            for update in updates:
                last_update_id = update["update_id"] + 1
                if "message" in update and "text" in update["message"]:
                    cmd = normalize_tg_command(update["message"]["text"])
                    if cmd == "/restart":
                        send_tg_msg("🔄 收到指令：強制重啟 Logic Engine...")
                        process.terminate()
                        process.wait()
                        process = start_logic_engine()
                        send_tg_msg("✅ 強制重啟完成")
                    elif cmd == "/status":
                        status = "🟢 正常" if process.poll() is None else "🔴 停止"
                        net_status = "🟢 正常" if check_network() else "🔴 異常"
                        slave_status = format_slave_heartbeat_status()
                        send_tg_msg(f"📊 *系統狀態回報*\nLogic Engine: {status}\n網路檢測: {net_status}\n{slave_status}\n時間: {datetime.now().strftime('%H:%M:%S')}")
                    elif cmd == "/recover_network":
                        send_tg_msg("🔄 收到指令：手動執行網路修復...")
                        recovered, recovery_log = recover_network()
                        result = "✅ 已恢復" if recovered else "❌ 仍未恢復"
                        send_tg_msg(f"{result}\n```text\n{recovery_log}\n```")

        except Exception as e:
            print(f"Agent Loop Error: {e}")

        time.sleep(CHECK_INTERVAL)

if __name__ == "__main__":
    main()
