import sqlite3
from flask import Flask, request, jsonify, abort
import threading
import time
import os
import requests
import json
import logging
import re
import hashlib
import hmac
from datetime import datetime
from contextlib import contextmanager
from math import radians, cos, sin, asin, sqrt

try:
    from backend_runtime_context import RuntimeContextService
except Exception as e:
    RuntimeContextService = None
    RUNTIME_CONTEXT_IMPORT_ERROR = e

try:
    from backend_order_decision import resolve_notification as resolve_backend_notification
except Exception as e:
    resolve_backend_notification = None
    BACKEND_ORDER_DECISION_IMPORT_ERROR = e

try:
    from model_first_order_decision import resolve_notification_model_first
except Exception as e:
    resolve_notification_model_first = None
    MODEL_FIRST_ORDER_DECISION_IMPORT_ERROR = e

# 安全載入環境變數
try:
    from dotenv import load_dotenv
    load_dotenv()
    _env_dir = os.path.dirname(os.path.abspath(__file__))
    load_dotenv(os.path.join(_env_dir, ".env.onboarding.local"), override=False)
except ImportError:
    pass

app = Flask(__name__)
# 確保路徑絕對化
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_NAME = os.getenv("DB_NAME", os.path.join(BASE_DIR, "robotaxi_monitor.db"))
OSM_DB_NAME = os.path.join(BASE_DIR, "local_osm_assets.db")
B_ACCESS_TOKEN = os.getenv("B_ACCESS_TOKEN", "").strip()
def normalize_env_api_key(value):
    value = (value or "").strip()
    if not value or value.upper().startswith("YOUR_"):
        return ""
    return value

GOOGLE_MAPS_API_KEY = normalize_env_api_key(os.getenv("MAPS_API_KEY"))
DEVELOPER_MAPS_API_KEY = normalize_env_api_key(
    os.getenv("DEVELOPER_MAPS_API_KEY") or os.getenv("TEST999_MAPS_API_KEY") or GOOGLE_MAPS_API_KEY
)
DRIVER_MAPS_API_KEY = normalize_env_api_key(os.getenv("DRIVER_MAPS_API_KEY"))
ONBOARDING_BOT_TOKEN = os.getenv("ONBOARDING_BOT_TOKEN", "").strip()
OWNER_TELEGRAM_CHAT_IDS = [
    item.strip()
    for item in os.getenv("OWNER_TELEGRAM_CHAT_ID", os.getenv("TELEGRAM_CHAT_ID", "")).split(",")
    if item.strip()
]
REPORT_BOT_TOKEN = os.getenv("ROBOTAXI_REPORT_BOT_TOKEN", os.getenv("REPORT_BOT_TOKEN", "")).strip()
REPORT_TELEGRAM_CHAT_IDS = [
    item.strip()
    for item in os.getenv(
        "ROBOTAXI_REPORT_CHAT_ID",
        os.getenv("REPORT_TELEGRAM_CHAT_ID", os.getenv("OWNER_TELEGRAM_CHAT_ID", os.getenv("TELEGRAM_CHAT_ID", ""))),
    ).split(",")
    if item.strip()
]
OWNER_TELEGRAM_LOG_TAGS = {
    item.strip().upper()
    for item in os.getenv(
        "OWNER_TELEGRAM_LOG_TAGS",
        "AUTO_REPORT,MANUAL_REPORT,FAILED_ORDER,ETA_FAIL,MENTION_TRACE,NOTIF_DROPPED,CONSOLIDATED_DUPLICATE",
    ).split(",")
    if item.strip()
}
DRIVER_MAPS_API_KEY_EXCLUDED_AUTH_CODES = {
    code.strip().upper()
    for code in os.getenv("DRIVER_MAPS_API_KEY_EXCLUDED_AUTH_CODES", "").split(",")
    if code.strip()
}

def server_geocode_api_key():
    return GOOGLE_MAPS_API_KEY or DEVELOPER_MAPS_API_KEY or DRIVER_MAPS_API_KEY

ENFORCE_CLIENT_UID_BINDING = os.getenv("ENFORCE_CLIENT_UID_BINDING", "1").lower() not in ("0", "false", "no")
AUTH_CODE_PATTERN = re.compile(r"^[A-Z0-9]{4,32}$")
DEVICE_UID_PATTERN = re.compile(r"^[A-Za-z0-9]{4,128}$")
APP_INTEGRITY_ENFORCE = os.getenv("ROBOTAXI_APP_INTEGRITY_ENFORCE", "0").lower() in ("1", "true", "yes")
REQUEST_SIGNATURE_ENFORCE = os.getenv("ROBOTAXI_REQUEST_SIGNATURE_ENFORCE", "0").lower() in ("1", "true", "yes")
try:
    REQUEST_SIGNATURE_MAX_SKEW_MS = int(os.getenv("ROBOTAXI_REQUEST_SIGNATURE_MAX_SKEW_MS", "300000") or "300000")
except ValueError:
    REQUEST_SIGNATURE_MAX_SKEW_MS = 300000
REQUEST_SIGNATURE_NONCES = {}
REQUEST_SIGNATURE_NONCES_LOCK = threading.Lock()
ENABLE_DEFAULT_CLIENT_TOKENS = os.getenv("ROBOTAXI_ENABLE_DEFAULT_CLIENT_TOKENS", "0").lower() in ("1", "true", "yes")
MODEL_FIRST_ALLOWED_AUTH_CODES = {
    code.strip().upper()
    for code in os.getenv("ROBOTAXI_MODEL_FIRST_AUTH_CODES", "TEST999").split(",")
    if code.strip()
}

def normalize_sha256(value):
    return (value or "").strip().replace(":", "").replace(" ", "").upper()

ALLOWED_APP_PACKAGES = {
    item.strip()
    for item in os.getenv("ROBOTAXI_ALLOWED_APP_PACKAGES", "com.example.myapplication").split(",")
    if item.strip()
}
ALLOWED_APP_CERT_SHA256 = {
    normalize_sha256(item)
    for item in os.getenv("ROBOTAXI_ALLOWED_APP_CERT_SHA256", "").split(",")
    if normalize_sha256(item)
}
try:
    MIN_RELEASE_APP_VERSION_CODE = int(os.getenv("ROBOTAXI_MIN_RELEASE_APP_VERSION_CODE", "0") or "0")
except ValueError:
    MIN_RELEASE_APP_VERSION_CODE = 0
DEFAULT_CLIENT_TOKENS = [
    ("TEST999", "developer", "Owner developer", 1, 1, None, "Owner/developer test token"),
    ("TEST001", "driver", "Pilot driver 001", 1, 0, None, "Pilot driver token"),
    ("TEST002", "driver", "Pilot driver 002", 1, 0, None, "Pilot driver token"),
    ("TEST003", "driver", "Pilot driver 003", 1, 0, None, "Pilot driver token"),
]

runtime_context_service = None

# --- 日誌配置 (Logging) ---
LOG_FILE = os.path.join(BASE_DIR, "robotaxi_server.log")
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
    handlers=[
        logging.FileHandler(LOG_FILE, encoding='utf-8'),
        logging.StreamHandler()
    ]
)

# TDX 配置
TDX_CLIENT_ID = os.getenv("TDX_CLIENT_ID")
TDX_CLIENT_SECRET = os.getenv("TDX_CLIENT_SECRET")
tdx_auth_state = {"token": "", "expiry": 0}

# 地理資料檔案路徑
STATION_GEOJSON = os.path.join(BASE_DIR, "taiwan_stations.geojson")
DISTRICT_GEOJSON = os.path.join(BASE_DIR, "taiwan_districts.geojson")

# [位置索引] 靜態與動態地標
LOCATION_INDEX = {}
LANDMARKS_INDEX = {}
STATIC_LANDMARK_ALIASES = {
    "台北轉運站": (25.0491675, 121.518667),
    "臺北轉運站": (25.0491675, 121.518667),
    "台北轉運站華陰街出口": (25.0491675, 121.518667),
    "臺北轉運站華陰街出口": (25.0491675, 121.518667),
    "台北車站": (25.0491868, 121.515245),
    "臺北車站": (25.0491868, 121.515245),
}

def load_location_index():
    """載入多來源座標索引 (GeoJSON 靜態檔案)"""
    index = {}
    if os.path.exists(STATION_GEOJSON):
        try:
            with open(STATION_GEOJSON, 'r', encoding='utf-8') as f:
                data = json.load(f)
                for feature in data.get('features', []):
                    prop = feature.get('properties', {})
                    name = prop.get('name') or prop.get('station_name') or prop.get('中文站名')
                    geom = feature.get('geometry', {})
                    coords = geom.get('coordinates')
                    if name and coords:
                        if geom.get('type') == 'Point':
                            index[name] = (float(coords[1]), float(coords[0]))
            logging.info(f"[*] 成功索引 {len(index)} 個車站點位")
        except Exception as e:
            logging.error(f"[*] 車站 GeoJSON 載入失敗: {e}")

    if os.path.exists(DISTRICT_GEOJSON):
        try:
            dist_count = 0
            with open(DISTRICT_GEOJSON, 'r', encoding='utf-8') as f:
                data = json.load(f)
                for feature in data.get('features', []):
                    prop = feature.get('properties', {})
                    name = prop.get('name') or prop.get('T_Name') or prop.get('district') or prop.get('T_NAME')
                    geom = feature.get('geometry', {})
                    coords = geom.get('coordinates')
                    if name and coords and name not in index:
                        try:
                            if geom.get('type') == 'Point':
                                lat, lng = float(coords[1]), float(coords[0])
                            else:
                                p = coords[0]
                                while isinstance(p[0], list): p = p[0]
                                lat, lng = float(p[1]), float(p[0])
                            index[name] = (lat, lng)
                            dist_count += 1
                        except: continue
            logging.info(f"[*] 成功索引 {dist_count} 個行政區中心點")
        except Exception as e:
            logging.error(f"[*] 行政區 GeoJSON 載入失敗: {e}")
    return index

def load_db_landmarks():
    """載入資料庫自定義地標索引"""
    global LANDMARKS_INDEX
    try:
        with get_db() as conn:
            rows = conn.execute("SELECT name, lat, lng FROM landmarks_index WHERE is_active = 1").fetchall()
            LANDMARKS_INDEX = {row['name']: (row['lat'], row['lng']) for row in rows}
        logging.info(f"[*] 成功加載 {len(LANDMARKS_INDEX)} 個資料庫自定義地標")
    except Exception as e:
        logging.error(f"[*] 自定義地標載入失敗: {e}")

# 初始化載入
LOCATION_INDEX = load_location_index()

@contextmanager
def get_db(db_path=DB_NAME):
    conn = sqlite3.connect(db_path, timeout=30)
    try:
        conn.row_factory = sqlite3.Row
        yield conn
    finally:
        conn.close()

def get_runtime_context_service():
    global runtime_context_service
    if RuntimeContextService is None:
        return None
    if runtime_context_service is None:
        runtime_context_service = RuntimeContextService(DB_NAME)
    return runtime_context_service

def ensure_runtime_context_schema():
    service = get_runtime_context_service()
    if service is None:
        if "RUNTIME_CONTEXT_IMPORT_ERROR" in globals():
            logging.warning(f"runtime context disabled: {RUNTIME_CONTEXT_IMPORT_ERROR}")
        return
    try:
        service.ensure_schema()
    except Exception as e:
        logging.warning(f"runtime context schema init failed: {e}")

def record_runtime_context_log(client, tag, message):
    service = get_runtime_context_service()
    if service is None:
        return
    try:
        result = service.record_system_log(client, tag, message or "")
        if result.get("recorded"):
            logging.info(
                "runtime context event: "
                f"{result.get('event_type')} actions={result.get('actions')} "
                f"audit={result.get('audit_count')} updates={result.get('updated_order_count')}"
            )
            if result.get("processing_error"):
                logging.warning(f"runtime context processing incomplete: {result.get('processing_error')}")
    except Exception as e:
        logging.warning(f"runtime context log ignored: {e}")

