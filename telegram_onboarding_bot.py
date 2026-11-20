import json
import os
import re
import secrets
import sqlite3
import time
import urllib.error
import urllib.request
from collections.abc import Collection
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Set


BASE_DIR = Path(__file__).resolve().parent
ENV_FILES = [
    BASE_DIR / ".env.onboarding.local",
    BASE_DIR / ".env.agent.local",
    BASE_DIR / ".env",
]


def load_local_env():
    for path in ENV_FILES:
        if not path.exists():
            continue
        for raw_line in path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


load_local_env()

BOT_TOKEN = os.getenv("ONBOARDING_BOT_TOKEN", "").strip()
TELEGRAM_USER_ID_RE = re.compile(r"^[1-9]\d{0,19}$")
TELEGRAM_CHAT_ID_RE = re.compile(r"^-?\d{1,20}$")


def _parse_telegram_ids(raw_value: Optional[str], identifier_pattern: re.Pattern[str]) -> Set[str]:
    if not raw_value:
        return set()
    return {
        item
        for item in (part.strip() for part in raw_value.split(","))
        if identifier_pattern.fullmatch(item)
    }


def parse_telegram_user_ids(raw_value: Optional[str]) -> Set[str]:
    return _parse_telegram_ids(raw_value, TELEGRAM_USER_ID_RE)


def parse_telegram_chat_ids(raw_value: Optional[str]) -> Set[str]:
    return _parse_telegram_ids(raw_value, TELEGRAM_CHAT_ID_RE)


OWNER_USER_IDS = parse_telegram_user_ids(
    os.getenv("OWNER_TELEGRAM_USER_IDS", os.getenv("OWNER_TELEGRAM_USER_ID", ""))
)
OWNER_NOTIFICATION_CHAT_IDS = parse_telegram_chat_ids(
    os.getenv("OWNER_TELEGRAM_CHAT_ID", os.getenv("TELEGRAM_CHAT_ID", ""))
)
OWNER_TELEGRAM_USERNAME = os.getenv("OWNER_TELEGRAM_USERNAME", "").strip().lstrip("@")
OWNER_DIRECT_URL = os.getenv("OWNER_TELEGRAM_URL", "").strip()
if not OWNER_DIRECT_URL and OWNER_TELEGRAM_USERNAME:
    OWNER_DIRECT_URL = f"https://t.me/{OWNER_TELEGRAM_USERNAME}"
DB_NAME = os.getenv("DB_NAME", str(BASE_DIR / "robotaxi_monitor.db"))
APK_DOWNLOAD_URL = os.getenv("APK_DOWNLOAD_URL", "").strip()
TOKEN_PREFIX = re.sub(r"[^A-Z0-9]", "", os.getenv("ONBOARDING_TOKEN_PREFIX", "RT").upper())[:8]
TOKEN_LENGTH = max(8, min(24, int(os.getenv("ONBOARDING_TOKEN_LENGTH", "12"))))
VERIFY_API_URL = os.getenv("ONBOARDING_VERIFY_API_URL", "").strip()
VERIFY_API_TOKEN = os.getenv("ONBOARDING_VERIFY_API_TOKEN", "").strip()
VERIFY_STRICT = os.getenv("ONBOARDING_VERIFY_STRICT", "0").lower() in ("1", "true", "yes")
TRIAL_DAYS = max(1, min(30, int(os.getenv("ONBOARDING_TRIAL_DAYS", "7"))))
TEST_TOKEN_DAYS = max(1, min(365, int(os.getenv("ONBOARDING_TEST_TOKEN_DAYS", "14"))))
FORMAL_TOKEN_DAYS = max(1, min(1095, int(os.getenv("ONBOARDING_FORMAL_TOKEN_DAYS", "180"))))

PAYMENT_LAST5_RE = re.compile(r"^\d{5}$")
AUTH_CODE_RE = re.compile(r"^[A-Z0-9]{4,32}$")
OWNER_TEST_TOKEN_RE = re.compile(r"^/?testtoken(?:\s+(.{1,80}))?$", re.IGNORECASE)
OWNER_APPROVE_RE = re.compile(r"^/?approve\s+(\d{5})$", re.IGNORECASE)
OWNER_REVOKE_RE = re.compile(r"^/?revoke(?:\s+|\()([A-Z0-9]{4,32})\)?$", re.IGNORECASE)
OWNER_DELETE_RE = re.compile(r"^/?delete(?:\s+|\()([A-Z0-9]{4,32})\)?$", re.IGNORECASE)
OWNER_PAID_RE = re.compile(r"^/?paid\s+([A-Z0-9]{4,32})$", re.IGNORECASE)
OWNER_PRO_RE = re.compile(r"^/?(?:pro|premium)\s+([A-Z0-9]{4,32})$", re.IGNORECASE)
OWNER_BASIC_RE = re.compile(r"^/?(?:basic|unpro)\s+([A-Z0-9]{4,32})$", re.IGNORECASE)
OWNER_EXTEND_RE = re.compile(r"^/?(?:extend|renew|延長)\s+([A-Z0-9]{4,32})\s+(\d{1,3})$", re.IGNORECASE)
OWNER_CONTROL_RE = re.compile(r"^/?(observe|disable|enable)\s+([A-Z0-9]{4,32})$", re.IGNORECASE)
OWNER_REPLY_RE = re.compile(r"^/?reply(?:@[A-Za-z0-9_]+)?\s+(-?\d+)\s+(.{1,3500})$", re.IGNORECASE | re.DOTALL)
TELEGRAM_TEXT_LIMIT = 3600
START_GUIDE_PATH = BASE_DIR / "docs" / "ONBOARDING_START.md"
DRIVER_GUIDE_PATH = BASE_DIR / "docs" / "DRIVER_APP_SETUP_GUIDE.md"
API_GUIDE_TEXT_PATH = BASE_DIR / "docs" / "GOOGLE_MAPS_API_SETUP_TEXT.md"
API_GUIDE_PDF_FILENAME = Path(os.getenv("API_GUIDE_PDF_PATH", "Google_Maps_API.pdf").strip() or "Google_Maps_API.pdf").name
API_GUIDE_PDF_PATH = BASE_DIR / API_GUIDE_PDF_FILENAME


def validate_startup_configuration(bot_token: str, owner_user_ids: Collection[str]) -> None:
    if not bot_token.strip():
        raise SystemExit(
            "Missing ONBOARDING_BOT_TOKEN. Create .env.onboarding.local from .env.onboarding.local.example."
        )
    if not owner_user_ids:
        raise SystemExit("Missing OWNER_TELEGRAM_USER_IDS.")


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_NAME, timeout=30)
    try:
        conn.row_factory = sqlite3.Row
        yield conn
    finally:
        conn.close()


def now_text():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def trial_expires_at_text(days=None):
    trial_days = TRIAL_DAYS if days is None else max(1, min(365, int(days)))
    return (datetime.now() + timedelta(days=trial_days)).strftime("%Y-%m-%d %H:%M:%S")


