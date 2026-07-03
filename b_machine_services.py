import os
import socket
import subprocess
import time
from datetime import datetime

try:
    from dotenv import load_dotenv
    load_dotenv()
    load_dotenv(".env.agent.local", override=True)
except ImportError:
    pass

ROOT = r"C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\robotaxi_work\MyApplication"
DISPATCH = r"C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\dispatch_bot_saas"
PYTHON = os.path.join(ROOT, ".runtime", "Python311", "python.exe")
CLOUDFLARED = r"C:\Users\GameBoy\Documents\Codex\2026-05-08\new-chat\dispatch_bot_saas\tool\cloudflared-windows-amd64.exe"
ROBOTAXI_TUNNEL_CONFIG = r"C:\Users\GameBoy\.cloudflared\robotaxi-dev-b.yml"
DISPATCH_TUNNEL_CONFIG = r"C:\Users\GameBoy\.cloudflared\config.yml"
LOG_DIR = os.path.join(ROOT, "watchdog_logs")
LOG_FILE = os.path.join(LOG_DIR, "b_machine_startup.log")
KEEP_AWAKE_ENABLED = os.getenv("WATCHDOG_KEEP_AWAKE_ENABLED", "1").lower() in ("1", "true", "yes", "on")


def log(msg):
    os.makedirs(LOG_DIR, exist_ok=True)
    line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {msg}"
    print(line)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def port_open(port):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.5)
    try:
        return sock.connect_ex(("127.0.0.1", port)) == 0
    finally:
        sock.close()


def process_exists(pattern):
    cmd = [
        "powershell.exe",
        "-NoProfile",
        "-Command",
        "$p='" + pattern.replace("'", "''") + "'; "
        "Get-CimInstance Win32_Process | "
        "Where-Object { "
        "($_.CommandLine -as [string]) -like $p -and "
        "($_.CommandLine -as [string]) -notmatch 'Get-CimInstance Win32_Process' "
        "} | "
        "Select-Object -First 1 -ExpandProperty ProcessId"
    ]
    try:
        out = subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL, timeout=8)
        return bool(out.strip())
    except Exception:
        return False


def start(name, args, cwd, port=None, pattern=None):
    if port and port_open(port):
        log(f"{name} already listening on port {port}")
        return
    if pattern and process_exists(pattern):
        log(f"{name} already running")
        return
    exe = args[0]
    if not os.path.exists(exe) and not exe.lower().endswith(("powershell.exe", "cmd.exe")):
        log(f"WARN {name} executable missing: {exe}")
        return
    if not os.path.isdir(cwd):
        log(f"WARN {name} cwd missing: {cwd}")
        return
    log(f"Starting {name}")
    os.makedirs(LOG_DIR, exist_ok=True)
    safe_name = "".join(ch if ch.isalnum() else "_" for ch in name.lower()).strip("_")
    stdout_path = os.path.join(LOG_DIR, f"{safe_name}.out.log")
    stderr_path = os.path.join(LOG_DIR, f"{safe_name}.err.log")
    stdout_log = open(stdout_path, "a", encoding="utf-8", errors="replace", buffering=1)
    stderr_log = open(stderr_path, "a", encoding="utf-8", errors="replace", buffering=1)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    subprocess.Popen(args, cwd=cwd, stdin=subprocess.DEVNULL, stdout=stdout_log, stderr=stderr_log, env=env)
    log(f"{name} logs: {stdout_path}; {stderr_path}")


def main():
    log("B-machine service startup begin")
    start("Robotaxi Reciever API", [PYTHON, "Reciever.py"], ROOT, port=5000)
    start("Robotaxi map viewer", [PYTHON, "Reciever_Read.py"], ROOT, port=5001)
    start("Dispatch webhook backend", [PYTHON, "line_webhook_server.py"], DISPATCH, port=8080)
    start("Robotaxi dev Cloudflare tunnel", [CLOUDFLARED, "tunnel", "--config", ROBOTAXI_TUNNEL_CONFIG, "run", "robotaxi-dev-b"], os.path.dirname(CLOUDFLARED), pattern="*cloudflared*robotaxi-dev-b*")
    start("Dispatch Cloudflare tunnel", [CLOUDFLARED, "tunnel", "--config", DISPATCH_TUNNEL_CONFIG, "run", "dispatch-bot-saas"], os.path.dirname(CLOUDFLARED), pattern="*cloudflared*dispatch-bot-saas*")
    start("B-machine network watchdog agent", [PYTHON, "watchdog_agent.py"], ROOT, pattern="*python*watchdog_agent.py*")
    if KEEP_AWAKE_ENABLED:
        start("B-machine keep awake", ["powershell.exe", "-ExecutionPolicy", "Bypass", "-NoProfile", "-File", os.path.join(ROOT, "keep_awake.ps1")], ROOT, pattern="*powershell*keep_awake.ps1*")
    else:
        log("B-machine keep awake disabled by WATCHDOG_KEEP_AWAKE_ENABLED")
    time.sleep(2)
    for port in (5000, 5001, 8080, 8765):
        log(("OK" if port_open(port) else "WARN") + f" port {port} " + ("listening" if port_open(port) else "not listening"))
    log("B-machine service startup done")


if __name__ == "__main__":
    main()