WIRE_LOG_TAGS = {
    "L01": "SHADOW_EVIDENCE",
    "L02": "CONSOLIDATED_DUPLICATE",
    "L03": "DUPLICATE_CLASSIFICATION",
    "L04": "COMPETITION_AUDIT",
    "L05": "CLAIM_REPLY_EVIDENCE",
    "L06": "DISPATCH_MENTION_EVIDENCE",
    "L07": "FOREGROUND_MESSAGE_EVIDENCE",
    "L08": "ATTEMPT_RECORD",
    "L09": "NOTIF_DROPPED",
    "L10": "AUTO_REPORT",
    "L11": "MANUAL_REPORT",
    "L12": "FAILED_ORDER",
    "L13": "FILTERED_NOISE",
    "L14": "ETA_FAIL",
    "L15": "ETA_DECISION",
    "L16": "ETA_OK",
    "L17": "ETA_REPLY_HELD",
    "L18": "ETA_REPLY_PREPARED",
    "L19": "ETA_REPLY_SENT",
    "L20": "AUTOMATION_TIMING",
    "L21": "INGEST_UPDATE_TIMING",
    "L22": "INPUT_STATE_DIAGNOSTIC",
    "L23": "LINE_EVENT_DIAGNOSTIC",
    "L24": "LINE_JUMP_DIAGNOSTIC",
    "L25": "LINE_JUMP_FALLBACK_LAUNCH",
    "L26": "LINE_JUMP_REQUESTED",
    "L27": "MENTION_FAIL_DIAGNOSTIC",
    "L28": "MENTION_TRACE",
    "L29": "NEARBY_FILTER_ETA",
    "L30": "NOTIF_SUPPRESSED",
    "L31": "PILOT_CONSENT",
    "L32": "REMOTE_GEOCODE_CACHE_SEEDED",
    "L33": "TRACKING_LOG",
    "L34": "REMOTE_PICKUP_RESOLVED",
    "L35": "LOCAL_PICKUP_RESOLVED",
    "L36": "REMOTE_DROPOFF_RESOLVED",
    "L37": "LOCAL_DROPOFF_RESOLVED",
}

WIRE_CLASSIFICATIONS = {
    "C01": "NOTIFICATION_UPDATE",
    "C02": "FOREGROUND_ORDER",
    "C03": "FOREGROUND_CLAIM_REPLY",
    "C04": "FOREGROUND_DISPATCH_MENTION",
    "C05": "SUSPECTED_DRIVER_CLAIM",
    "C06": "DISPATCHER_AT_TEXT",
    "C07": "SUSPECTED_CLAIM_REPLY",
    "C08": "PARTIAL_DUPLICATE",
    "C09": "EXACT_DUPLICATE",
}

WIRE_DUPLICATES = {
    "D01": "UNIQUE",
}

WIRE_ERRORS = {
    "E01": "google_maps_api_key_empty",
}

WIRE_STAGES = {
    "S01": "line_event_accepted",
    "S02": "line_input_found",
    "S03": "line_input_timeout",
    "S04": "line_bottom_force_failed",
    "S05": "line_bottom_forced",
    "S06": "automation_blocked",
    "S07": "automation_started",
    "S08": "mention_trigger_inserted",
    "S09": "mention_menu_seen",
    "S10": "mention_candidate_found",
    "S11": "mention_candidate_clicked",
    "S12": "mention_completed",
    "S13": "mention_skipped_mw",
    "S14": "mention_retry_started",
    "S15": "mention_retry_failed_hold",
    "S16": "road_pasted",
    "S17": "eta_wait_started",
    "S18": "eta_pasted",
    "S19": "send_clicked",
}

WIRE_REASONS = {
    "R01": "prefill_hold",
    "R02": "manual_payload_hold",
    "R03": "active_hold_for_review",
    "R04": "wrong_package_on_execute",
    "R05": "automation_disabled",
    "R06": "mention_auto_failed",
    "R07": "mention_duplicate_at",
    "R08": "debug_mode",
}

def decode_wire_log_tag(tag):
    text = str(tag or "").strip()
    return WIRE_LOG_TAGS.get(text.upper(), text)

def decode_wire_log_message(message):
    text = str(message or "")
    for code, value in WIRE_CLASSIFICATIONS.items():
        text = re.sub(
            rf"(?<![A-Za-z0-9_])c={re.escape(code)}(?=;|\s|$)",
            f"classification={value}",
            text,
        )
    for code, value in WIRE_DUPLICATES.items():
        text = re.sub(
            rf"(?<![A-Za-z0-9_])d={re.escape(code)}(?=;|\s|$)",
            f"duplicate_classification={value}",
            text,
        )
    for code, value in WIRE_ERRORS.items():
        text = re.sub(
            rf"(?<![A-Za-z0-9_])e={re.escape(code)}(?=;|\s|$)",
            value,
            text,
        )
    for code, value in WIRE_STAGES.items():
        text = re.sub(
            rf"(?<![A-Za-z0-9_]){re.escape(code)}(?=;|\s|$)",
            value,
            text,
        )
    for code, value in WIRE_REASONS.items():
        text = re.sub(
            rf"(?<![A-Za-z0-9_]){re.escape(code)}(?=;|\s|$|=|_)",
            value,
            text,
        )
    return text

def get_client_identity(payload=None):
    payload = payload or {}
    auth_code = (payload.get('auth_code') or request.headers.get('X-Auth-Code') or "").strip().upper()
    device_uid = (payload.get('device_uid') or request.headers.get('X-Device-Uid') or "").strip()
    return auth_code, device_uid

def get_client_app_metadata(payload=None):
    payload = payload or {}
    app_version = str(payload.get('app_version') or request.headers.get('X-App-Version') or "").strip()[:64]
    app_build_type = str(payload.get('app_build_type') or request.headers.get('X-App-Build-Type') or "").strip()[:32]
    app_package = str(payload.get('app_package') or request.headers.get('X-App-Package') or "").strip()[:128]
    app_cert_sha256 = normalize_sha256(payload.get('app_cert_sha256') or request.headers.get('X-App-Cert-Sha256') or "")[:128]
    app_integrity_status = str(payload.get('app_integrity_status') or request.headers.get('X-App-Integrity-Status') or "").strip()[:64]
    raw_version_code = payload.get('app_version_code') or request.headers.get('X-App-Version-Code')
    try:
        app_version_code = int(raw_version_code) if raw_version_code not in (None, "") else None
    except (TypeError, ValueError):
        app_version_code = None
    return app_version, app_version_code, app_build_type, app_package, app_cert_sha256, app_integrity_status

def update_client_app_metadata(auth_code, payload=None):
    app_version, app_version_code, app_build_type, app_package, app_cert_sha256, app_integrity_status = get_client_app_metadata(payload)
    if not any((app_version, app_version_code is not None, app_build_type, app_package, app_cert_sha256, app_integrity_status)):
        return
    with get_db() as conn:
        conn.execute("""UPDATE client_devices
                     SET app_version = COALESCE(NULLIF(?, ''), app_version),
                         app_version_code = COALESCE(?, app_version_code),
                         app_build_type = COALESCE(NULLIF(?, ''), app_build_type),
                         app_package = COALESCE(NULLIF(?, ''), app_package),
                         app_cert_sha256 = COALESCE(NULLIF(?, ''), app_cert_sha256),
                         app_integrity_status = COALESCE(NULLIF(?, ''), app_integrity_status)
                     WHERE auth_code = ?""",
                     (app_version, app_version_code, app_build_type, app_package, app_cert_sha256, app_integrity_status, auth_code))
        conn.commit()

def validate_client_identity_format(auth_code, device_uid=None):
    if not AUTH_CODE_PATTERN.fullmatch(auth_code or ""):
        return jsonify({"status": "error", "message": "invalid auth_code format"}), 400
    if device_uid and not DEVICE_UID_PATTERN.fullmatch(device_uid):
        return jsonify({"status": "error", "message": "invalid device_uid format"}), 400
    return None

def get_request_ip():
    for header in ("CF-Connecting-IP", "X-Real-IP", "X-Forwarded-For"):
        value = (request.headers.get(header) or "").strip()
        if value:
            return value.split(",")[0].strip()
    return request.remote_addr or ""

def record_token_security_event(conn, auth_code, device_uid, event_type, message, ip=None):
    conn.execute("""INSERT INTO token_security_events
                 (auth_code, device_uid, ip, event_type, endpoint, method, message, created_at)
                 VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)""",
                 (
                     (auth_code or "")[:64],
                     (device_uid or "")[:128],
                     (ip or get_request_ip())[:128],
                     (event_type or "")[:64],
                     (request.path or "")[:256],
                     (request.method or "")[:16],
                     (message or "")[:500],
                 ))

def block_auth_code(conn, auth_code, reason, ip=None, note=""):
    auth_code = (auth_code or "").strip().upper()
    if not auth_code:
        return
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn.execute("""INSERT INTO blocked_auth_codes
                 (auth_code, reason, first_seen_at, last_seen_at, last_ip, hit_count, note)
                 VALUES (?, ?, ?, ?, ?, 1, ?)
                 ON CONFLICT(auth_code) DO UPDATE SET
                     reason = excluded.reason,
                     last_seen_at = excluded.last_seen_at,
                     last_ip = excluded.last_ip,
                     hit_count = blocked_auth_codes.hit_count + 1,
                     note = CASE
                         WHEN excluded.note = '' THEN blocked_auth_codes.note
                         ELSE COALESCE(blocked_auth_codes.note, '') || '; ' || excluded.note
                     END""",
                 (auth_code[:64], reason[:80], now, now, (ip or "")[:128], note[:500]))

def block_device_uid(conn, device_uid, auth_code, reason, ip=None, note=""):
    device_uid = (device_uid or "").strip()
    if not device_uid:
        return
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    conn.execute("""INSERT INTO blocked_device_uids
                 (device_uid, auth_code, reason, first_seen_at, last_seen_at, last_ip, hit_count, note)
                 VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                 ON CONFLICT(device_uid) DO UPDATE SET
                     auth_code = excluded.auth_code,
                     reason = excluded.reason,
                     last_seen_at = excluded.last_seen_at,
                     last_ip = excluded.last_ip,
                     hit_count = blocked_device_uids.hit_count + 1,
                     note = CASE
                         WHEN excluded.note = '' THEN blocked_device_uids.note
                         ELSE COALESCE(blocked_device_uids.note, '') || '; ' || excluded.note
                     END""",
                 (device_uid[:128], (auth_code or "")[:64], reason[:80], now, now, (ip or "")[:128], note[:500]))

def blocked_auth_code_row(conn, auth_code):
    return conn.execute("SELECT * FROM blocked_auth_codes WHERE auth_code = ?", ((auth_code or "").strip().upper(),)).fetchone()

def blocked_device_uid_row(conn, device_uid):
    if not device_uid:
        return None
    return conn.execute("SELECT * FROM blocked_device_uids WHERE device_uid = ?", (device_uid.strip(),)).fetchone()