def expires_at_text(days):
    valid_days = max(1, min(1095, int(days)))
    return (datetime.now() + timedelta(days=valid_days)).strftime("%Y-%m-%d %H:%M:%S")


def formal_expires_at_text():
    return expires_at_text(FORMAL_TOKEN_DAYS)


def parse_db_datetime(value):
    if not value:
        return None
    try:
        return datetime.strptime(str(value), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def extend_expires_at_text(current_expires_at, days):
    valid_days = max(1, min(1095, int(days)))
    base = datetime.now()
    current = parse_db_datetime(current_expires_at)
    if current and current > base:
        base = current
    return (base + timedelta(days=valid_days)).strftime("%Y-%m-%d %H:%M:%S")


def init_db():
    with get_db() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS client_tokens (
            auth_code TEXT PRIMARY KEY,
            role TEXT NOT NULL DEFAULT 'driver',
            display_name TEXT,
            is_active INTEGER DEFAULT 1,
            can_upload INTEGER DEFAULT 1,
            can_debug INTEGER DEFAULT 0,
            automation_enabled INTEGER DEFAULT 1,
            observe_only INTEGER DEFAULT 0,
            premium_enabled INTEGER DEFAULT 0,
            expires_at DATETIME,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            note TEXT
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS client_devices (
            auth_code TEXT PRIMARY KEY,
            device_uid TEXT NOT NULL,
            first_seen DATETIME DEFAULT CURRENT_TIMESTAMP,
            last_seen DATETIME DEFAULT CURRENT_TIMESTAMP,
            last_ip TEXT,
            app_version TEXT,
            app_version_code INTEGER,
            app_build_type TEXT,
            is_active INTEGER DEFAULT 1
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS bot_applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            telegram_user_id TEXT NOT NULL,
            telegram_chat_id TEXT NOT NULL,
            telegram_username TEXT,
            full_name TEXT,
            payment_last5 TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            verify_status TEXT,
            verify_message TEXT,
            issued_token TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            approved_at DATETIME,
            rejected_at DATETIME,
            reviewer_chat_id TEXT,
            note TEXT
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS bot_user_states (
            telegram_user_id TEXT PRIMARY KEY,
            telegram_chat_id TEXT NOT NULL,
            state TEXT NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS bot_state (
            key TEXT PRIMARY KEY,
            value TEXT
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS bot_approved_last5 (
            payment_last5 TEXT PRIMARY KEY,
            owner_chat_id TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            note TEXT
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS blocked_auth_codes (
            auth_code TEXT PRIMARY KEY,
            reason TEXT,
            first_seen_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            last_seen_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            last_ip TEXT,
            hit_count INTEGER DEFAULT 1,
            note TEXT
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS token_security_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            auth_code TEXT,
            device_uid TEXT,
            ip TEXT,
            event_type TEXT,
            endpoint TEXT,
            method TEXT,
            message TEXT,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )""")
        token_cols = [
            ("automation_enabled", "INTEGER DEFAULT 1"),
            ("observe_only", "INTEGER DEFAULT 0"),
            ("premium_enabled", "INTEGER DEFAULT 0")
        ]
        existing_token_cols = [row[1] for row in conn.execute("PRAGMA table_info(client_tokens)").fetchall()]
        for col_name, col_type in token_cols:
            if col_name not in existing_token_cols:
                conn.execute(f"ALTER TABLE client_tokens ADD COLUMN {col_name} {col_type}")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_bot_app_user_status ON bot_applications (telegram_user_id, status)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_bot_app_status_created ON bot_applications (status, created_at)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_bot_app_last5_status ON bot_applications (payment_last5, status)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_token_security_events_auth ON token_security_events (auth_code, created_at)")
        conn.commit()


def tg_api(method, payload=None, timeout=20):
    if not BOT_TOKEN:
        raise RuntimeError("Missing ONBOARDING_BOT_TOKEN")
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    data = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = response.read().decode("utf-8", errors="replace")
        result = json.loads(body)
        if not result.get("ok"):
            raise RuntimeError(f"Telegram API {method} failed: {body[:300]}")
        return result


def send_message(chat_id, text, reply_markup=None):
    payload = {
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": True,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return tg_api("sendMessage", payload)


def tg_api_multipart(method, fields, files, timeout=60):
    if not BOT_TOKEN:
        raise RuntimeError("Missing ONBOARDING_BOT_TOKEN")
    boundary = f"----RobotaxiBoundary{secrets.token_hex(16)}"
    body = bytearray()

    def add_field(name, value):
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
        body.extend(str(value).encode("utf-8"))
        body.extend(b"\r\n")

    def add_file(name, filename, content_type, data):
        body.extend(f"--{boundary}\r\n".encode("utf-8"))
        body.extend(
            f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode("utf-8")
        )
        body.extend(f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"))
        body.extend(data)
        body.extend(b"\r\n")

    for name, value in fields.items():
        if value is None:
            continue
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False)
        add_field(name, value)

    for name, file_info in files.items():
        add_file(name, file_info["filename"], file_info["content_type"], file_info["data"])

    body.extend(f"--{boundary}--\r\n".encode("utf-8"))
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    request = urllib.request.Request(
        url,
        data=bytes(body),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        response_body = response.read().decode("utf-8", errors="replace")
        result = json.loads(response_body)
        if not result.get("ok"):
            raise RuntimeError(f"Telegram API {method} failed: {response_body[:300]}")
        return result


def send_document(chat_id, path, caption=None, reply_markup=None):
    data = path.read_bytes()
    fields = {
        "chat_id": chat_id,
        "caption": caption,
        "disable_content_type_detection": "false",
    }
    if reply_markup:
        fields["reply_markup"] = reply_markup
    return tg_api_multipart(
        "sendDocument",
        fields,
        {
            "document": {
                "filename": path.name,
                "content_type": "application/pdf",
                "data": data,
            }
        },
    )


def send_long_message(chat_id, text, reply_markup=None):
    chunks = split_telegram_text(text)
    result = None
    for index, chunk in enumerate(chunks):
        markup = reply_markup if index == len(chunks) - 1 else None
        result = send_message(chat_id, chunk, markup)
    return result


def split_telegram_text(text, limit=TELEGRAM_TEXT_LIMIT):
    normalized = text.strip()
    if not normalized:
        return [""]

    chunks = []
    while len(normalized) > limit:
        cut = normalized.rfind("\n\n", 0, limit)
        if cut < limit // 2:
            cut = normalized.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = limit
        chunks.append(normalized[:cut].strip())
        normalized = normalized[cut:].strip()
    if normalized:
        chunks.append(normalized)
    return chunks


def edit_message(chat_id, message_id, text, reply_markup=None):
    payload = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text,
        "disable_web_page_preview": True,
    }
    if reply_markup:
        payload["reply_markup"] = reply_markup
    return tg_api("editMessageText", payload)


def answer_callback(callback_id, text):
    return tg_api("answerCallbackQuery", {"callback_query_id": callback_id, "text": text})


def main_keyboard():
    return {
        "keyboard": [
            [{"text": "申請加入"}, {"text": "查詢狀態"}],
            [{"text": "使用教學"}, {"text": "聯絡管理員"}],
        ],
        "resize_keyboard": True,
        "one_time_keyboard": False,
    }


def owner_review_keyboard(application_id):
    return {
        "inline_keyboard": [[
            {"text": "核准並產生 Token", "callback_data": f"approve:{application_id}"},
            {"text": "拒絕", "callback_data": f"reject:{application_id}"},
        ]]
    }


def owner_direct_keyboard():
    if not OWNER_DIRECT_URL:
        return None
    return {
        "inline_keyboard": [[
            {"text": "直接私訊管理員", "url": OWNER_DIRECT_URL},
        ]]
    }


def is_group_chat(chat):
    return chat.get("type") in ("group", "supergroup")


def get_state(user_id):
    with get_db() as conn:
        row = conn.execute("SELECT state FROM bot_user_states WHERE telegram_user_id = ?", (str(user_id),)).fetchone()
        return row["state"] if row else ""


def set_state(user_id, chat_id, state):
    with get_db() as conn:
        conn.execute("""INSERT INTO bot_user_states (telegram_user_id, telegram_chat_id, state, updated_at)
                     VALUES (?, ?, ?, ?)
                     ON CONFLICT(telegram_user_id) DO UPDATE SET
                     telegram_chat_id = excluded.telegram_chat_id,
                     state = excluded.state,
                     updated_at = excluded.updated_at""",
                     (str(user_id), str(chat_id), state, now_text()))
        conn.commit()


def clear_state(user_id):
    with get_db() as conn:
        conn.execute("DELETE FROM bot_user_states WHERE telegram_user_id = ?", (str(user_id),))
        conn.commit()


def get_bot_offset():
    with get_db() as conn:
        row = conn.execute("SELECT value FROM bot_state WHERE key = 'last_update_id'").fetchone()
        return int(row["value"]) + 1 if row and row["value"] else None


def save_bot_offset(update_id):
    with get_db() as conn:
        conn.execute("""INSERT INTO bot_state (key, value) VALUES ('last_update_id', ?)
                     ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                     (str(update_id),))
        conn.commit()


def call_verify_api(user, payment_last5):
    if not VERIFY_API_URL:
        return "not_configured", "manual review required"

    payload = {
        "telegram_user_id": str(user.get("id", "")),
        "telegram_username": user.get("username", ""),
        "full_name": full_name(user),
        "payment_last5": payment_last5,
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if VERIFY_API_TOKEN:
        headers["Authorization"] = f"Bearer {VERIFY_API_TOKEN}"
    request = urllib.request.Request(VERIFY_API_URL, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            body = response.read().decode("utf-8", errors="replace")
            result = json.loads(body) if body else {}
            ok = bool(result.get("ok", result.get("status") == "success"))
            message = str(result.get("message", "verified" if ok else "verification failed"))
            return ("verified" if ok else "failed"), message[:300]
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return "api_error", str(exc)[:300]


def full_name(user):
    parts = [user.get("first_name", ""), user.get("last_name", "")]
    return " ".join(part for part in parts if part).strip()


def create_application(user, chat_id, payment_last5):
    verify_status, verify_message = call_verify_api(user, payment_last5)
    if VERIFY_STRICT and verify_status not in ("verified", "not_configured"):
        return None, verify_status, verify_message

    now = now_text()
    with get_db() as conn:
        conn.execute("""INSERT INTO bot_applications
                     (telegram_user_id, telegram_chat_id, telegram_username, full_name,
                      payment_last5, status, verify_status, verify_message, created_at, updated_at)
                     VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)""",
                     (
                         str(user["id"]),
                         str(chat_id),
                         user.get("username", ""),
                         full_name(user),
                         payment_last5,
                         verify_status,
                         verify_message,
                         now,
                         now,
                     ))
        app_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
        conn.commit()
    return app_id, verify_status, verify_message


def notify_owner_application(app_id):
    with get_db() as conn:
        app = conn.execute("SELECT * FROM bot_applications WHERE id = ?", (app_id,)).fetchone()
    if not app:
        return

    username = f"@{app['telegram_username']}" if app["telegram_username"] else "(no username)"
    text = (
        "新申請加入 Robotaxi 測試\n\n"
        f"申請 ID: {app['id']}\n"
        f"Telegram: {username}\n"
        f"User ID: {app['telegram_user_id']}\n"
        f"姓名: {app['full_name'] or '(unknown)'}\n"
        f"繳費帳號後五碼: {app['payment_last5']}\n"
        f"驗證狀態: {app['verify_status'] or '(none)'}\n"
        f"驗證訊息: {app['verify_message'] or '(none)'}\n"
        f"時間: {app['created_at']}"
    )
    for owner_chat_id in OWNER_NOTIFICATION_CHAT_IDS:
        send_message(owner_chat_id, text, owner_review_keyboard(app_id))


def notify_owner_support(user, chat_id, message_text):
    username = f"@{user.get('username')}" if user.get("username") else "(no username)"
    text = (
        "Robotaxi 測試者聯絡管理員\n\n"
        f"Telegram: {username}\n"
        f"User ID: {user.get('id', '')}\n"
        f"Chat ID: {chat_id}\n"
        f"姓名: {full_name(user) or '(unknown)'}\n"
        f"時間: {now_text()}\n\n"
        f"留言:\n{message_text}"
    )
    for owner_chat_id in OWNER_NOTIFICATION_CHAT_IDS:
        send_message(owner_chat_id, text)


def forward_inbound_message_to_owner(user, chat_id, message):
    text = (message.get("text") or message.get("caption") or "").strip()
    if text:
        notify_owner_support(user, chat_id, text)
        return

    username = f"@{user.get('username')}" if user.get("username") else "(no username)"
    summary = (
        "Robotaxi 使用者傳送非文字訊息\n\n"
        f"Telegram: {username}\n"
        f"User ID: {user.get('id', '')}\n"
        f"Chat ID: {chat_id}\n"
        f"姓名: {full_name(user) or '(unknown)'}\n"
        f"時間: {now_text()}\n"
        f"Message ID: {message.get('message_id', '')}"
    )
    for owner_chat_id in OWNER_NOTIFICATION_CHAT_IDS:
        send_message(owner_chat_id, summary)
        try:
            tg_api(
                "forwardMessage",
                {
                    "chat_id": owner_chat_id,
                    "from_chat_id": chat_id,
                    "message_id": message.get("message_id"),
                },
            )
        except Exception as exc:
            send_message(owner_chat_id, f"非文字訊息轉發失敗：{str(exc)[:160]}")


def notify_owner_text(text):
    for owner_chat_id in OWNER_NOTIFICATION_CHAT_IDS:
        send_message(owner_chat_id, text)


def latest_application_for_user(user_id):
    with get_db() as conn:
        return conn.execute("""SELECT * FROM bot_applications
                            WHERE telegram_user_id = ?
                            ORDER BY id DESC LIMIT 1""", (str(user_id),)).fetchone()


def token_exists(conn, token):
    if conn.execute("SELECT 1 FROM client_tokens WHERE auth_code = ?", (token,)).fetchone() is not None:
        return True
    try:
        return conn.execute("SELECT 1 FROM blocked_auth_codes WHERE auth_code = ?", (token,)).fetchone() is not None
    except sqlite3.OperationalError:
        return False


def generate_token(conn):
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    random_len = max(4, TOKEN_LENGTH - len(TOKEN_PREFIX))
    for _ in range(200):
        token = TOKEN_PREFIX + "".join(secrets.choice(alphabet) for _ in range(random_len))
        token = token[:32]
        if AUTH_CODE_RE.fullmatch(token) and not token_exists(conn, token):
            return token
    raise RuntimeError("Unable to generate unique token")


def get_token_expires_at(token):
    with get_db() as conn:
        row = conn.execute("SELECT expires_at FROM client_tokens WHERE auth_code = ?", (token,)).fetchone()
        return row["expires_at"] if row else ""


def approve_application(app_id, reviewer_chat_id):
    now = now_text()
    with get_db() as conn:
        app = conn.execute("SELECT * FROM bot_applications WHERE id = ?", (app_id,)).fetchone()
        if not app:
            return None, "not_found"
        if app["status"] == "approved" and app["issued_token"]:
            return app["issued_token"], "already_approved"
        if app["status"] == "rejected":
            return None, "already_rejected"
        if app["status"] != "pending":
            return None, f"already_{app['status']}"

        token = generate_token(conn)
        expires_at = formal_expires_at_text()
        display_name = app["telegram_username"] or app["full_name"] or f"user_{app['telegram_user_id']}"
        note = (
            f"token_type=formal; formal_days={FORMAL_TOKEN_DAYS}; formal_started_at={now}; "
            f"telegram_user_id={app['telegram_user_id']}; payment_last5={app['payment_last5']}; application_id={app_id}"
        )
        conn.execute("""INSERT INTO client_tokens
                     (auth_code, role, display_name, is_active, can_upload, can_debug, automation_enabled, observe_only, premium_enabled, expires_at, created_at, updated_at, note)
                     VALUES (?, 'driver', ?, 1, 1, 0, 1, 0, 0, ?, ?, ?, ?)""",
                     (token, display_name, expires_at, now, now, note))
        conn.execute("""UPDATE bot_applications
                     SET status='approved', issued_token=?, approved_at=?, updated_at=?, reviewer_chat_id=?
                     WHERE id=?""",
                     (token, now, now, str(reviewer_chat_id), app_id))
        conn.commit()
    return token, "approved"


def issue_test_token(reviewer_chat_id, label=""):
    label = (label or "").strip()
    display_name = label or "test_driver"
    now = now_text()
    expires_at = trial_expires_at_text(TEST_TOKEN_DAYS)
    with get_db() as conn:
        token = generate_token(conn)
        note = f"token_type=test; direct_issue=1; test_days={TEST_TOKEN_DAYS}; issued_by={reviewer_chat_id}"
        if label:
            note += f"; label={label}"
        conn.execute("""INSERT INTO client_tokens
                     (auth_code, role, display_name, is_active, can_upload, can_debug, automation_enabled, observe_only, premium_enabled, expires_at, created_at, updated_at, note)
                     VALUES (?, 'driver', ?, 1, 1, 0, 1, 0, 0, ?, ?, ?, ?)""",
                     (token, display_name, expires_at, now, now, note))
        conn.commit()
    return token, expires_at


def consume_preapproved_last5(conn, payment_last5):
    conn.execute("DELETE FROM bot_approved_last5 WHERE payment_last5 = ?", (payment_last5,))


def approve_application_and_notify(app_id, reviewer_chat_id, intro=None):
    token, status = approve_application(app_id, reviewer_chat_id)
    if not token:
        return None, status
    with get_db() as conn:
        app = conn.execute("SELECT * FROM bot_applications WHERE id = ?", (app_id,)).fetchone()
    if not app:
        return token, status
    send_user_guides(
        app["telegram_chat_id"],
        token,
        intro or "申請已核准。以下是正式 Token、APP 使用說明與 Google Maps API 申請教學。",
    )
    return token, status


def auto_approve_if_preapproved(app_id, payment_last5):
    with get_db() as conn:
        approved = conn.execute(
            "SELECT * FROM bot_approved_last5 WHERE payment_last5 = ?",
            (payment_last5,),
        ).fetchone()
        if not approved:
            return None, "not_preapproved"
        owner_chat_id = approved["owner_chat_id"]
        consume_preapproved_last5(conn, payment_last5)
        conn.commit()

    token, status = approve_application_and_notify(
        app_id,
        owner_chat_id,
        "申請資料已符合管理員預先核准的後五碼。以下是正式 Token、APP 使用說明與 Google Maps API 申請教學。",
    )
    if token:
        notify_owner_text(
            "預先核准後五碼已使用\n\n"
            f"後五碼: {payment_last5}\n"
            f"申請 ID: {app_id}\n"
            f"Token: {token}\n"
            "此後五碼已移除，下一位申請者需 Owner 重新輸入 Approve。"
        )
    return token, status


def approve_by_last5(payment_last5, reviewer_chat_id):
    now = now_text()
    with get_db() as conn:
        app = conn.execute("""SELECT * FROM bot_applications
                           WHERE payment_last5 = ? AND status = 'pending'
                           ORDER BY id ASC LIMIT 1""",
                           (payment_last5,)).fetchone()
        if not app:
            conn.execute("""INSERT INTO bot_approved_last5 (payment_last5, owner_chat_id, created_at, note)
                         VALUES (?, ?, ?, ?)
                         ON CONFLICT(payment_last5) DO UPDATE SET
                         owner_chat_id = excluded.owner_chat_id,
                         created_at = excluded.created_at,
                         note = excluded.note""",
                         (payment_last5, str(reviewer_chat_id), now, "owner preapproved payment last5"))
            conn.commit()
            return None, "preapproved_waiting"

    token, status = approve_application_and_notify(app["id"], reviewer_chat_id)
    if token:
        with get_db() as conn:
            consume_preapproved_last5(conn, payment_last5)
            conn.commit()
    return token, f"approved_application_{app['id']}"


def revoke_token(token, reviewer_chat_id):
    token = token.strip().upper()
    if not AUTH_CODE_RE.fullmatch(token):
        return False, "token_format_invalid"

    now = now_text()
    with get_db() as conn:
        row = conn.execute("SELECT * FROM client_tokens WHERE auth_code = ?", (token,)).fetchone()
        if not row:
            return False, "token_not_found"
        conn.execute("""UPDATE client_tokens
                     SET is_active = 0, can_upload = 0, automation_enabled = 0, observe_only = 1, updated_at = ?,
                         note = COALESCE(note, '') || ?
                     WHERE auth_code = ?""",
                     (now, f"; revoked_at={now}; revoked_by={reviewer_chat_id}", token))
        conn.execute("UPDATE client_devices SET is_active = 0 WHERE auth_code = ?", (token,))
        conn.execute("""UPDATE bot_applications
                     SET status = 'revoked', updated_at = ?, reviewer_chat_id = ?,
                         note = COALESCE(note, '') || ?
                     WHERE issued_token = ?""",
                     (now, str(reviewer_chat_id), f"; token_revoked_at={now}", token))
        app = conn.execute("SELECT * FROM bot_applications WHERE issued_token = ?", (token,)).fetchone()
        conn.commit()

    if app:
        send_message(
            app["telegram_chat_id"],
            "你的 Robotaxi Token 已由管理員註銷，APP 將無法繼續使用此 Token。\n"
            "若需要重新測試，請聯絡管理員重新核發 Token。",
            main_keyboard(),
        )
    return True, "revoked"


def revoke_token_binding(token, reviewer_chat_id):
    token = token.strip().upper()
    if not AUTH_CODE_RE.fullmatch(token):
        return False, "token_format_invalid"

    now = now_text()
    with get_db() as conn:
        row = conn.execute("SELECT auth_code FROM client_tokens WHERE auth_code = ?", (token,)).fetchone()
        if not row:
            return False, "token_not_found"
        conn.execute("""UPDATE client_tokens
                     SET updated_at = ?,
                         note = COALESCE(note, '') || ?
                     WHERE auth_code = ?""",
                     (now, f"; uid_binding_revoked_at={now}; uid_binding_revoked_by={reviewer_chat_id}", token))
        conn.execute("DELETE FROM client_devices WHERE auth_code = ?", (token,))
        conn.execute("""INSERT INTO token_security_events
                     (auth_code, event_type, message, created_at)
                     VALUES (?, 'uid_binding_revoked', ?, CURRENT_TIMESTAMP)""",
                     (token, f"revoked_by={reviewer_chat_id}"))
        conn.commit()
    return True, "binding_revoked"


def delete_token(token, reviewer_chat_id):
    token = token.strip().upper()
    if not AUTH_CODE_RE.fullmatch(token):
        return False, "token_format_invalid"

    now = now_text()
    with get_db() as conn:
        row = conn.execute("SELECT auth_code FROM client_tokens WHERE auth_code = ?", (token,)).fetchone()
        if not row:
            blocked = conn.execute("SELECT 1 FROM blocked_auth_codes WHERE auth_code = ?", (token,)).fetchone()
            return (True, "already_blocked") if blocked else (False, "token_not_found")
        conn.execute("""UPDATE client_tokens
                     SET is_active = 0, can_upload = 0, automation_enabled = 0, observe_only = 1,
                         premium_enabled = 0, updated_at = ?,
                         note = COALESCE(note, '') || ?
                     WHERE auth_code = ?""",
                     (now, f"; deleted_at={now}; deleted_by={reviewer_chat_id}", token))
        conn.execute("DELETE FROM client_devices WHERE auth_code = ?", (token,))
        conn.execute("""INSERT INTO blocked_auth_codes
                     (auth_code, reason, first_seen_at, last_seen_at, hit_count, note)
                     VALUES (?, 'owner_delete', ?, ?, 1, ?)
                     ON CONFLICT(auth_code) DO UPDATE SET
                         reason = excluded.reason,
                         last_seen_at = excluded.last_seen_at,
                         hit_count = blocked_auth_codes.hit_count + 1,
                         note = COALESCE(blocked_auth_codes.note, '') || '; ' || excluded.note""",
                     (token, now, now, f"deleted_by={reviewer_chat_id}"))
        conn.execute("""INSERT INTO token_security_events
                     (auth_code, event_type, message, created_at)
                     VALUES (?, 'token_deleted', ?, CURRENT_TIMESTAMP)""",
                     (token, f"deleted_by={reviewer_chat_id}"))
        conn.execute("""UPDATE bot_applications
                     SET status = 'deleted', updated_at = ?, reviewer_chat_id = ?,
                         note = COALESCE(note, '') || ?
                     WHERE issued_token = ?""",
                     (now, str(reviewer_chat_id), f"; token_deleted_at={now}", token))
        app = conn.execute("SELECT telegram_chat_id FROM bot_applications WHERE issued_token = ?", (token,)).fetchone()
        conn.commit()

    if app:
        send_message(
            app["telegram_chat_id"],
            "Robotaxi Token 已永久停用。\n\n此 Token 已解除裝置綁定並加入後端封鎖清單，無法再連線使用。",
            main_keyboard(),
        )
    return True, "deleted"


def mark_token_paid(token, reviewer_chat_id):
    token = token.strip().upper()
    if not AUTH_CODE_RE.fullmatch(token):
        return False, "token_format_invalid"

    now = now_text()
    expires_at = formal_expires_at_text()
    with get_db() as conn:
        row = conn.execute("SELECT * FROM client_tokens WHERE auth_code = ?", (token,)).fetchone()
        if not row:
            return False, "token_not_found"
        was_test = "token_type=test" in str(row["note"] or "")
        conn.execute("""UPDATE client_tokens
                     SET is_active = 1, can_upload = 1, automation_enabled = 1, observe_only = 0,
                         premium_enabled = 1, expires_at = ?, updated_at = ?,
                         note = COALESCE(note, '') || ?
                      WHERE auth_code = ?""",
                     (
                         expires_at,
                         now,
                         (
                             f"; token_type=formal; formal_days={FORMAL_TOKEN_DAYS}; "
                             f"formal_started_at={now}; paid_at={now}; paid_by={reviewer_chat_id}; "
                             f"upgraded_from_test={1 if was_test else 0}"
                         ),
                         token,
                     ))
        conn.execute("UPDATE client_devices SET is_active = 1 WHERE auth_code = ?", (token,))
        conn.commit()
    return True, expires_at


def set_token_premium(token, enabled, reviewer_chat_id):
    token = token.strip().upper()
    if not AUTH_CODE_RE.fullmatch(token):
        return False, "token_format_invalid"

    premium_enabled = 1 if enabled else 0
    label = "PRO enabled" if enabled else "PRO disabled"
    now = now_text()
    with get_db() as conn:
        row = conn.execute("SELECT auth_code FROM client_tokens WHERE auth_code = ?", (token,)).fetchone()
        if not row:
            return False, "token_not_found"
        conn.execute("""UPDATE client_tokens
                     SET premium_enabled = ?, updated_at = ?,
                         note = COALESCE(note, '') || ?
                     WHERE auth_code = ?""",
                     (premium_enabled, now, f"; premium_enabled={premium_enabled}; premium_changed_at={now}; premium_changed_by={reviewer_chat_id}", token))
        conn.commit()
    return True, label


def extend_token_expiry(token, days, reviewer_chat_id):
    token = token.strip().upper()
    if not AUTH_CODE_RE.fullmatch(token):
        return False, "token_format_invalid"

    days = max(1, min(365, int(days)))
    now = now_text()
    with get_db() as conn:
        row = conn.execute("SELECT * FROM client_tokens WHERE auth_code = ?", (token,)).fetchone()
        if not row:
            return False, "token_not_found"
        expires_at = extend_expires_at_text(row["expires_at"], days)
        conn.execute("""UPDATE client_tokens
                     SET is_active = 1, can_upload = 1, automation_enabled = 1, observe_only = 0,
                         expires_at = ?, updated_at = ?,
                         note = COALESCE(note, '') || ?
                      WHERE auth_code = ?""",
                     (expires_at, now, f"; extended_days={days}; extended_at={now}; extended_by={reviewer_chat_id}", token))
        conn.execute("UPDATE client_devices SET is_active = 1 WHERE auth_code = ?", (token,))
        conn.commit()
    return True, expires_at


def set_token_automation_mode(token, mode, reviewer_chat_id):
    token = token.strip().upper()
    if not AUTH_CODE_RE.fullmatch(token):
        return False, "token_format_invalid"

    settings = {
        "enable": (1, 0, "自動操作已啟用"),
        "observe": (1, 1, "已切換為僅觀察模式"),
        "disable": (0, 1, "自動操作已停用"),
    }
    if mode not in settings:
        return False, "mode_invalid"

    automation_enabled, observe_only, label = settings[mode]
    now = now_text()
    with get_db() as conn:
        row = conn.execute("SELECT auth_code FROM client_tokens WHERE auth_code = ?", (token,)).fetchone()
        if not row:
            return False, "token_not_found"
        conn.execute("""UPDATE client_tokens
                     SET automation_enabled = ?, observe_only = ?, updated_at = ?,
                         note = COALESCE(note, '') || ?
                     WHERE auth_code = ?""",
                     (automation_enabled, observe_only, now,
                      f"; automation_mode={mode}; changed_at={now}; changed_by={reviewer_chat_id}", token))
        conn.commit()
    return True, label


def reject_application(app_id, reviewer_chat_id):
    now = now_text()
    with get_db() as conn:
        app = conn.execute("SELECT * FROM bot_applications WHERE id = ?", (app_id,)).fetchone()
        if not app:
            return None, "not_found"
        if app["status"] == "approved":
            return app, "already_approved"
        conn.execute("""UPDATE bot_applications
                     SET status='rejected', rejected_at=?, updated_at=?, reviewer_chat_id=?
                     WHERE id=?""",
                     (now, now, str(reviewer_chat_id), app_id))
        conn.commit()
        app = conn.execute("SELECT * FROM bot_applications WHERE id = ?", (app_id,)).fetchone()
    return app, "rejected"


def guide_text(token=None):
    token_line = f"\n你的 Token：{token}\n" if token else ""
    apk_line = f"\nAPK 下載：{APK_DOWNLOAD_URL}\n" if APK_DOWNLOAD_URL else "\nAPK 下載連結尚未設定，請等管理員提供。\n"
    guide = read_driver_guide()
    return f"{token_line}{apk_line}\n{guide}"


def read_driver_guide():
    if DRIVER_GUIDE_PATH.exists():
        return DRIVER_GUIDE_PATH.read_text(encoding="utf-8").strip()
    return (
        "Robotaxi 測試 APP 使用者指南\n\n"
        "請先準備 Android 手機、Telegram 帳號、Token、Google 帳號、"
        "信用卡或可網路刷卡的簽帳卡、Google Maps API Key、LINE 群組名稱、"
        "此群組車卡與派單員顯示名稱。"
    )


def start_text():
    if START_GUIDE_PATH.exists():
        return START_GUIDE_PATH.read_text(encoding="utf-8").strip()
    return "您好！我是您的 Robotaxi 測試小幫手。請點「申請加入」開始申請，或點「使用教學」查看完整設定流程。"


def api_guide_text():
    if API_GUIDE_TEXT_PATH.exists():
        return API_GUIDE_TEXT_PATH.read_text(encoding="utf-8").strip()
    return (
        "Google Maps API 申請文字版摘要\n\n"
        "若管理員要求自備 Google Maps API Key，請先準備 Google 帳號，以及信用卡或可網路刷卡的簽帳卡。\n\n"
        "申請重點：\n"
        "1. 進入 Google Cloud / Google Maps Platform。\n"
        "2. 建立或選擇專案。\n"
        "3. 啟用 Billing 付款方式。\n"
        "4. 啟用 Distance Matrix API、Geocoding API、Routes API。\n"
        "5. 建立 API Key。\n"
        "6. 測試階段請先將 Application restrictions 設為 None，避免手機 REST 請求被擋。\n"
        "7. API restrictions 建議限制在 Distance Matrix API、Geocoding API、Routes API。\n"
        "8. 設定每日用量上限與預算提醒。\n\n"
        "如果沒有卡片，Google API Key 申請通常會卡在 Billing 設定，ETA 功能可能無法測試。"
    )


def send_api_guide_pdf(chat_id, reply_markup=None):
    if not API_GUIDE_PDF_PATH.exists():
        send_message(
            chat_id,
            f"API 申請 PDF 尚未放在 bot 同資料夾：{API_GUIDE_PDF_PATH.name}",
            reply_markup,
        )
        return
    try:
        send_document(
            chat_id,
            API_GUIDE_PDF_PATH,
            caption="Google Maps API 申請教學 PDF",
            reply_markup=reply_markup,
        )
    except Exception as exc:
        send_message(chat_id, f"API 申請 PDF 傳送失敗：{str(exc)[:160]}", reply_markup)


def send_user_guides(chat_id, token=None, intro=None):
    if intro:
        send_message(chat_id, intro)
    send_long_message(chat_id, guide_text(token))
    send_long_message(chat_id, api_guide_text())
    send_api_guide_pdf(chat_id, main_keyboard())


def handle_start(chat_id):
    send_long_message(chat_id, start_text(), main_keyboard())


def handle_apply(user, chat_id):
    set_state(user["id"], chat_id, "WAIT_PAYMENT_LAST5")
    send_message(
        chat_id,
        "申請加入會進入人工審核流程。\n\n"
        "若您已與管理員確認，請輸入繳費帳號後五碼。\n"
        "只接受 5 位數字，例如：12345。\n\n"
        "如果您想先了解測試內容，請點「聯絡管理員」或直接在這個 Telegram 對話留言。\n"
        "輸入 /cancel 可取消。",
        main_keyboard(),
    )


def handle_payment_last5(user, chat_id, text):
    value = text.strip()
    if not PAYMENT_LAST5_RE.fullmatch(value):
        send_message(chat_id, "格式不正確，請只輸入 5 位數字。")
        return
    app_id, verify_status, verify_message = create_application(user, chat_id, value)
    clear_state(user["id"])
    if app_id is None:
        send_message(chat_id, f"申請未送出，驗證狀態：{verify_status}\n{verify_message}")
        return
    token, status = auto_approve_if_preapproved(app_id, value)
    if token:
        send_message(
            chat_id,
            "此後五碼已由管理員預先核准，Token 已產生並送出。",
            main_keyboard(),
        )
        return
    if status != "not_preapproved":
        notify_owner_text(f"自動核准流程異常：申請 ID {app_id}, status={status}")

    notify_owner_application(app_id)
    send_message(
        chat_id,
        "已收到申請，狀態為 pending。\n管理員確認後，機器人會把正式 Token 傳給你。",
        main_keyboard(),
    )


def handle_status(user, chat_id):
    app = latest_application_for_user(user["id"])
    if not app:
        send_message(chat_id, "目前查不到申請紀錄，請先點「申請加入」。", main_keyboard())
        return
    text = (
        f"申請狀態：{app['status']}\n"
        f"申請時間：{app['created_at']}\n"
        f"驗證狀態：{app['verify_status'] or '(none)'}"
    )
    if app["issued_token"]:
        text += f"\nToken：{app['issued_token']}"
    send_message(chat_id, text, main_keyboard())


def handle_support(user, chat_id):
    set_state(user["id"], chat_id, "WAIT_SUPPORT_MESSAGE")
    send_message(
        chat_id,
        "請直接輸入您想詢問管理員的內容。\n\n"
        "建議包含：手機型號、平常接單方式、想先了解的問題。\n"
        "輸入 /cancel 可取消。",
        main_keyboard(),
    )


def handle_group_support(chat_id):
    if OWNER_DIRECT_URL:
        send_message(
            chat_id,
            "付費群組成員可以直接私訊管理員。",
            owner_direct_keyboard(),
        )
    else:
        send_message(chat_id, "管理員私訊連結尚未設定，請改用 bot 私訊留言。")


def handle_support_message(user, chat_id, text):
    value = text.strip()
    if not value:
        send_message(chat_id, "請輸入要留言給管理員的內容，或輸入 /cancel 取消。", main_keyboard())
        return
    notify_owner_support(user, chat_id, value)
    clear_state(user["id"])
    send_message(chat_id, "已將您的留言轉給管理員，請等待回覆。", main_keyboard())


def handle_guide(user, chat_id):
    app = latest_application_for_user(user["id"])
    if app and app["status"] == "approved":
        send_user_guides(chat_id, app["issued_token"])
        return
    send_message(
        chat_id,
        "完整使用教學、安裝方式、API 申請文件與下載連結，僅提供給審核通過的測試者。\n\n"
        "若您想先了解是否適合參與，請點「聯絡管理員」或直接在這個 Telegram 對話留言。",
        main_keyboard(),
    )


def handle_owner_command(user, chat_id, text):
    if not is_owner(user.get("id")):
        return False

    reply_match = OWNER_REPLY_RE.fullmatch(text.strip())
    if reply_match:
        target_chat_id = reply_match.group(1)
        reply_text = reply_match.group(2).strip()
        if not reply_text:
            send_message(chat_id, "Reply failed: empty message")
            return True
        try:
            send_message(target_chat_id, reply_text)
            send_message(chat_id, f"Reply sent to {target_chat_id}")
        except Exception as exc:
            send_message(chat_id, f"Reply failed: {str(exc)[:200]}")
        return True

    test_token_match = OWNER_TEST_TOKEN_RE.fullmatch(text.strip())
    if test_token_match:
        label = (test_token_match.group(1) or "").strip()
        token, expires_at = issue_test_token(chat_id, label)
        send_message(
            chat_id,
            "Test token issued\n\n"
            f"Token: {token}\n"
            f"expires_at: {expires_at}\n"
            f"days: {TEST_TOKEN_DAYS}\n"
            "type: test",
        )
        return True

    approve_match = OWNER_APPROVE_RE.fullmatch(text.strip())
    if approve_match:
        payment_last5 = approve_match.group(1)
        token, status = approve_by_last5(payment_last5, chat_id)
        if token:
            expires_at = get_token_expires_at(token)
            send_message(
                chat_id,
                "已核准申請並產生正式 Token\n\n"
                f"後五碼: {payment_last5}\n"
                f"Token: {token}\n"
                f"expires_at: {expires_at or '(未設定)'}\n"
                f"狀態: {status}\n\n"
                "此後五碼已移除；下一位申請者需重新輸入 Approve 後五碼。",
            )
        elif status == "preapproved_waiting":
            send_message(
                chat_id,
                "已設定一組可通過的後五碼\n\n"
                f"後五碼: {payment_last5}\n"
                "下一位申請者輸入此後五碼時會自動核准、產生 Token，並立即移除此後五碼。",
            )
        else:
            send_message(chat_id, f"Approve 失敗：{status}")
        return True

    revoke_match = OWNER_REVOKE_RE.fullmatch(text.strip())
    if revoke_match:
        token = revoke_match.group(1).upper()
        ok, status = revoke_token_binding(token, chat_id)
        if ok:
            send_message(
                chat_id,
                "Token UID binding revoked\n\n"
                f"Token: {token}\n"
                "Result: device UID binding removed; token remains valid if active and can bind again.",
            )
        else:
            send_message(chat_id, f"Revoke failed: {status}")
        return True

    delete_match = OWNER_DELETE_RE.fullmatch(text.strip())
    if delete_match:
        token = delete_match.group(1).upper()
        ok, status = delete_token(token, chat_id)
        if ok:
            send_message(
                chat_id,
                "Token 已註銷\n\n"
                f"Token: {token}\n"
                "此 Token 已停用，既有 UID 綁定也已停權。若需恢復測試，請重新核發新 Token。",
            )
        else:
            send_message(chat_id, f"Delete 失敗：{status}")
        return True

    paid_match = OWNER_PAID_RE.fullmatch(text.strip())
    if paid_match:
        token = paid_match.group(1).upper()
        ok, status = mark_token_paid(token, chat_id)
        if ok:
            send_message(
                chat_id,
                "Token 已轉為付費正式使用\n\n"
                f"Token: {token}\n"
                f"expires_at: {status}\n"
                f"formal_days: {FORMAL_TOKEN_DAYS}\n"
                "測試 Token 若已存在，已從此刻升級為正式 Token 並開始計有效期。",
            )
        else:
            send_message(chat_id, f"Paid failed: {status}")
        return True

    pro_match = OWNER_PRO_RE.fullmatch(text.strip())
    if pro_match:
        token = pro_match.group(1).upper()
        ok, status = set_token_premium(token, True, chat_id)
        if ok:
            send_message(chat_id, f"PRO enabled\n\nToken: {token}\nAPP refresh auth later will unlock Nearby/Fat Order.")
        else:
            send_message(chat_id, f"PRO failed: {status}")
        return True

    basic_match = OWNER_BASIC_RE.fullmatch(text.strip())
    if basic_match:
        token = basic_match.group(1).upper()
        ok, status = set_token_premium(token, False, chat_id)
        if ok:
            send_message(chat_id, f"PRO disabled\n\nToken: {token}")
        else:
            send_message(chat_id, f"BASIC failed: {status}")
        return True

    extend_match = OWNER_EXTEND_RE.fullmatch(text.strip())
    if extend_match:
        token = extend_match.group(1).upper()
        days = int(extend_match.group(2))
        ok, status = extend_token_expiry(token, days, chat_id)
        if ok:
            send_message(
                chat_id,
                "Token 期限已延長\n\n"
                f"Token: {token}\n"
                f"added_days: {days}\n"
                f"expires_at: {status}",
            )
        else:
            send_message(chat_id, f"Extend failed: {status}")
        return True

    control_match = OWNER_CONTROL_RE.fullmatch(text.strip())
    if control_match:
        mode = control_match.group(1).lower()
        token = control_match.group(2).upper()
        ok, status = set_token_automation_mode(token, mode, chat_id)
        if ok:
            send_message(
                chat_id,
                f"{status}\n\nToken: {token}\n"
                "APP 最晚會在設定刷新週期內套用此狀態；停權時請仍留意目前畫面是否已有尚未送出的預填內容。",
            )
        else:
            send_message(chat_id, f"控制模式更新失敗：{status}")
        return True

    return False


def handle_user_message(message):
    chat = message.get("chat", {})
    user = message.get("from", {})
    chat_id = chat.get("id")
    text = (message.get("text") or "").strip()
    if not chat_id or not user:
        return

    state = get_state(user["id"])
    command = text.split("@", 1)[0].lower()

    if handle_owner_command(user, chat_id, text):
        return
    if command in ("/start", "開始"):
        clear_state(user["id"])
        handle_start(chat_id)
    elif command in ("/apply", "申請加入"):
        handle_apply(user, chat_id)
    elif command in ("/status", "查詢狀態"):
        handle_status(user, chat_id)
    elif command in ("/guide", "使用教學"):
        handle_guide(user, chat_id)
    elif command in ("/support", "聯絡管理員"):
        if is_group_chat(chat):
            handle_group_support(chat_id)
        else:
            handle_support(user, chat_id)
    elif command == "/cancel":
        clear_state(user["id"])
        send_message(chat_id, "已取消目前申請輸入。", main_keyboard())
    elif state == "WAIT_SUPPORT_MESSAGE":
        handle_support_message(user, chat_id, text)
    elif state == "WAIT_PAYMENT_LAST5":
        handle_payment_last5(user, chat_id, text)
    else:
        forward_inbound_message_to_owner(user, chat_id, message)
        send_message(chat_id, "已轉給管理員，請等待回覆。也可以使用下方按鈕操作。", main_keyboard())


def _normalize_telegram_user_id(user_id: object) -> Optional[str]:
    if isinstance(user_id, bool):
        return None
    if isinstance(user_id, int):
        candidate = str(user_id)
    elif isinstance(user_id, str):
        candidate = user_id.strip()
    else:
        return None
    return candidate if TELEGRAM_USER_ID_RE.fullmatch(candidate) else None


def is_owner(user_id: object) -> bool:
    normalized_user_id = _normalize_telegram_user_id(user_id)
    return normalized_user_id is not None and normalized_user_id in OWNER_USER_IDS


def handle_callback(callback):
    callback_id = callback.get("id")
    if not callback_id:
        return
    user = callback.get("from", {})
    message = callback.get("message", {})
    chat = message.get("chat", {})
    chat_id = chat.get("id")
    message_id = message.get("message_id")
    data = callback.get("data", "")

    if not is_owner(user.get("id")):
        answer_callback(callback_id, "沒有管理權限")
        return

    action, _, raw_app_id = data.partition(":")
    if action not in ("approve", "reject") or not raw_app_id.isdigit():
        answer_callback(callback_id, "未知操作")
        return
    app_id = int(raw_app_id)

    if action == "approve":
        token, status = approve_application(app_id, chat_id)
        if not token:
            answer_callback(callback_id, f"無法核准：{status}")
            return
        expires_at = get_token_expires_at(token)
        with get_db() as conn:
            app = conn.execute("SELECT * FROM bot_applications WHERE id = ?", (app_id,)).fetchone()
        send_user_guides(app["telegram_chat_id"], token, "申請已核准。以下是正式 Token、APP 使用說明與 Google Maps API 申請教學。")
        answer_callback(callback_id, "已核准並產生正式 Token")
        edit_message(chat_id, message_id, f"申請 ID {app_id} 已核准\nToken: {token}\nexpires_at: {expires_at or '(未設定)'}")
    else:
        app, status = reject_application(app_id, chat_id)
        if not app:
            answer_callback(callback_id, f"無法拒絕：{status}")
            return
        send_message(app["telegram_chat_id"], "申請未通過，請聯絡管理員確認付款或資料。")
        answer_callback(callback_id, "已拒絕")
        edit_message(chat_id, message_id, f"申請 ID {app_id} 已拒絕")


def poll_updates():
    offset = get_bot_offset()
    payload = {"timeout": 25, "allowed_updates": ["message", "callback_query"]}
    if offset is not None:
        payload["offset"] = offset
    try:
        result = tg_api("getUpdates", payload, timeout=35)
    except Exception as exc:
        print(f"[{now_text()}] getUpdates failed: {exc}")
        time.sleep(5)
        return

    for update in result.get("result", []):
        update_id = update["update_id"]
        try:
            if "callback_query" in update:
                handle_callback(update["callback_query"])
            elif "message" in update:
                handle_user_message(update["message"])
        except Exception as exc:
            print(f"[{now_text()}] update {update_id} failed: {exc}")
        finally:
            save_bot_offset(update_id)


def main():
    validate_startup_configuration(BOT_TOKEN, OWNER_USER_IDS)
    init_db()
    print("Robotaxi onboarding bot started")
    print(f"DB: {DB_NAME}")
    print(f"Owner user ids configured: {len(OWNER_USER_IDS)}")
    print(f"Owner notification chats configured: {len(OWNER_NOTIFICATION_CHAT_IDS)}")
    while True:
        poll_updates()


if __name__ == "__main__":
    main()