def validate_client_token(conn, auth_code, now, device_uid=None):
    ip = get_request_ip()
    blocked = blocked_auth_code_row(conn, auth_code)
    if blocked:
        record_token_security_event(conn, auth_code, device_uid, "blocked_token_rejected", str(blocked["reason"] or ""), ip)
        conn.commit()
        return None, (jsonify({"status": "error", "message": "token blocked"}), 403)

    token = conn.execute("SELECT * FROM client_tokens WHERE auth_code = ?", (auth_code,)).fetchone()
    if token is None:
        record_token_security_event(conn, auth_code, device_uid, "unknown_token", "auth_code not generated by onboarding/admin flow", ip)
        block_auth_code(conn, auth_code, "unknown_token", ip, "auto-blocked unknown auth_code")
        if device_uid:
            block_device_uid(conn, device_uid, auth_code, "unknown_token_bind_attempt", ip, "unknown token attempted UID binding")
        conn.commit()
        return None, (jsonify({"status": "error", "message": "unknown auth_code"}), 403)
    if int(token["is_active"]) != 1:
        record_token_security_event(conn, auth_code, device_uid, "inactive_token_rejected", "token disabled", ip)
        conn.commit()
        return None, (jsonify({"status": "error", "message": "token disabled"}), 403)
    if token["expires_at"] and str(token["expires_at"]) <= now:
        record_token_security_event(conn, auth_code, device_uid, "expired_token_rejected", "token expired", ip)
        conn.commit()
        return None, (jsonify({"status": "error", "message": "token expired"}), 403)
    if int(token["can_upload"]) != 1:
        record_token_security_event(conn, auth_code, device_uid, "non_upload_token_rejected", "token cannot upload", ip)
        conn.commit()
        return None, (jsonify({"status": "error", "message": "token cannot upload"}), 403)
    return token, None

def validate_client_app_integrity(payload=None):
    app_version, app_version_code, app_build_type, app_package, app_cert_sha256, app_integrity_status = get_client_app_metadata(payload)
    reasons = []

    if app_package and ALLOWED_APP_PACKAGES and app_package not in ALLOWED_APP_PACKAGES:
        reasons.append("package_not_allowed")
    if app_build_type.lower() == "release":
        if ALLOWED_APP_CERT_SHA256 and app_cert_sha256 not in ALLOWED_APP_CERT_SHA256:
            reasons.append("release_cert_not_allowed")
        if MIN_RELEASE_APP_VERSION_CODE and (app_version_code is None or app_version_code < MIN_RELEASE_APP_VERSION_CODE):
            reasons.append("release_version_too_old")
        if app_integrity_status and app_integrity_status not in ("OK", "CERT_EXPECTATION_MISSING"):
            reasons.append("client_integrity_status_" + app_integrity_status.lower())

    if APP_INTEGRITY_ENFORCE and reasons:
        return {
            "status": "error",
            "message": "app integrity rejected",
            "reasons": reasons,
        }
    return {
        "status": "ok",
        "reasons": reasons,
        "app_version": app_version,
        "app_version_code": app_version_code,
        "app_build_type": app_build_type,
        "app_package": app_package,
        "app_cert_sha256": app_cert_sha256,
        "app_integrity_status": app_integrity_status,
    }

def request_path_and_query():
    value = request.full_path or request.path or "/"
    if value.endswith("?"):
        value = value[:-1]
    return value or "/"

def validate_request_signature(client):
    signature = (request.headers.get("X-Req-Signature") or "").strip().upper()
    timestamp_ms = (request.headers.get("X-Req-Ts") or "").strip()
    nonce = (request.headers.get("X-Req-Nonce") or "").strip()
    body_hash = (request.headers.get("X-Req-Body-Sha256") or "").strip().upper()

    if not any((signature, timestamp_ms, nonce, body_hash)):
        if REQUEST_SIGNATURE_ENFORCE:
            return jsonify({"status": "error", "message": "request signature required"}), 401
        return None
    if not all((signature, timestamp_ms, nonce, body_hash)):
        return jsonify({"status": "error", "message": "request signature incomplete"}), 401
    if not re.fullmatch(r"[A-F0-9]{64}", signature):
        return jsonify({"status": "error", "message": "request signature invalid"}), 401
    if not re.fullmatch(r"[A-F0-9]{64}", body_hash):
        return jsonify({"status": "error", "message": "request body hash invalid"}), 401
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", nonce):
        return jsonify({"status": "error", "message": "request nonce invalid"}), 401
    try:
        ts = int(timestamp_ms)
    except ValueError:
        return jsonify({"status": "error", "message": "request timestamp invalid"}), 401

    now_ms = int(time.time() * 1000)
    if abs(now_ms - ts) > REQUEST_SIGNATURE_MAX_SKEW_MS:
        return jsonify({"status": "error", "message": "request timestamp expired"}), 401

    raw_body = request.get_data(cache=True) or b""
    expected_body_hash = hashlib.sha256(raw_body).hexdigest().upper()
    if not hmac.compare_digest(expected_body_hash, body_hash):
        return jsonify({"status": "error", "message": "request body hash mismatch"}), 401

    auth_code = str(client.get("auth_code") or "").strip().upper()
    device_uid = str(client.get("device_uid") or "").strip()
    app_cert_sha256 = normalize_sha256((client.get("app_integrity") or {}).get("app_cert_sha256") or "")
    key = f"{auth_code}:{device_uid}:{app_cert_sha256}".encode("utf-8")
    canonical = "\n".join([
        request.method.upper(),
        request_path_and_query(),
        timestamp_ms,
        nonce,
        body_hash,
        app_cert_sha256,
    ]).encode("utf-8")
    expected_signature = hmac.new(key, canonical, hashlib.sha256).hexdigest().upper()
    if not hmac.compare_digest(expected_signature, signature):
        return jsonify({"status": "error", "message": "request signature mismatch"}), 401

    nonce_key = f"{auth_code}:{nonce}"
    cutoff = now_ms - REQUEST_SIGNATURE_MAX_SKEW_MS
    with REQUEST_SIGNATURE_NONCES_LOCK:
        expired = [item for item, seen_ts in REQUEST_SIGNATURE_NONCES.items() if seen_ts < cutoff]
        for item in expired[:1000]:
            REQUEST_SIGNATURE_NONCES.pop(item, None)
        if nonce_key in REQUEST_SIGNATURE_NONCES:
            return jsonify({"status": "error", "message": "request nonce replayed"}), 401
        REQUEST_SIGNATURE_NONCES[nonce_key] = ts
    return None

def row_get(row, key, default=None):
    if row is None:
        return default
    try:
        return row[key]
    except (KeyError, IndexError):
        return default

def notify_telegram_async(bot_token, chat_ids, text, label):
    if not bot_token or not chat_ids:
        return

    def worker():
        url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        for chat_id in chat_ids:
            try:
                for chunk in chunk_telegram_text(text):
                    requests.post(
                        url,
                        json={"chat_id": chat_id, "text": chunk, "disable_web_page_preview": True},
                        timeout=5,
                    )
            except Exception as e:
                logging.warning(f"{label} Telegram notify failed: {e}")

    threading.Thread(target=worker, daemon=True).start()

def notify_owner_telegram(text):
    notify_telegram_async(ONBOARDING_BOT_TOKEN, OWNER_TELEGRAM_CHAT_IDS, text, "Owner")

def notify_report_telegram(text):
    notify_telegram_async(REPORT_BOT_TOKEN, REPORT_TELEGRAM_CHAT_IDS, text, "Report")

def chunk_telegram_text(text, limit=3600):
    text = text or ""
    if len(text) <= limit:
        return [text]
    chunks = []
    remaining = text
    while remaining:
        cut = remaining.rfind("\n", 0, limit)
        if cut < 800:
            cut = limit
        chunks.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    total = len(chunks)
    return [f"[{index + 1}/{total}]\n{chunk}" for index, chunk in enumerate(chunks)]

def redact_sensitive_log_text(text):
    text = str(text or "")
    text = re.sub(r"AIza[0-9A-Za-z_\-]{20,}", "[REDACTED_GOOGLE_API_KEY]", text)
    text = re.sub(r"\b\d{8,10}:[0-9A-Za-z_\-]{25,}\b", "[REDACTED_TELEGRAM_BOT_TOKEN]", text)
    return text

OWNER_REPORT_FIELD_LABELS = [
    "訂單ID",
    "原文全文",
    "解析片段",
    "內容",
    "發現符號",
    "解析上車",
    "解析下車",
    "發送訂單對象",
    "派單員",
    "時間",
    "備註",
    "原因",
    "風險",
    "規則",
    "來源",
    "疑似通知截斷",
    "通知欄位摘要",
    "合併種類",
    "保留訂單ID",
    "完整訂單ID",
    "單一上車點訂單ID",
    "群組",
    "上車",
    "下車",
    "時間差毫秒",
    "完整原文",
    "單一上車點原文",
]

def extract_labeled_field(text, label):
    text = str(text or "")
    marker = f"{label}:"
    start = text.find(marker)
    if start < 0:
        return ""
    start += len(marker)
    end = len(text)
    for next_label in OWNER_REPORT_FIELD_LABELS:
        if next_label == label:
            continue
        next_marker = f"\n{next_label}:"
        next_pos = text.find(next_marker, start)
        if next_pos >= 0:
            end = min(end, next_pos)
    return text[start:end].strip()

def regex_group(pattern, text):
    match = re.search(pattern, str(text or ""), re.S)
    return match.group(1).strip() if match else ""

def owner_report_type_cn(tag, message):
    tag = str(tag or "").strip().upper()
    reason = extract_labeled_field(message, "原因")
    truncated = extract_labeled_field(message, "疑似通知截斷")
    if tag == "CONSOLIDATED_DUPLICATE":
        return "1分鐘內同上車點合併，網格保留完整訂單"
    if tag == "NOTIF_DROPPED":
        reason_value = regex_group(r"reason=([^;]+);", message)
        if reason_value == "dispatcher_not_allowed":
            return "派單員白名單未命中，未進網格"
        if reason_value == "group_not_monitored":
            return "群組未監控，未進網格"
        if reason_value == "car_card_filtered":
            return "車卡雜訊，已過濾"
        return f"通知未進網格：{reason_value or '未分類'}"
    if tag == "ETA_FAIL":
        return "ETA 請求失敗，使用備選或人工確認"
    if tag == "MENTION_TRACE":
        return "標記流程追蹤，可能需要人工確認"
    if tag == "MANUAL_REPORT":
        return "使用者手動報修"
    if truncated == "是" or reason == "notification_truncated":
        return "截斷通知不送，目前無法解決"
    if reason == "pickup_only_missing_dropoff":
        return "單一上車點，非高風險，等待1分鐘內完整單合併"
    if reason.startswith("parser_risk"):
        return "解析風險，預填不送出"
    if tag == "FAILED_ORDER":
        return "解析失敗訂單"
    return "APP 報修事件"

def should_notify_owner_for_log(tag, message):
    tag = str(tag or "").strip().upper()
    message = str(message or "")
    reason = extract_labeled_field(message, "原因")
    truncated = extract_labeled_field(message, "疑似通知截斷")
    if tag in ("COMPETITION_AUDIT", "CLAIM_REPLY_EVIDENCE", "DISPATCH_MENTION_EVIDENCE"):
        return False
    if tag == "NOTIF_DROPPED":
        reason_value = regex_group(r"reason=([^;]+);", message)
        if reason_value == "car_card_filtered":
            return False
        if reason_value == "dispatcher_not_allowed" and is_car_card_noise_text(message):
            return False
    if tag in ("AUTO_REPORT", "MANUAL_REPORT", "FAILED_ORDER"):
        if reason == "notification_truncated" or truncated == "是":
            return False
        if reason == "pickup_only_missing_dropoff":
            return False
    return True

def is_car_card_noise_text(text):
    compact = re.sub(r"\s+", "", str(text or ""))
    if not compact:
        return False
    has_order_cue = any(cue in compact for cue in ("[P_TAG]", "[D_TAG]", "上車", "下車", "目地", "目的", "⬆", "⬇", "📍"))
    compact_without_boarding_reminder = compact.replace("請準時上車", "").replace("準時上車", "")
    if compact_without_boarding_reminder != compact:
        has_order_cue = any(cue in compact_without_boarding_reminder for cue in ("[P_TAG]", "[D_TAG]", "上車", "下車", "目地", "目的", "⬆", "⬇", "📍"))
    keywords = ("車號", "車型", "車牌", "車色", "優質司機", "司機：", "駕駛：", "車卡")
    keyword_count = sum(1 for keyword in keywords if keyword.replace(" ", "") in compact)
    has_driver_number_template = bool(re.search(r"編號\s*[：:]\s*\d+", text)) and any(mark in compact for mark in ("Ⓜ", "𝓜", "ღ", "•••"))
    has_shared_ride_card = "共乘資訊" in compact and keyword_count >= 2
    has_dense_field_card = keyword_count >= 4
    return (not has_order_cue) and (has_driver_number_template or has_shared_ride_card or has_dense_field_card)

def format_owner_log_notification(client, tag, message):
    tag = str(tag or "").strip().upper()
    safe_message = redact_sensitive_log_text(message)
    report_type = owner_report_type_cn(tag, safe_message)

    if tag == "CONSOLIDATED_DUPLICATE":
        return "\n".join([
            "Robotaxi 合併通知",
            "",
            f"報修種類: {report_type}",
            f"群組: {extract_labeled_field(safe_message, '群組')}",
            f"發送訂單對象: {extract_labeled_field(safe_message, '發送訂單對象')}",
            f"保留訂單ID: {extract_labeled_field(safe_message, '保留訂單ID')}",
            f"完整訂單ID: {extract_labeled_field(safe_message, '完整訂單ID')}",
            f"單一上車點訂單ID: {extract_labeled_field(safe_message, '單一上車點訂單ID')}",
            f"上車: {extract_labeled_field(safe_message, '上車')}",
            f"下車: {extract_labeled_field(safe_message, '下車')}",
            f"時間差毫秒: {extract_labeled_field(safe_message, '時間差毫秒')}",
            "",
            "完整原文:",
            extract_labeled_field(safe_message, "完整原文"),
            "",
            "單一上車點原文:",
            extract_labeled_field(safe_message, "單一上車點原文"),
        ]).strip()

    group = extract_labeled_field(safe_message, "來源") or regex_group(r"group=([^;]+);", safe_message)
    dispatcher = (
        extract_labeled_field(safe_message, "發送訂單對象") or
        extract_labeled_field(safe_message, "派單員") or
        regex_group(r"dispatcher=([^;]+);", safe_message)
    )
    raw_text = (
        extract_labeled_field(safe_message, "原文全文") or
        extract_labeled_field(safe_message, "內容") or
        regex_group(r"excerpt=([^\n]+)", safe_message) or
        safe_message
    )
    lines = [
        "Robotaxi 報修通知",
        "",
        f"報修種類: {report_type}",
        f"群組: {group or '(未取得)'}",
        f"發送訂單對象: {dispatcher or '(未取得)'}",
        f"Token: {client.get('auth_code', '')}",
        f"時間: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "原文:",
        raw_text,
    ]
    pickup = extract_labeled_field(safe_message, "解析上車")
    dropoff = extract_labeled_field(safe_message, "解析下車")
    reason = extract_labeled_field(safe_message, "原因")
    risks = extract_labeled_field(safe_message, "風險")
    if any((pickup, dropoff, reason, risks)):
        lines.extend([
            "",
            "解析結果:",
            f"上車: {pickup}",
            f"下車: {dropoff}",
            f"原因: {reason}",
            f"風險: {risks}",
        ])
    return "\n".join(lines).strip()

def maybe_notify_owner_for_log(client, tag, message):
    tag = str(tag or "").strip().upper()
    if tag not in OWNER_TELEGRAM_LOG_TAGS:
        return
    if not should_notify_owner_for_log(tag, message):
        return
    text = format_owner_log_notification(client, tag, message)
    notify_report_telegram(text)

def notify_owner_device_bound(client, device_uid, ip, bound_at):
    auth_code = (client or {}).get("auth_code", "").strip().upper()
    if not auth_code or auth_code == "TEST999":
        return
    text = (
        "Robotaxi Token 已完成 UID 綁定\n\n"
        f"Token: {auth_code}\n"
        f"角色: {(client or {}).get('role', '')}\n"
        f"名稱: {(client or {}).get('display_name', '') or '(none)'}\n"
        f"UID: {device_uid}\n"
        f"IP: {ip or '(unknown)'}\n"
        f"時間: {bound_at}"
    )
    notify_owner_telegram(text)

def require_client_binding(payload=None):
    auth_code, device_uid = get_client_identity(payload)
    if not auth_code:
        return None, (jsonify({"status": "error", "message": "missing auth_code"}), 401)
    format_error = validate_client_identity_format(auth_code, device_uid)
    if format_error:
        return None, format_error

    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    ip = get_request_ip()
    with get_db() as conn:
        if device_uid:
            blocked_device = blocked_device_uid_row(conn, device_uid)
            if blocked_device:
                record_token_security_event(
                    conn,
                    auth_code,
                    device_uid,
                    "blocked_device_rejected",
                    str(blocked_device["reason"] or ""),
                    ip,
                )
                conn.commit()
                return None, (jsonify({"status": "error", "message": "device blocked"}), 403)

        token, token_error = validate_client_token(conn, auth_code, now, device_uid)
        if token_error:
            return None, token_error
        app_integrity = validate_client_app_integrity(payload)
        if app_integrity.get("status") == "error":
            logging.warning(f"APP integrity rejected: token={auth_code} reasons={app_integrity.get('reasons')}")
            record_token_security_event(conn, auth_code, device_uid, "app_integrity_rejected", ",".join(app_integrity.get("reasons") or []), ip)
            conn.commit()
            return None, (jsonify(app_integrity), 403)

        client = {
            "auth_code": auth_code,
            "device_uid": device_uid,
            "role": token["role"],
            "display_name": token["display_name"],
            "expires_at": token["expires_at"],
            "can_debug": int(token["can_debug"]) == 1,
            "automation_enabled": int(token["automation_enabled"]) == 1,
            "observe_only": int(token["observe_only"]) == 1,
            "premium_enabled": (
                int(row_get(token, "premium_enabled", 0) or 0) == 1
                or str(token["role"] or "").lower() in ("developer", "admin")
            ),
            "app_integrity": app_integrity,
        }

        signature_error = validate_request_signature(client)
        if signature_error:
            return None, signature_error

        if not device_uid:
            if ENFORCE_CLIENT_UID_BINDING:
                return None, (jsonify({"status": "error", "message": "missing device_uid"}), 401)
            return client, None

        row = conn.execute("SELECT * FROM client_devices WHERE auth_code = ?", (auth_code,)).fetchone()
        if row is None:
            conn.execute("""INSERT INTO client_devices
                         (auth_code, device_uid, first_seen, last_seen, last_ip, is_active)
                         VALUES (?, ?, ?, ?, ?, 1)""",
                         (auth_code, device_uid, now, now, ip))
            conn.commit()
            logging.info(f"新裝置綁定: token={auth_code} role={token['role']} uid={device_uid}")
            notify_owner_device_bound(client, device_uid, ip, now)
        elif int(row["is_active"]) != 1:
            record_token_security_event(conn, auth_code, device_uid, "inactive_device_rejected", "device disabled", ip)
            conn.commit()
            return None, (jsonify({"status": "error", "message": "device disabled"}), 403)
        elif row["device_uid"] != device_uid:
            logging.warning(f"UID 綁定拒絕: token={auth_code} expected={row['device_uid']} got={device_uid}")
            record_token_security_event(conn, auth_code, device_uid, "uid_mismatch_rejected", f"expected={row['device_uid']}", ip)
            conn.commit()
            return None, (jsonify({"status": "error", "message": "token already bound to another device"}), 403)
        else:
            conn.execute("UPDATE client_devices SET last_seen = ?, last_ip = ? WHERE auth_code = ?",
                         (now, ip, auth_code))
            conn.commit()
    return client, None

def is_b_machine_request():
    token = (request.headers.get("X-B-Token") or "").strip()
    return bool(B_ACCESS_TOKEN) and token == B_ACCESS_TOKEN

def require_developer_client(payload=None):
    client, error = require_client_binding(payload)
    if error:
        return None, error
    if client.get("role") not in ("developer", "admin"):
        return None, (jsonify({"status": "error", "message": "developer role required"}), 403)
    return client, None

def require_developer_or_b_machine(payload=None):
    if is_b_machine_request():
        return {
            "auth_code": "B_MACHINE",
            "device_uid": "",
            "role": "b_machine",
            "display_name": "Logic engine",
            "can_debug": True,
            "automation_enabled": False,
            "observe_only": True
        }, None
    return require_developer_client(payload)

def can_use_model_first_resolver(client):
    auth_code = str((client or {}).get("auth_code") or "").strip().upper()
    role = str((client or {}).get("role") or "").strip().lower()
    return (
        bool((client or {}).get("can_debug"))
        and role in ("developer", "admin")
        and auth_code in MODEL_FIRST_ALLOWED_AUTH_CODES
    )

def client_maps_api_key(client):
    auth_code = (client or {}).get("auth_code", "").strip().upper()
    if not auth_code:
        return "", "none"
    if auth_code == "TEST999":
        if DEVELOPER_MAPS_API_KEY:
            return DEVELOPER_MAPS_API_KEY, "developer"
        return "", "none"
    if auth_code in DRIVER_MAPS_API_KEY_EXCLUDED_AUTH_CODES:
        return "", "none"
    if DRIVER_MAPS_API_KEY:
        return DRIVER_MAPS_API_KEY, "driver_shared"
    return "", "none"

def haversine_km(lat1, lon1, lat2, lon2):
    if None in [lat1, lon1, lat2, lon2]: return 0.0
    try:
        lon1, lat1, lon2, lat2 = map(radians, [float(lon1), float(lat1), float(lon2), float(lat2)])
        dlon, dlat = lon2 - lon1, lat2 - lat1
        a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
        return 2 * asin(sqrt(a)) * 6371
    except: return 0.0

def is_valid_taiwan_coord(lat, lng):
    try:
        lat, lng = float(lat), float(lng)
        return 20.0 <= lat <= 26.5 and 118.0 <= lng <= 123.5 and not (lat == 0.0 and lng == 0.0)
    except (TypeError, ValueError):
        return False

def clean_client_coord(lat, lng):
    if is_valid_taiwan_coord(lat, lng):
        return float(lat), float(lng)
    return None, None

def get_tdx_token():
    global tdx_auth_state
    if time.time() < tdx_auth_state["expiry"]: return tdx_auth_state["token"]
    if not TDX_CLIENT_ID: return None
    try:
        res = requests.post("https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token",
                            data={"grant_type": "client_credentials", "client_id": TDX_CLIENT_ID, "client_secret": TDX_CLIENT_SECRET}, timeout=10).json()
        tdx_auth_state = {"token": res["access_token"], "expiry": time.time() + res["expires_in"] - 60}
        return tdx_auth_state["token"]
    except: return None

INVALID_GEOCODE_VALUES = {"地址解析中...", "狀態變更", "未知"}
COORDINATE_PAIR_RE = re.compile(r"(-?\d{1,3}(?:\.\d+)?)\s*[,，]\s*(-?\d{1,3}(?:\.\d+)?)")
CODE_FRAGMENT_RE = re.compile(r"^[A-Za-z]\s*\d{1,4}\.?$")
PARTIAL_ADMIN_RE = re.compile(r"(?:市|縣|區|鄉|鎮)[\u4e00-\u9fff]{1,2}$")
ADMIN_AREA_RE = re.compile(r"^[\u4e00-\u9fff]{1,8}(?:市|縣|區|鄉|鎮)$")
EXPLICIT_ADDRESS_RE = re.compile(r"(?:路|街|大道|段|巷|弄|號|村|里)")
BARE_ROAD_RE = re.compile(
    r"^[\u4e00-\u9fff]{2,16}(?:路|街|大道|巷|弄)(?:[一二三四五六七八九十]+段)?$"
)
GOOGLE_PICKUP_PREFETCH_REJECT_RE = re.compile(
    r"(?:備註|轉帳|先轉|前轉|禁菸|無菸|行李|乘客|人數|回金|車卡|派單|已上車|已下車|取消)"
)
GOOGLE_PICKUP_PREFETCH_POI_RE = re.compile(
    r"(?:機場|車站|捷運|醫院|診所|大學|學院|高中|國中|國小|百貨|商場|影城|大巨蛋|社區|大樓|公園|夜市|市場|飯店|酒店|餐廳|夜店|酒吧|KTV|麥當勞|肯德基|摩斯|星巴克|門市|分店|ATT|WAVE)",
    re.IGNORECASE,
)

def normalize_geocode_query(address):
    return re.sub(r"\s+", "", str(address or "").strip())

def extract_coordinate_pair(address):
    match = COORDINATE_PAIR_RE.search(str(address or ""))
    if not match:
        return None
    try:
        lat, lng = float(match.group(1)), float(match.group(2))
        if 21.0 <= lat <= 26.5 and 119.0 <= lng <= 123.5:
            return lat, lng
    except ValueError:
        pass
    return None

def lookup_landmark(address):
    compact = normalize_geocode_query(address)
    for loc_name, coords in sorted(STATIC_LANDMARK_ALIASES.items(), key=lambda item: len(item[0]), reverse=True):
        loc_compact = normalize_geocode_query(loc_name)
        if loc_compact and (loc_compact in compact or (len(compact) >= 3 and compact in loc_compact)):
            return coords[0], coords[1]
    if address in LANDMARKS_INDEX:
        return LANDMARKS_INDEX[address]
    for loc_name, coords in sorted(LANDMARKS_INDEX.items(), key=lambda item: len(item[0]), reverse=True):
        loc_compact = normalize_geocode_query(loc_name)
        if loc_compact and (loc_compact in compact or (len(compact) >= 3 and compact in loc_compact)):
            return coords[0], coords[1]
    return None

def lookup_local_exact(address):
    if address in LOCATION_INDEX:
        return LOCATION_INDEX[address]
    compact = normalize_geocode_query(address)
    for loc_name, coords in LOCATION_INDEX.items():
        if normalize_geocode_query(loc_name) == compact:
            return coords[0], coords[1]
    return None

def lookup_local_contains(address):
    compact = normalize_geocode_query(address)
    for loc_name, coords in sorted(LOCATION_INDEX.items(), key=lambda item: len(item[0]), reverse=True):
        loc_compact = normalize_geocode_query(loc_name)
        if loc_compact and (loc_compact in compact or (len(compact) >= 3 and compact in loc_compact)):
            return coords[0], coords[1]
    return None

def get_cached_location(address):
    with get_db() as conn:
        cache = conn.execute("SELECT lat, lng FROM address_cache WHERE address = ?", (address,)).fetchone()
        if cache:
            return cache['lat'], cache['lng']
    return None

def save_location_cache(address, lat, lng, source):
    try:
        with get_db() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO address_cache (address, lat, lng, source) VALUES (?, ?, ?, ?)",
                (address, lat, lng, source)
            )
            conn.commit()
    except Exception as e:
        logging.warning(f"地址快取寫入失敗: {address} | source={source} | {e}")

def is_probably_truncated_geocode(address):
    compact = normalize_geocode_query(address)
    if not compact or compact in INVALID_GEOCODE_VALUES:
        return True
    if len(compact) <= 1:
        return True
    if CODE_FRAGMENT_RE.fullmatch(compact):
        return True
    if PARTIAL_ADMIN_RE.search(compact) and not EXPLICIT_ADDRESS_RE.search(compact):
        return True
    if len(compact) <= 3 and not ADMIN_AREA_RE.fullmatch(compact) and not re.fullmatch(r"[\u4e00-\u9fff]{2,4}", compact):
        return True
    return False

def is_ambiguous_bare_road_geocode(address):
    compact = normalize_geocode_query(address)
    if not compact:
        return False
    if re.search(r"\d|號", compact):
        return False
    if re.search(r"(?:市|縣|區|鄉|鎮)", compact):
        return False
    return bool(BARE_ROAD_RE.fullmatch(compact))

def classify_geocode_query(address):
    compact = normalize_geocode_query(address)
    if is_probably_truncated_geocode(compact):
        return "blocked_truncated"
    if EXPLICIT_ADDRESS_RE.search(compact) and re.search(r"\d", compact):
        return "explicit_address"
    if ADMIN_AREA_RE.fullmatch(compact):
        return "admin_area"
    if len(compact) <= 4 and re.fullmatch(r"[\u4e00-\u9fff]+", compact):
        return "broad_area"
    return "poi_or_text"

def is_google_pickup_prefetch_allowed(address):
    """Allow Google fallback only for pickup text that is safe enough to cache."""
    compact = normalize_geocode_query(address)
    if not compact or GOOGLE_PICKUP_PREFETCH_REJECT_RE.search(compact):
        return False
    if is_ambiguous_bare_road_geocode(compact):
        return False

    query_type = classify_geocode_query(compact)
    if query_type in ("blocked_truncated", "admin_area"):
        return False
    if query_type == "explicit_address":
        return True
    if query_type == "poi_or_text":
        if GOOGLE_PICKUP_PREFETCH_POI_RE.search(compact):
            return True
        if re.search(r"[\u4e00-\u9fff]", compact) and len(compact) >= 5:
            return True
        if re.search(r"[A-Za-z]", compact) and len(compact) >= 4:
            return True
    if query_type == "broad_area":
        return bool(GOOGLE_PICKUP_PREFETCH_POI_RE.search(compact))
    return False

def google_geocode(address):
    maps_key = server_geocode_api_key()
    if not maps_key:
        return None
    try:
        res = requests.get(
            "https://maps.googleapis.com/maps/api/geocode/json",
            params={"address": address, "key": maps_key, "language": "zh-TW", "region": "tw"},
            timeout=5
        ).json()
        status = res.get("status")
        if status == "OK" and res.get("results"):
            loc = res["results"][0]["geometry"]["location"]
            lat, lng = loc["lat"], loc["lng"]
            save_location_cache(address, lat, lng, "GOOGLE")
            return lat, lng
        logging.info(f"Google geocode 未命中: {address} | status={status} | error={res.get('error_message', '')}")
    except Exception as e:
        logging.warning(f"Google geocode 失敗: {address} | {e}")
    return None

def tdx_geocode(address):
    token = get_tdx_token()
    if not token:
        return None
    try:
        safe_address = str(address).replace("'", "")
        tdx_url = f"https://tdx.transportdata.tw/api/basic/v2/GIS/Station/AdminBox/NearBy?$filter=contains(StationName/Zh_tw, '{safe_address}')&$top=1&$format=JSON"
        headers = {"authorization": f"Bearer {token}"}
        res = requests.get(tdx_url, headers=headers, timeout=5).json()
        if res and len(res) > 0:
            pos = res[0].get('StationPosition', {})
            lat, lng = pos.get('PositionLat'), pos.get('PositionLon')
            if lat and lng:
                save_location_cache(address, lat, lng, "TDX")
                return lat, lng
    except Exception as e:
        logging.warning(f"TDX geocode 失敗: {address} | {e}")
    return None

def resolve_local_location(address):
    """Resolve only from trusted local inputs without calling external providers."""
    if not address:
        return None, None

    address = str(address).strip()
    coordinate = extract_coordinate_pair(address)
    if coordinate:
        return coordinate

    if classify_geocode_query(address) == "blocked_truncated":
        return None, None

    landmark = lookup_landmark(address)
    if landmark:
        return landmark

    cached = get_cached_location(address)
    if cached:
        return cached

    local_exact = lookup_local_exact(address)
    if local_exact:
        return local_exact

    return None, None

def update_matching_unresolved_orders(conn, landmark_name, lat, lng):
    like_value = f"%{landmark_name}%"
    conn.execute(
        """UPDATE captured_orders
           SET lat = ?, lng = ?, status = 'PENDING'
           WHERE road_name IS NOT NULL
             AND road_name != ''
             AND (road_name = ? OR road_name LIKE ?)
             AND (lat IS NULL OR lng IS NULL OR lat = 0 OR lng = 0)""",
        (lat, lng, landmark_name, like_value)
    )
    conn.execute(
        """UPDATE captured_orders
           SET dest_lat = ?, dest_lng = ?, status = 'PENDING'
           WHERE dest_name IS NOT NULL
             AND dest_name != ''
             AND (dest_name = ? OR dest_name LIKE ?)
             AND (dest_lat IS NULL OR dest_lng IS NULL OR dest_lat = 0 OR dest_lng = 0)""",
        (lat, lng, landmark_name, like_value)
    )

def resolve_location(address):
    """依地址類型選擇解析來源，避免明確地址被 local 行政區中心點誤吃。"""
    if not address:
        return None, None

    address = str(address).strip()
    coordinate = extract_coordinate_pair(address)
    if coordinate:
        return coordinate

    initial_query_type = classify_geocode_query(address)
    if initial_query_type == "blocked_truncated":
        logging.info(f"Blocked truncated geocode input before local/cache lookup: {address}")
        return None, None

    landmark = lookup_landmark(address)
    if landmark:
        return landmark

    cached = get_cached_location(address)
    if cached:
        return cached

    query_type = initial_query_type
    if query_type == "blocked_truncated":
        logging.info(f"座標解析略過疑似截斷字串: {address}")
        return None, None

    local_exact = lookup_local_exact(address)
    if local_exact:
        return local_exact

    if query_type in ("explicit_address", "poi_or_text"):
        result = google_geocode(address) or tdx_geocode(address)
        if result:
            return result
    else:
        result = local_exact or google_geocode(address) or lookup_local_contains(address) or tdx_geocode(address)
        if result:
            return result

    logging.info(f"座標解析未命中: {address} | type={query_type}")
    return None, None

def resolve_pickup_prefetch_location(address, allow_google=False):
    """Resolve pickup coordinates for APP prefetch; Google hits only seed address_cache."""
    if not address:
        return None, None, "empty"

    address = str(address).strip()
    lat, lng = resolve_local_location(address)
    if is_valid_taiwan_coord(lat, lng):
        return lat, lng, "local"

    if is_ambiguous_bare_road_geocode(address):
        logging.info(f"Blocked ambiguous bare road geocode input: {address}")
        return None, None, "blocked_bare_road"

    if classify_geocode_query(address) != "blocked_truncated":
        local_contains = lookup_local_contains(address)
        if local_contains and is_valid_taiwan_coord(local_contains[0], local_contains[1]):
            return local_contains[0], local_contains[1], "local_contains"

    if not allow_google:
        return None, None, "local_miss"

    if not is_google_pickup_prefetch_allowed(address):
        logging.info(f"Blocked unsafe Google pickup prefetch seed: {address}")
        return None, None, "blocked_unsafe"

    result = google_geocode(address)
    if result and is_valid_taiwan_coord(result[0], result[1]):
        return result[0], result[1], "google_cache"

    return None, None, "google_miss"

def geocoding_worker():
    while True:
        try:
            with get_db() as conn:
                pending = conn.execute("SELECT id, road_name, dest_name, lat, lng FROM captured_orders WHERE status = 'PENDING' LIMIT 10").fetchall()
            for row in pending:
                # [修正] 如果已有經緯度(來自APP)，則跳過解析，直接更新距離
                p_lat, p_lng = row['lat'], row['lng']
                if not is_valid_taiwan_coord(p_lat, p_lng):
                    p_lat, p_lng = resolve_location(row['road_name'])

                d_lat, d_lng = resolve_location(row['dest_name'])
                dist = haversine_km(p_lat, p_lng, d_lat, d_lng)
                next_status = 'COMPLETED' if (
                    is_valid_taiwan_coord(p_lat, p_lng) and is_valid_taiwan_coord(d_lat, d_lng)
                ) else 'GEOCODE_PARTIAL'
                with get_db() as conn:
                    conn.execute("UPDATE captured_orders SET lat=?, lng=?, dest_lat=?, dest_lng=?, distance=?, status=? WHERE id=?",
                                 (p_lat, p_lng, d_lat, d_lng, dist, next_status, row['id']))
                    conn.commit()
        except: pass
        time.sleep(5)

@app.after_request
def after_request(response):
    response.headers.add('Access-Control-Allow-Origin', '*')
    response.headers.add('Access-Control-Allow-Headers', 'Content-Type,Authorization')
    response.headers.add('Access-Control-Allow-Methods', 'GET,PUT,POST,DELETE,OPTIONS')
    return response

@app.route('/healthz', methods=['GET'])
def healthz():
    return jsonify({
        "status": "ok",
        "service": "robotaxi-api",
        "runtime_context_available": RuntimeContextService is not None,
    })

@app.route('/a/f', methods=['GET'])
@app.route('/get_filters', methods=['GET'])
def get_filters():
    client, error = require_client_binding()
    if error:
        return error
    try:
        with get_db() as conn:
            rows = conn.execute("SELECT pattern FROM unicode_filters WHERE is_active = 1").fetchall()
            patterns = [row['pattern'] for row in rows]
            return jsonify({"status": "success", "data": patterns})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/add_filter', methods=['POST'])
def add_filter():
    client, error = require_developer_client()
    if error:
        return error
    d = request.json
    try:
        with get_db() as conn:
            conn.execute("INSERT OR IGNORE INTO unicode_filters (pattern, description) VALUES (?, ?)",
                         (d.get('pattern'), d.get('description', 'Manual')))
            conn.commit()
        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/get_tags', methods=['GET'])
def get_tags():
    client, error = require_client_binding()
    if error:
        return error
    try:
        with get_db() as conn:
            rows = conn.execute("SELECT pattern, tag_type FROM dynamic_tags WHERE is_active = 1").fetchall()
            return jsonify({"status": "success", "data": [dict(r) for r in rows]})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/add_tag', methods=['POST'])
def add_tag():
    client, error = require_developer_client()
    if error:
        return error
    d = request.json
    try:
        with get_db() as conn:
            conn.execute("INSERT OR IGNORE INTO dynamic_tags (pattern, tag_type, description) VALUES (?, ?, ?)",
                         (d.get('pattern'), d.get('tag_type', 'P'), d.get('description', 'Manual')))
            conn.commit()
        return jsonify({"status": "success"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/add_landmark', methods=['POST'])
def add_landmark():
    client, error = require_developer_client()
    if error:
        return error
    data = request.json
    name, lat, lng = data.get('name'), data.get('lat'), data.get('lng')
    category = data.get('category', 'custom')
    if not name or lat is None or lng is None:
        return jsonify({"status": "error", "message": "缺少必要欄位"}), 400
    try:
        with get_db() as conn:
            conn.execute("INSERT OR REPLACE INTO landmarks_index (name, lat, lng, category) VALUES (?, ?, ?, ?)",
                         (name, lat, lng, category))
            update_matching_unresolved_orders(conn, name, lat, lng)
            conn.commit()
        load_db_landmarks()
        return jsonify({"status": "success", "message": f"地標 {name} 已儲存"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/get_landmarks', methods=['GET'])
def get_landmarks():
    client, error = require_developer_client()
    if error:
        return error
    try:
        with get_db() as conn:
            rows = conn.execute("SELECT * FROM landmarks_index ORDER BY id DESC").fetchall()
            return jsonify({"status": "success", "data": [dict(r) for r in rows]})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/delete_landmark', methods=['POST'])
def delete_landmark():
    client, error = require_developer_client()
    if error:
        return error
    data = request.json
    landmark_id = data.get('id')
    try:
        with get_db() as conn:
            conn.execute("DELETE FROM landmarks_index WHERE id = ?", (landmark_id,))
            conn.commit()
        load_db_landmarks()
        return jsonify({"status": "success", "message": "地標已刪除"})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/api/geocode', methods=['GET'])
def api_geocode():
    client, error = require_client_binding()
    if error:
        return error
    addr = request.args.get('address')
    local_only = request.args.get('local_only', '').lower() in ('1', 'true', 'yes')
    allow_google = request.args.get('allow_google', '').lower() in ('1', 'true', 'yes')
    if local_only:
        lat, lng = resolve_local_location(addr)
        return jsonify({"status": "success", "mode": "local_only", "lat": lat, "lng": lng})

    if allow_google:
        lat, lng, mode = resolve_pickup_prefetch_location(addr, allow_google=True)
        return jsonify({"status": "success", "mode": mode, "lat": lat, "lng": lng})

    lat, lng = resolve_location(addr)
    return jsonify({"status": "success", "mode": "full", "lat": lat, "lng": lng})

@app.route('/api/cache_geocode', methods=['POST'])
def api_cache_geocode():
    data = request.get_json(silent=True) or {}
    client, error = require_developer_or_b_machine(data)
    if error:
        return error

    address = str(data.get('address') or '').strip()
    try:
        lat = float(data.get('lat'))
        lng = float(data.get('lng'))
    except (TypeError, ValueError):
        return jsonify({"status": "error", "message": "invalid_coordinate"}), 400

    if not address:
        return jsonify({"status": "error", "message": "empty_address"}), 400
    if not is_valid_taiwan_coord(lat, lng):
        return jsonify({"status": "error", "message": "invalid_coordinate"}), 400
    if classify_geocode_query(address) == "blocked_truncated":
        return jsonify({"status": "error", "message": "blocked_truncated"}), 400

    source = str(data.get('source') or 'APP_GEOCODE').strip()[:40]
    save_location_cache(address, lat, lng, source)
    return jsonify({"status": "success", "address": address, "lat": lat, "lng": lng, "source": source})

@app.route('/get_unresolved_geocodes', methods=['GET'])
def get_unresolved_geocodes():
    client, error = require_developer_client()
    if error:
        return error
    limit = int(request.args.get('limit', 100))
    invalid_values = ("", "地址解析中...", "狀態變更", "未知", "無指定")
    results = []
    try:
        with get_db() as conn:
            pickup_rows = conn.execute("""
                SELECT road_name AS name, 'pickup' AS role, COUNT(*) AS count,
                       MAX(timestamp) AS latest_ts, MIN(timestamp) AS first_ts
                FROM captured_orders
                WHERE road_name IS NOT NULL
                  AND TRIM(road_name) NOT IN (?, ?, ?, ?, ?)
                  AND (lat IS NULL OR lng IS NULL OR lat = 0 OR lng = 0)
                GROUP BY road_name
            """, invalid_values).fetchall()
            dest_rows = conn.execute("""
                SELECT dest_name AS name, 'destination' AS role, COUNT(*) AS count,
                       MAX(timestamp) AS latest_ts, MIN(timestamp) AS first_ts
                FROM captured_orders
                WHERE dest_name IS NOT NULL
                  AND TRIM(dest_name) NOT IN (?, ?, ?, ?, ?)
                  AND (dest_lat IS NULL OR dest_lng IS NULL OR dest_lat = 0 OR dest_lng = 0)
                GROUP BY dest_name
            """, invalid_values).fetchall()

        for row in list(pickup_rows) + list(dest_rows):
            item = dict(row)
            item["name"] = str(item.get("name") or "").strip()
            if item["name"]:
                results.append(item)
        results.sort(key=lambda item: (item.get("count", 0), item.get("latest_ts") or ""), reverse=True)
        return jsonify({"status": "success", "count": len(results[:limit]), "data": results[:limit]})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route('/register_device', methods=['POST'])
def register_device():
    d = request.get_json(silent=True) or {}
    client, error = require_client_binding(d)
    if error:
        return error
    update_client_app_metadata(client["auth_code"], d)
    maps_api_key, maps_api_key_source = client_maps_api_key(client)
    return jsonify({
        "status": "success",
        "auth_code": client["auth_code"],
        "device_uid": client["device_uid"],
        "role": client["role"],
        "display_name": client["display_name"],
        "expires_at": client["expires_at"],
        "binding": "active",
        "automation_enabled": client["automation_enabled"],
        "observe_only": client["observe_only"],
        "premium_enabled": bool(client.get("premium_enabled", False)),
        "maps_api_key": maps_api_key,
        "maps_api_key_source": maps_api_key_source,
        "security_policy_version": 1,
        "app_integrity_enforced": APP_INTEGRITY_ENFORCE
    }), 200

@app.route('/client_config', methods=['GET', 'POST'])
def client_config():
    d = request.get_json(silent=True) or {}
    client, error = require_client_binding(d)
    if error:
        return error
    update_client_app_metadata(client["auth_code"], d)
    maps_api_key, maps_api_key_source = client_maps_api_key(client)
    return jsonify({
        "status": "success",
        "auth_code": client["auth_code"],
        "role": client["role"],
        "display_name": client["display_name"],
        "expires_at": client["expires_at"],
        "automation_enabled": client["automation_enabled"],
        "observe_only": client["observe_only"],
        "premium_enabled": bool(client.get("premium_enabled", False)),
        "maps_api_key": maps_api_key,
        "maps_api_key_source": maps_api_key_source,
        "security_policy_version": 1,
        "app_integrity_enforced": APP_INTEGRITY_ENFORCE
    }), 200

@app.route('/log', methods=['POST'])
def handle_log():
    d = request.get_json(silent=True) or {}
    client, error = require_client_binding(d)
    if error:
        return error
    tag = decode_wire_log_tag(d.get('tag'))
    message = decode_wire_log_message(d.get('message'))
    logging.info(f"log: {client['auth_code']} | {client['device_uid']} | {tag} | {message}")
    with get_db() as conn:
        conn.execute("INSERT INTO system_logs (auth_code, device_uid, tag, message) VALUES (?, ?, ?, ?)",
                     (client['auth_code'], client['device_uid'], tag, message))
        conn.commit()
    record_runtime_context_log(client, tag, message)
    maybe_notify_owner_for_log(client, tag, message)
    return jsonify({"status": "success"}), 200

@app.route('/notification/resolve', methods=['POST'])
def notification_resolve():
    d = request.get_json(silent=True) or {}
    client, error = require_client_binding(d)
    if error:
        return error
    if resolve_backend_notification is None:
        logging.error(f"backend order decision unavailable: {BACKEND_ORDER_DECISION_IMPORT_ERROR}")
        return jsonify({
            "status": "error",
            "message": "backend_order_decision_unavailable"
        }), 503
    raw_text = str(d.get("raw_text") or d.get("text") or "")
    group_name = str(d.get("group_name") or d.get("group") or "")
    dispatcher = str(d.get("dispatcher") or d.get("sender") or "")
    app_build_type = str(d.get("app_build_type") or request.headers.get("X-App-Build-Type") or "").strip().lower()
    if not raw_text.strip():
        return jsonify({
            "status": "error",
            "message": "missing raw_text"
        }), 400
    try:
        use_model_first = (
            app_build_type == "debug"
            and resolve_notification_model_first is not None
            and can_use_model_first_resolver(client)
        )
        if use_model_first:
            result = resolve_notification_model_first(
                raw_text=raw_text,
                group_name=group_name,
                dispatcher=dispatcher,
            )
        else:
            result = resolve_backend_notification(
                raw_text=raw_text,
                group_name=group_name,
                dispatcher=dispatcher,
            )
        if app_build_type == "debug" and resolve_notification_model_first is None:
            logging.error(f"model-first order decision unavailable: {MODEL_FIRST_ORDER_DECISION_IMPORT_ERROR}")
        result["auth_code"] = client["auth_code"]
        result["app_build_type"] = app_build_type
        result["model_first_enabled"] = bool(use_model_first)
        return jsonify(result), 200
    except Exception as e:
        logging.exception("notification resolve failed")
        return jsonify({
            "status": "error",
            "message": "notification_resolve_failed",
            "detail": str(e)[:200],
        }), 500

@app.route('/get_logs', methods=['GET'])
def get_logs():
    client, error = require_developer_or_b_machine()
    if error:
        return error
    tags = request.args.get('tags')
    tag = request.args.get('tag')
    limit = int(request.args.get('limit', 500))
    since_ts = request.args.get('since_ts')
    until_ts = request.args.get('until_ts')

    where_clauses = []
    params = []
    if since_ts:
        where_clauses.append("timestamp >= ?")
        params.append(since_ts)
    if until_ts:
        where_clauses.append("timestamp <= ?")
        params.append(until_ts)

    with get_db() as conn:
        if tags:
            tag_list = tags.split(',')
            placeholders = ','.join(['?'] * len(tag_list))
            query = f"SELECT * FROM system_logs WHERE tag IN ({placeholders})"
            query_params = tag_list + params
            if where_clauses:
                query += " AND " + " AND ".join(where_clauses)
            query += " ORDER BY timestamp DESC LIMIT ?"
            rows = conn.execute(query, query_params + [limit]).fetchall()
        elif tag:
            query = "SELECT * FROM system_logs WHERE tag = ?"
            query_params = [tag] + params
            if where_clauses:
                query += " AND " + " AND ".join(where_clauses)
            query += " ORDER BY timestamp DESC LIMIT ?"
            rows = conn.execute(query, query_params + [limit]).fetchall()
        else:
            query = "SELECT * FROM system_logs"
            query_params = params
            if where_clauses:
                query += " WHERE " + " AND ".join(where_clauses)
            query += " ORDER BY timestamp DESC LIMIT ?"
            rows = conn.execute(query, query_params + [limit]).fetchall()
        return jsonify({"status": "success", "count": len(rows), "data": [dict(r) for r in rows]})

@app.route('/update_location', methods=['POST'])
def update_location():
    d = request.get_json(silent=True) or {}
    client, error = require_client_binding(d)
    if error:
        return error

    def _safe_int(value, default=0):
        try:
            if value is None or value == "":
                return default
            return int(float(value))
        except (TypeError, ValueError):
            return default

    server_received_at_ms = int(time.time() * 1000)
    client_ts_ms = _safe_int(
        d.get('client_ts_ms') or d.get('timestamp_ms') or d.get('location_time_ms'),
        0,
    )
    location_elapsed_realtime_nanos = _safe_int(d.get('location_elapsed_realtime_nanos'), 0)
    # [修正] 優先使用客戶端帶來的時間，解決網絡延遲導致的座標時空偏移。
    # 新版 APP 會同時送 client_ts_ms；舊版只送秒級 timestamp，兩者皆保留。
    client_ts = d.get('timestamp')
    if not client_ts and client_ts_ms > 0:
        client_ts = datetime.fromtimestamp(client_ts_ms / 1000.0).strftime('%Y-%m-%d %H:%M:%S')
    if not client_ts:
        client_ts = datetime.now().strftime('%Y-%m-%d %H:%M:%S')

    logging.info(f"定位更新: {client['auth_code']}:{client['device_uid']} @ ({d.get('lat')}, {d.get('lng')}) | Yaw: {d.get('yaw', 0):.1f} | Ts: {client_ts}")
    payload = (
        client['auth_code'], client['device_uid'], d.get('lat'), d.get('lng'), d.get('accuracy', 0), d.get('state', 'idle'),
        d.get('acc_x', 0), d.get('acc_y', 0), d.get('acc_z', 0),
        d.get('gyro_x', 0), d.get('gyro_y', 0), d.get('gyro_z', 0),
        d.get('yaw', 0), d.get('gyro_mag', 0), client_ts,
        client_ts_ms, server_received_at_ms, location_elapsed_realtime_nanos,
        d.get('location_speed_mps', 0), d.get('location_bearing', 0), d.get('location_provider', '')
    )
    with get_db() as conn:
        conn.execute("""INSERT INTO location_logs
                     (auth_code, device_uid, lat, lng, accuracy, state,
                      acc_x, acc_y, acc_z, gyro_x, gyro_y, gyro_z, yaw, gyro_mag, timestamp,
                      client_ts_ms, server_received_at_ms, location_elapsed_realtime_nanos,
                      location_speed_mps, location_bearing, location_provider)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", payload)
        conn.commit()
    return jsonify({"status": "success"}), 200

@app.route('/submit_order', methods=['POST'])
def submit_order():
    data = request.get_json(silent=True) or {}
    client, error = require_client_binding(data)
    if error:
        return error
    client_ts = data.get('timestamp') or datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    p_lat, p_lng = clean_client_coord(data.get('lat'), data.get('lng'))
    logging.info(f"收到訂單: {data.get('road_name')} (ID: {data.get('id')}) | GPS: {p_lat},{p_lng}")
    try:
        response_lat, response_lng = p_lat, p_lng
        if not is_valid_taiwan_coord(response_lat, response_lng):
            response_lat, response_lng = resolve_local_location(data.get('road_name', ''))
        dest_lat, dest_lng = resolve_local_location(data.get('dest_name', ''))
        distance = 0.0
        status = 'PENDING'
        if is_valid_taiwan_coord(response_lat, response_lng) and is_valid_taiwan_coord(dest_lat, dest_lng):
            distance = haversine_km(response_lat, response_lng, dest_lat, dest_lng)
            status = 'COMPLETED'
        with get_db() as conn:
            # Keep repeated reports fresh; the first notification can arrive before both coordinates resolve.
            conn.execute("""INSERT OR IGNORE INTO captured_orders
                         (id, auth_code, device_uid, road_name, dest_name, lat, lng, dest_lat, dest_lng, distance, timestamp, status)
                         VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                         (data['id'], client['auth_code'], client['device_uid'], data.get('road_name', ''), data.get('dest_name', ''),
                          response_lat, response_lng, dest_lat, dest_lng, distance, client_ts, status))
            conn.execute("""UPDATE captured_orders
                         SET auth_code = ?,
                             device_uid = ?,
                             road_name = ?,
                             dest_name = ?,
                             lat = ?,
                             lng = ?,
                             dest_lat = ?,
                             dest_lng = ?,
                             distance = ?,
                             status = ?
                         WHERE id = ?""",
                         (client['auth_code'], client['device_uid'], data.get('road_name', ''), data.get('dest_name', ''),
                          response_lat, response_lng, dest_lat, dest_lng, distance, status, data['id']))
            conn.commit()
        return jsonify({
            "status": "success",
            "lat": response_lat,
            "lng": response_lng,
            "dest_lat": dest_lat,
            "dest_lng": dest_lng,
        }), 200
    except Exception as e:
        logging.error(f"儲存訂單失敗: {e}")
        return jsonify({"status": "error"}), 500

@app.route('/submit_failed_order', methods=['POST'])
def submit_failed_order():
    d = request.get_json(silent=True) or {}
    client, error = require_client_binding(d)
    if error:
        return error
    content = d.get('content', '')
    logging.info(f"收到解析失敗訂單: {content}")
    try:
        with get_db() as conn:
            conn.execute("INSERT INTO system_logs (auth_code, device_uid, tag, message) VALUES (?, ?, ?, ?)",
                         (client['auth_code'], client['device_uid'], 'FAILED_ORDER', content))
            conn.commit()
        maybe_notify_owner_for_log(client, 'FAILED_ORDER', content)
        return jsonify({"status": "success"}), 200
    except Exception as e:
        logging.error(f"儲存失敗訂單出錯: {e}")
        return jsonify({"status": "error"}), 500

@app.route('/get_batch_data', methods=['GET'])
def get_batch_data():
    client, error = require_developer_or_b_machine()
    if error:
        return error
    since_ts = request.args.get('since_ts')
    with get_db() as conn:
        # 性能優化：將索引不友好的 abs(strftime) 改為 BETWEEN 範圍查詢
        query = """
            SELECT l.*, o.lat as p_lat, o.lng as p_lng, o.dest_lat, o.dest_lng
            FROM location_logs l
            LEFT JOIN captured_orders o ON l.auth_code = o.auth_code
            AND o.timestamp BETWEEN datetime(l.timestamp, '-10 minutes') AND datetime(l.timestamp, '+10 minutes')
        """
        if since_ts: rows = conn.execute(query + " WHERE l.timestamp > ? GROUP BY l.id ORDER BY l.timestamp ASC", (since_ts,)).fetchall()
        else: rows = conn.execute(query + " ORDER BY l.timestamp DESC LIMIT 500").fetchall()
        return jsonify({"status": "success", "count": len(rows), "data": [dict(r) for r in rows]})

@app.route('/get_demand_data', methods=['GET'])
def get_demand_data():
    client, error = require_developer_or_b_machine()
    if error:
        return error
    with get_db() as conn:
        rows = conn.execute("SELECT lat, lng, distance, timestamp FROM captured_orders WHERE lat IS NOT NULL").fetchall()
        return jsonify({"status": "success", "count": len(rows), "data": [dict(r) for r in rows]})

@app.route('/runtime/active_orders', methods=['GET'])
def get_runtime_active_orders():
    client, error = require_developer_client()
    if error:
        return error

    sweep_result = {
        "finalized": False,
        "trigger": "read_endpoint_skipped",
        "reason": "runtime_sweep_runs_on_log_ingest",
    }
    service = get_runtime_context_service()
    should_sweep = request.args.get('sweep', '').strip().lower() in {'1', 'true', 'yes'}
    can_sweep = client.get("role") in ("developer", "admin")
    if should_sweep and service is not None and can_sweep:
        try:
            sweep_result = service.finalize_stale_pools()
        except Exception as e:
            logging.warning(f"runtime context pool finalize ignored: {e}")
            sweep_result = {"finalized": False, "error": str(e)}
    elif should_sweep and not can_sweep:
        sweep_result = {
            "finalized": False,
            "trigger": "read_endpoint_skipped",
            "reason": "developer_role_required_for_sweep",
        }
    group_id = request.args.get('group_id')
    limit = int(request.args.get('limit', 200))
    where = ["state IN ('ACTIVE', 'CLAIM_ATTEMPTED')"]
    params = []
    if group_id:
        where.append("group_id = ?")
        params.append(group_id)
    query = f"""
        SELECT order_id, group_id, group_name, pickup_text, dropoff_text,
               remarks, state, first_seen_at_ms, last_updated_at_ms,
               source_event_ids_json
        FROM runtime_order_states
        WHERE {' AND '.join(where)}
        ORDER BY last_updated_at_ms DESC
        LIMIT ?
    """
    with get_db() as conn:
        try:
            rows = conn.execute(query, params + [limit]).fetchall()
        except sqlite3.OperationalError as e:
            return jsonify({"status": "error", "error": str(e), "count": 0, "data": []}), 500
        return jsonify({
            "status": "success",
            "count": len(rows),
            "runtime_sweep": sweep_result,
            "data": [dict(r) for r in rows],
        })

@app.route('/runtime/order_states', methods=['GET'])
def get_runtime_order_states():
    client, error = require_client_binding()
    if error:
        return error

    sweep_result = {
        "finalized": False,
        "trigger": "read_endpoint_skipped",
        "reason": "runtime_sweep_runs_on_log_ingest",
    }
    service = get_runtime_context_service()
    should_sweep = request.args.get('sweep', '').strip().lower() in {'1', 'true', 'yes'}
    if should_sweep and service is not None:
        try:
            sweep_result = service.finalize_stale_pools()
        except Exception as e:
            logging.warning(f"runtime context pool finalize ignored: {e}")
            sweep_result = {"finalized": False, "error": str(e)}

    auth_code = client.get("auth_code", "")
    group_id = request.args.get('group_id')
    raw_limit = request.args.get('limit', 300)
    raw_since_ms = request.args.get('since_ms')
    try:
        limit = min(max(int(raw_limit), 1), 500)
    except (TypeError, ValueError):
        limit = 300

    where = ["s.tenant_id = ?"]
    params = [auth_code]
    if group_id:
        where.append("s.group_id = ?")
        params.append(group_id)
    if raw_since_ms:
        try:
            since_ms = int(raw_since_ms)
            where.append("s.last_updated_at_ms >= ?")
            params.append(since_ms)
        except (TypeError, ValueError):
            return jsonify({"status": "error", "message": "invalid since_ms"}), 400

    query = f"""
        SELECT
            s.order_id,
            s.group_id,
            s.group_name,
            s.pickup_text,
            s.dropoff_text,
            s.remarks,
            s.state,
            s.first_seen_at_ms,
            s.last_updated_at_ms,
            s.source_event_ids_json,
            (
                SELECT a.reason
                FROM runtime_audit_entries a
                WHERE a.order_id = s.order_id
                ORDER BY a.timestamp_ms DESC, a.id DESC
                LIMIT 1
            ) AS state_reason,
            (
                SELECT a.confidence
                FROM runtime_audit_entries a
                WHERE a.order_id = s.order_id
                ORDER BY a.timestamp_ms DESC, a.id DESC
                LIMIT 1
            ) AS confidence,
            (
                SELECT a.timestamp_ms
                FROM runtime_audit_entries a
                WHERE a.order_id = s.order_id
                ORDER BY a.timestamp_ms DESC, a.id DESC
                LIMIT 1
            ) AS audit_timestamp_ms
        FROM runtime_order_states s
        WHERE {' AND '.join(where)}
        ORDER BY s.last_updated_at_ms DESC
        LIMIT ?
    """
    with get_db() as conn:
        try:
            rows = conn.execute(query, params + [limit]).fetchall()
        except sqlite3.OperationalError as e:
            return jsonify({"status": "error", "error": str(e), "count": 0, "data": []}), 500
        data = []
        for row in rows:
            item = dict(row)
            app_order_ids = runtime_app_order_ids_for_sources(conn, item.get("source_event_ids_json"))
            item["app_order_ids"] = app_order_ids
            item["app_order_id"] = app_order_ids[0] if app_order_ids else ""
            data.append(item)
        return jsonify({
            "status": "success",
            "count": len(data),
            "runtime_sweep": sweep_result,
            "data": data,
        })

def runtime_app_order_ids_for_sources(conn, source_event_ids_json):
    try:
        source_event_ids = json.loads(source_event_ids_json or "[]")
    except (TypeError, json.JSONDecodeError):
        return []
    if not source_event_ids:
        return []
    placeholders = ",".join("?" for _ in source_event_ids)
    try:
        rows = conn.execute(
            f"SELECT payload_json FROM runtime_events WHERE event_id IN ({placeholders})",
            tuple(source_event_ids),
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    app_order_ids = []
    for row in rows:
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            continue
        app_order_id = str(payload.get("order_id") or "").strip()
        if app_order_id and app_order_id not in app_order_ids:
            app_order_ids.append(app_order_id)
    return app_order_ids

def init_db():
    ensure_runtime_context_schema()
    with get_db() as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("""CREATE TABLE IF NOT EXISTS location_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, auth_code TEXT, device_uid TEXT, lat REAL, lng REAL, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS system_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT, auth_code TEXT, device_uid TEXT, tag TEXT, message TEXT, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS captured_orders (
            id TEXT PRIMARY KEY, auth_code TEXT, device_uid TEXT, road_name TEXT, dest_name TEXT, timestamp DATETIME DEFAULT CURRENT_TIMESTAMP)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS address_cache (address TEXT PRIMARY KEY, lat REAL, lng REAL, source TEXT, type TEXT)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS unicode_filters (id INTEGER PRIMARY KEY AUTOINCREMENT, pattern TEXT UNIQUE, description TEXT, is_active INTEGER DEFAULT 1)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS landmarks_index (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE, lat REAL, lng REAL, category TEXT, is_active INTEGER DEFAULT 1)""")
        conn.execute("""CREATE TABLE IF NOT EXISTS dynamic_tags (id INTEGER PRIMARY KEY AUTOINCREMENT, pattern TEXT UNIQUE, tag_type TEXT, description TEXT, is_active INTEGER DEFAULT 1)""")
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
            app_package TEXT,
            app_cert_sha256 TEXT,
            app_integrity_status TEXT,
            is_active INTEGER DEFAULT 1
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
        conn.execute("""CREATE TABLE IF NOT EXISTS blocked_device_uids (
            device_uid TEXT PRIMARY KEY,
            auth_code TEXT,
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

        # 修復：先清除舊的錯誤過濾規則 (避免誤刪門牌數字)
        conn.execute("DELETE FROM unicode_filters WHERE pattern = '[\u1D400-\u1D7FF]'")
        # 插入正確的寬字元範圍規則 (使用 \U 代表 32-bit Unicode)
        conn.execute("INSERT OR IGNORE INTO unicode_filters (pattern, description) VALUES (?, ?)", ('[\U0001D400-\U0001D7FF]', 'Mathematical Alphanumeric Symbols'))

        token_cols = [
            ("role", "TEXT NOT NULL DEFAULT 'driver'"),
            ("display_name", "TEXT"),
            ("is_active", "INTEGER DEFAULT 1"),
            ("can_upload", "INTEGER DEFAULT 1"),
            ("can_debug", "INTEGER DEFAULT 0"),
            ("automation_enabled", "INTEGER DEFAULT 1"),
            ("observe_only", "INTEGER DEFAULT 0"),
            ("premium_enabled", "INTEGER DEFAULT 0"),
            ("expires_at", "DATETIME"),
            ("created_at", "DATETIME DEFAULT CURRENT_TIMESTAMP"),
            ("updated_at", "DATETIME DEFAULT CURRENT_TIMESTAMP"),
            ("note", "TEXT")
        ]
        cursor = conn.execute("PRAGMA table_info(client_tokens)")
        existing_token_cols = [row[1] for row in cursor.fetchall()]
        for col_name, col_type in token_cols:
            if col_name not in existing_token_cols:
                conn.execute(f"ALTER TABLE client_tokens ADD COLUMN {col_name} {col_type}")

        device_cols = [
            ("app_version", "TEXT"),
            ("app_version_code", "INTEGER"),
            ("app_build_type", "TEXT"),
            ("app_package", "TEXT"),
            ("app_cert_sha256", "TEXT"),
            ("app_integrity_status", "TEXT"),
            ("is_active", "INTEGER DEFAULT 1")
        ]
        cursor = conn.execute("PRAGMA table_info(client_devices)")
        existing_device_cols = [row[1] for row in cursor.fetchall()]
        for col_name, col_type in device_cols:
            if col_name not in existing_device_cols:
                conn.execute(f"ALTER TABLE client_devices ADD COLUMN {col_name} {col_type}")

        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        if ENABLE_DEFAULT_CLIENT_TOKENS:
            for auth_code, role, display_name, can_upload, can_debug, expires_at, note in DEFAULT_CLIENT_TOKENS:
                conn.execute("""INSERT OR IGNORE INTO client_tokens
                             (auth_code, role, display_name, is_active, can_upload, can_debug, expires_at, created_at, updated_at, note)
                             VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?)""",
                             (auth_code, role, display_name, can_upload, can_debug, expires_at, now, now, note))

        loc_cols = [
            ("device_uid", "TEXT"),
            ("accuracy", "REAL DEFAULT 0"),
            ("state", "TEXT DEFAULT 'idle'"),
            ("acc_x", "REAL DEFAULT 0"),
            ("acc_y", "REAL DEFAULT 0"),
            ("acc_z", "REAL DEFAULT 0"),
            ("gyro_x", "REAL DEFAULT 0"),
            ("gyro_y", "REAL DEFAULT 0"),
            ("gyro_z", "REAL DEFAULT 0"),
            ("yaw", "REAL DEFAULT 0"),
            ("gyro_mag", "REAL DEFAULT 0"),
            ("client_ts_ms", "INTEGER DEFAULT 0"),
            ("server_received_at_ms", "INTEGER DEFAULT 0"),
            ("location_elapsed_realtime_nanos", "INTEGER DEFAULT 0"),
            ("location_speed_mps", "REAL DEFAULT 0"),
            ("location_bearing", "REAL DEFAULT 0"),
            ("location_provider", "TEXT DEFAULT ''"),
        ]
        cursor = conn.execute("PRAGMA table_info(location_logs)")
        existing_loc = [row[1] for row in cursor.fetchall()]
        for col_name, col_type in loc_cols:
            if col_name not in existing_loc:
                conn.execute(f"ALTER TABLE location_logs ADD COLUMN {col_name} {col_type}")

        sys_cols = [("device_uid", "TEXT")]
        cursor = conn.execute("PRAGMA table_info(system_logs)")
        existing_sys = [row[1] for row in cursor.fetchall()]
        for col_name, col_type in sys_cols:
            if col_name not in existing_sys:
                conn.execute(f"ALTER TABLE system_logs ADD COLUMN {col_name} {col_type}")

        ord_cols = [("device_uid", "TEXT"), ("lat", "REAL"), ("lng", "REAL"), ("dest_lat", "REAL"), ("dest_lng", "REAL"), ("distance", "REAL"), ("status", "TEXT DEFAULT 'PENDING'")]
        cursor = conn.execute("PRAGMA table_info(captured_orders)")
        existing_ord = [row[1] for row in cursor.fetchall()]
        for col_name, col_type in ord_cols:
            if col_name not in existing_ord:
                conn.execute(f"ALTER TABLE captured_orders ADD COLUMN {col_name} {col_type}")

        # 性能優化：建立索引以加速 FSD Batch 數據拉取
        conn.execute("CREATE INDEX IF NOT EXISTS idx_loc_auth_ts ON location_logs (auth_code, timestamp);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_loc_auth_client_ms ON location_logs (auth_code, client_ts_ms);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_loc_auth_server_ms ON location_logs (auth_code, server_received_at_ms);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_ord_auth_ts ON captured_orders (auth_code, timestamp);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_system_logs_ts ON system_logs (timestamp);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_system_logs_tag_ts ON system_logs (tag, timestamp);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_client_tokens_role ON client_tokens (role, is_active);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_client_devices_uid ON client_devices (device_uid);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_token_security_events_created ON token_security_events (created_at);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_token_security_events_auth ON token_security_events (auth_code, created_at);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_order_states_tenant_updated ON runtime_order_states (tenant_id, last_updated_at_ms DESC);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_order_states_tenant_group_updated ON runtime_order_states (tenant_id, group_id, last_updated_at_ms DESC);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_audit_order_ts ON runtime_audit_entries (order_id, timestamp_ms DESC, id DESC);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_events_event_id ON runtime_events (event_id);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_runtime_pools_status_ts ON runtime_order_pools (status, received_at_ms, pool_id);")

        conn.commit()
    logging.info(f"[*] Robotaxi v2.6 就緒：{DB_NAME}")

if __name__ == '__main__':
    init_db()
    load_db_landmarks()
    threading.Thread(target=geocoding_worker, daemon=True).start()
    app.run(host='0.0.0.0', port=5000, threaded=True, use_reloader=False)
