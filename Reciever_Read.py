# C:/Users/GameBoy/AndroidStudioProjects/MyApplication/Reciever_Read.py
import sqlite3
from flask import Flask, request, jsonify, abort, render_template_string
import os
from datetime import datetime, timedelta
from math import radians, cos, sin, asin, sqrt

app = Flask(__name__)

# --- 蝯?頝臬??蔭 ---
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_MONITOR = os.getenv("DB_NAME", os.path.join(BASE_DIR, "robotaxi_monitor.db"))

AUTHORIZED_TABLET_TOKENS = {
    item.strip()
    for item in os.getenv("ROBOTAXI_TABLET_VIEW_TOKENS", "").split(",")
    if item.strip()
}
DEFAULT_TABLET_TOKEN = os.getenv("ROBOTAXI_TABLET_DEFAULT_TOKEN", "").strip()
TAIWAN_OFFSET = timedelta(hours=8)

def haversine(lon1, lat1, lon2, lat2):
    if None in [lon1, lat1, lon2, lat2]: return 0.0
    lon1, lat1, lon2, lat2 = map(radians, [lon1, lat1, lon2, lat2])
    dlon, dlat = lon2 - lon1, lat2 - lat1
    a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
    return 2 * asin(sqrt(a)) * 6371

MAX_ACCEPTED_ACCURACY_M = 45.0
MAX_REALISTIC_SPEED_KMH = 125.0
MAX_TURN_SPIKE_SPEED_KMH = 80.0
MAX_OUTLIER_LATERAL_M = 28.0

def parse_local_ts(value):
    try:
        return datetime.strptime(value, '%Y-%m-%d %H:%M:%S')
    except Exception:
        return None

def segment_metrics(a, b):
    t1, t2 = a.get("_dt"), b.get("_dt")
    if not t1 or not t2:
        return 0.0, 0.0, 0.0
    dt = (t2 - t1).total_seconds()
    if dt <= 0:
        return dt, 0.0, 0.0
    dist_km = haversine(a.get("lng"), a.get("lat"), b.get("lng"), b.get("lat"))
    return dt, dist_km, (dist_km / dt) * 3600.0

def point_line_distance_m(p, a, b):
    lat0 = radians((a["lat"] + b["lat"]) / 2.0)
    scale_x = 111320.0 * cos(lat0)
    scale_y = 110540.0
    ax, ay = a["lng"] * scale_x, a["lat"] * scale_y
    bx, by = b["lng"] * scale_x, b["lat"] * scale_y
    px, py = p["lng"] * scale_x, p["lat"] * scale_y
    vx, vy = bx - ax, by - ay
    wx, wy = px - ax, py - ay
    seg_len2 = vx * vx + vy * vy
    if seg_len2 <= 0:
        return sqrt((px - ax) ** 2 + (py - ay) ** 2)
    t = max(0.0, min(1.0, (wx * vx + wy * vy) / seg_len2))
    proj_x, proj_y = ax + t * vx, ay + t * vy
    return sqrt((px - proj_x) ** 2 + (py - proj_y) ** 2)

def repair_trajectory(raw_points):
    """Return display-safe GPS points while preserving raw DB data untouched."""
    if len(raw_points) < 2:
        return raw_points, {"dropped": 0, "raw": len(raw_points), "repaired": len(raw_points)}

    prepared = []
    dropped = 0
    for p in raw_points:
        p = dict(p)
        p["_dt"] = parse_local_ts(p.get("time"))
        if p.get("lat") is None or p.get("lng") is None or not p["_dt"]:
            dropped += 1
            continue
        accuracy = float(p.get("accuracy") or 0)
        if accuracy > MAX_ACCEPTED_ACCURACY_M and len(raw_points) > 3:
            dropped += 1
            continue
        prepared.append(p)

    speed_filtered = []
    for p in prepared:
        if speed_filtered:
            dt, dist_km, speed = segment_metrics(speed_filtered[-1], p)
            if dt <= 0:
                dropped += 1
                continue
            if speed > MAX_REALISTIC_SPEED_KMH and dist_km * 1000.0 > 25.0:
                dropped += 1
                continue
        speed_filtered.append(p)

    cleaned = speed_filtered
    for _ in range(2):
        if len(cleaned) < 3:
            break
        next_points = [cleaned[0]]
        changed = False
        for i in range(1, len(cleaned) - 1):
            a, b, c = next_points[-1], cleaned[i], cleaned[i + 1]
            _, _, speed_ab = segment_metrics(a, b)
            _, _, speed_bc = segment_metrics(b, c)
            _, _, speed_ac = segment_metrics(a, c)
            lateral_m = point_line_distance_m(b, a, c)
            accuracy = float(b.get("accuracy") or 0)
            is_spike = (
                lateral_m > MAX_OUTLIER_LATERAL_M
                and speed_ab > MAX_TURN_SPIKE_SPEED_KMH
                and speed_bc > MAX_TURN_SPIKE_SPEED_KMH
                and speed_ac < max(speed_ab, speed_bc) * 0.65
            )
            is_poor_fix = accuracy > 25.0 and lateral_m > 18.0 and max(speed_ab, speed_bc) > 55.0
            if is_spike or is_poor_fix:
                dropped += 1
                changed = True
                continue
            next_points.append(b)
        next_points.append(cleaned[-1])
        cleaned = next_points
        if not changed:
            break

    repaired = []
    for idx, p in enumerate(cleaned):
        out = {k: v for k, v in p.items() if not k.startswith("_")}
        if idx == 0:
            out["speed"] = 0.0
        else:
            _, _, speed = segment_metrics(cleaned[idx - 1], p)
            out["speed"] = round(speed, 1)
        repaired.append(out)

    return repaired, {"dropped": dropped, "raw": len(raw_points), "repaired": len(repaired)}

def table_exists(conn, table_name):
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None

def taiwan_now():
    return datetime.utcnow() + TAIWAN_OFFSET

def normalize_taiwan_time(value, end_of_day=False):
    if not value:
        return None
    text = str(value).strip().replace("T", " ")
    if not text:
        return None
    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
    ]
    for fmt in formats:
        try:
            dt = datetime.strptime(text, fmt)
            if fmt == "%Y-%m-%d" and end_of_day:
                dt = dt.replace(hour=23, minute=59, second=59)
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    return text

def build_time_filter(column, start_filter=None, end_filter=None, default_last_24h=True):
    clauses = []
    params = []
    if start_filter:
        clauses.append(f"{column} >= ?")
        params.append(start_filter)
    elif default_last_24h:
        clauses.append(f"{column} >= ?")
        params.append((taiwan_now() - timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S"))
    if end_filter:
        clauses.append(f"{column} < ?")
        params.append(end_filter)
    return " AND ".join(clauses) if clauses else "1=1", params

@app.route('/api/v1/map_data', methods=['GET'])
def get_map_data():
    token = request.args.get("token")
    if token not in AUTHORIZED_TABLET_TOKENS: abort(401)
    start_filter = normalize_taiwan_time(request.args.get("start") or request.args.get("since"))
    end_filter = normalize_taiwan_time(request.args.get("end") or request.args.get("until"), end_of_day=True)
    auth_code_filter = request.args.get("auth_code") or request.args.get("auth") or request.args.get("driver")

    if not os.path.exists(DB_MONITOR):
        return jsonify({"error": f"?曆??啗??澈瑼?: {DB_MONITOR}"})

    raw_trajectories = {}
    trajectories = {}
    hotspots = []
    stats = {"total_rows_in_db": 0, "server_time": taiwan_now().strftime('%Y-%m-%d %H:%M:%S'), "last_entry_time": "None", "gps_repair": {}, "time_zone": "Asia/Taipei (UTC+8)"}

    try:
        conn = sqlite3.connect(f"file:{DB_MONITOR}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row
        stats["total_rows_in_db"] = conn.execute("SELECT count(*) FROM location_logs").fetchone()[0]
        last_row = conn.execute("SELECT timestamp FROM location_logs ORDER BY timestamp DESC LIMIT 1").fetchone()
        if last_row: stats["last_entry_time"] = last_row[0]

        available_auth_codes = [
            row["auth_code"] for row in conn.execute(
                """
                SELECT auth_code, MAX(timestamp) AS last_seen
                FROM location_logs
                WHERE auth_code IS NOT NULL AND auth_code != ''
                GROUP BY auth_code
                ORDER BY last_seen DESC
                """
            ).fetchall()
        ]
        if not auth_code_filter and "TEST999" in available_auth_codes:
            auth_code_filter = "TEST999"
        elif not auth_code_filter and available_auth_codes:
            auth_code_filter = available_auth_codes[0]
        use_all_auth_codes = str(auth_code_filter or "").upper() == "ALL"
        auth_clause = "1=1"
        auth_params = []
        if auth_code_filter and not use_all_auth_codes:
            auth_clause = "auth_code = ?"
            auth_params.append(auth_code_filter)

        query_time, query_params = build_time_filter("timestamp", start_filter, end_filter)
        cleaned_available = table_exists(conn, "location_track_cleaned")
        stats["trajectory_source"] = "location_track_cleaned" if cleaned_available else "location_logs_repaired"
        stats["range_start"] = start_filter or "last_24h"
        stats["range_end"] = end_filter or "now"
        stats["auth_code"] = "ALL" if use_all_auth_codes else (auth_code_filter or "")

        # 1. ??頠楚?豢? (? 12 蝬剜??澆像皛?)
        logs = conn.execute(
            f"SELECT auth_code, lat, lng, timestamp, accuracy, state, yaw, timestamp as local_ts FROM location_logs WHERE {query_time} AND {auth_clause} ORDER BY auth_code, timestamp ASC",
            [*query_params, *auth_params],
        ).fetchall()

        for row in logs:
            code = row['auth_code']
            if code not in raw_trajectories: raw_trajectories[code] = []
            speed = 0.0
            if raw_trajectories[code]:
                prev = raw_trajectories[code][-1]
                dist = haversine(prev['lng'], prev['lat'], row['lng'], row['lat'])
                try:
                    dt = (datetime.strptime(row['local_ts'], '%Y-%m-%d %H:%M:%S') - datetime.strptime(prev['time'], '%Y-%m-%d %H:%M:%S')).total_seconds()
                    if dt > 0: speed = (dist / dt) * 3600
                except: pass
            raw_trajectories[code].append({
                "lat": row['lat'], "lng": row['lng'], "time": row['local_ts'],
                "speed": round(speed, 1), "yaw": row['yaw'] or 0,
                "accuracy": row['accuracy'] or 0, "state": row['state'] or "unknown"
            })

        total_dropped = 0
        if cleaned_available:
            clean_time, clean_params = build_time_filter("raw_timestamp", start_filter, end_filter)
            clean_logs = conn.execute(
                f"""
                SELECT auth_code, smoothed_lat AS lat, smoothed_lng AS lng,
                       raw_timestamp, accuracy, state, yaw,
                       speed_kmh_from_prev AS speed, quality_flags,
                       raw_timestamp as local_ts
                FROM location_track_cleaned
                WHERE {clean_time} AND {auth_clause} AND is_kept = 1
                ORDER BY auth_code, timestamp_ms ASC, raw_location_id ASC
                """,
                [*clean_params, *auth_params],
            ).fetchall()
            for row in clean_logs:
                code = row['auth_code']
                if code not in trajectories:
                    trajectories[code] = []
                trajectories[code].append({
                    "lat": row['lat'], "lng": row['lng'], "time": row['local_ts'],
                    "speed": round(row['speed'] or 0, 1), "yaw": row['yaw'] or 0,
                    "accuracy": row['accuracy'] or 0, "state": row['state'] or "unknown",
                    "quality_flags": row['quality_flags'] or ""
                })
            for code, points in raw_trajectories.items():
                kept_count = len(trajectories.get(code, []))
                if kept_count == 0 and points:
                    repaired, repair_stats = repair_trajectory(points)
                    trajectories[code] = repaired
                    total_dropped += repair_stats["dropped"]
                    stats["gps_repair"][code] = {
                        **repair_stats,
                        "source": "location_logs_repaired_fallback_cleaned_empty",
                    }
                    continue
                dropped = max(0, len(points) - kept_count)
                total_dropped += dropped
                stats["gps_repair"][code] = {
                    "raw": len(points),
                    "repaired": kept_count,
                    "dropped": dropped,
                    "source": "location_track_cleaned",
                }
            fallback_codes = [
                code for code, repair in stats["gps_repair"].items()
                if repair.get("source") == "location_logs_repaired_fallback_cleaned_empty"
            ]
            if fallback_codes:
                stats["trajectory_source"] = (
                    "location_logs_repaired_fallback_cleaned_empty"
                    if len(fallback_codes) == len(raw_trajectories)
                    else "mixed_cleaned_with_raw_fallback"
                )
        else:
            for code, points in raw_trajectories.items():
                repaired, repair_stats = repair_trajectory(points)
                trajectories[code] = repaired
                total_dropped += repair_stats["dropped"]
                stats["gps_repair"][code] = repair_stats
        stats["gps_dropped_points"] = total_dropped

        # 2. ??閮?豢? (? OD ?楝)
        orders = conn.execute(
            f"SELECT road_name, dest_name, lat, lng, dest_lat, dest_lng, timestamp FROM captured_orders WHERE {query_time} AND {auth_clause} AND lat IS NOT NULL",
            [*query_params, *auth_params],
        ).fetchall()

        # 閮??餌?蝯梯? (蝪∪蝷箇?嚗???7 憭抵? 30 憭?
        now_dt = taiwan_now()
        hotspots = []
        for r in orders:
            try:
                ts_dt = datetime.strptime(r['timestamp'], '%Y-%m-%d %H:%M:%S')
                hotspots.append({
                    "pickup": r['road_name'], "dest": r['dest_name'],
                    "lat": r['lat'], "lng": r['lng'],
                    "d_lat": r['dest_lat'], "d_lng": r['dest_lng'],
                    "time": r['timestamp'],
                    "is_recent_week": (now_dt - ts_dt).days <= 7,
                    "is_recent_month": (now_dt - ts_dt).days <= 30
                })
            except: continue

        conn.close()
    except Exception as e: return jsonify({"error": str(e)})
    return jsonify({
        "trajectories": trajectories,
        "raw_trajectories": raw_trajectories,
        "hotspots": hotspots,
        "stats": stats,
        "available_auth_codes": available_auth_codes if 'available_auth_codes' in locals() else []
    })

@app.route('/map')
def tactical_map():
    token = request.args.get("token", DEFAULT_TABLET_TOKEN)
    auth_code = request.args.get("auth_code") or request.args.get("auth") or request.args.get("driver") or "TEST999"
    start_value = (request.args.get("start") or request.args.get("since") or "").replace("T", " ")
    end_value = (request.args.get("end") or request.args.get("until") or "").replace("T", " ")
    html_template = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Robotaxi FSD 敶勗??? v2.2 (OD & Smooth Mode)</title>
        <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
        <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
        <script src="https://unpkg.com/leaflet.heat@0.2.0/dist/leaflet-heat.js"></script>
        <style>
            body, html, #map { height: 100%; margin: 0; background: #0b0e11; color: white; overflow: hidden; }
            #ui-panel { position: absolute; top: 15px; left: 15px; z-index: 1000; background: rgba(0,0,0,0.85);
                        padding: 15px; border-radius: 8px; font-family: sans-serif; border: 1px solid #444; width: 280px; max-height: 90vh; overflow-y: auto; }
            #admin-panel { position: absolute; top: 15px; right: 15px; z-index: 1000; background: rgba(0,0,0,0.85);
                        padding: 15px; border-radius: 8px; font-family: sans-serif; border: 1px solid #00ff00; width: 420px; max-height: 90vh; overflow-y: auto; display:none; }
            #info-box { position: absolute; bottom: 30px; left: 50%; transform: translateX(-50%); z-index: 1000;
                        background: rgba(0,0,0,0.9); padding: 10px 20px; border-radius: 20px; border: 1px solid #00ff00;
                        display: none; font-family: monospace; font-size: 12px; }
            h3 { margin: 0 0 10px 0; color: #00ff00; font-size: 16px; border-bottom: 1px solid #333; padding-bottom: 5px; }
            .btn { background: #222; color: #00ff00; border: 1px solid #00ff00; padding: 5px 10px; cursor: pointer; font-size: 12px; margin-top: 5px; margin-right:5px; }
            .btn:hover { background: #00ff00; color: #000; }
            .report-item, .landmark-item { background: #1a1a1a; padding: 10px; margin-bottom: 10px; border-left: 3px solid #ff0000; font-size: 11px; line-height: 1.4; }
            .landmark-item { border-left-color: #00ff00; }
            input, select { background: #000; color: #00ff00; border: 1px solid #444; padding: 4px; width: 92%; margin: 3px 0; font-family: monospace; }
            .time-input { width: 92%; box-sizing: border-box; }
            .quick-row { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 4px; }
            .quick-row .btn { margin: 0; padding: 4px 7px; }
            .tab-btn { background: #333; color: #888; border: none; padding: 6px 12px; cursor: pointer; }
            .tab-btn.active { color: #00ff00; border-bottom: 2px solid #00ff00; background: #222; }
            .od-line { pointer-events: none; }
            .od-highlight {
                stroke-dasharray: 16 10;
                animation: odDash 0.75s linear infinite;
                filter: drop-shadow(0 0 5px #00e5ff);
            }
            @keyframes odDash {
                to { stroke-dashoffset: -26; }
            }
        </style>
    </head>
    <body>
        <div id="ui-panel">
            <h3>SHADOW MONITOR v2.2</h3>
            <div style="margin-top:10px; font-size:11px; color:#aaa;">
                <div>使用者軌跡</div>
                <select id="auth-code-select" onchange="refresh()">
                    <option value="{{ auth_code }}">{{ auth_code }}</option>
                </select>
            </div>
            <div id="stats-content">載入中...</div>
            <div style="margin-top:10px; font-size:11px; color:#aaa;">
                <div>軌跡區間</div>
                <div>&#36556;&#36321;&#21312;&#38291; (&#21488;&#28771;&#26178;&#38291; UTC+8)</div>
                <input type="text" class="time-input" id="range-start" value="{{ start_value }}" placeholder="2026-06-22 00:00" onchange="refresh()">
                <input type="text" class="time-input" id="range-end" value="{{ end_value }}" placeholder="2026-06-22 23:59" onchange="refresh()">
                <div class="quick-row">
                    <button class="btn" onclick="setRangeHours(1)">1 小時</button>
                    <button class="btn" onclick="setRangeHours(3)">3 小時</button>
                    <button class="btn" onclick="setRangeHours(24)">24 小時</button>
                    <button class="btn" onclick="setTodayRange()">今天</button>
                    <button class="btn" onclick="clearRange()">清除</button>
                </div>
            </div>
            <div style="margin-top:10px; font-size:11px; color:#aaa;">
                <input type="checkbox" id="chk-od" onchange="refresh()"> 顯示訂單 OD 連線<br>
                <input type="checkbox" id="chk-smooth" checked onchange="refresh()"> Repaired route smoothing<br>
                <input type="checkbox" id="chk-raw" onchange="refresh()"> RAW GPS overlay
            </div>
            <button class="btn" onclick="toggleAdmin()">資料管理</button>
        </div>

        <div id="admin-panel">
            <h3>FSD DATA MANAGER</h3>
            <div style="margin-bottom:10px;">
                <button class="tab-btn active" id="tab-reports" onclick="switchTab('reports')">報修資料</button>
                <button class="tab-btn" id="tab-unresolved" onclick="switchTab('unresolved')">未解析地址</button>
                <button class="tab-btn" id="tab-list" onclick="switchTab('list')">地標/規則清單</button>
            </div>
            <div id="admin-content"></div>
        </div>

        <div id="info-box"></div>
        <div id="map"></div>

        <script>
            const token = "{{ token }}";
            const initialAuthCode = "{{ auth_code }}";
            const API_PORT = 5000;
            function applyReadableControlLabels() {
                const labels = [
                    ['button[onclick="setRangeHours(1)"]', '1 \u5c0f\u6642'],
                    ['button[onclick="setRangeHours(3)"]', '3 \u5c0f\u6642'],
                    ['button[onclick="setRangeHours(24)"]', '24 \u5c0f\u6642'],
                    ['button[onclick="setTodayRange()"]', '\u4eca\u5929'],
                    ['button[onclick="clearRange()"]', '\u6e05\u9664']
                ];
                for (const [selector, text] of labels) {
                    const node = document.querySelector(selector);
                    if (node) node.textContent = text;
                }
            }
            document.addEventListener('DOMContentLoaded', applyReadableControlLabels);
            const map = L.map('map', { zoomControl: false }).setView([25.0478, 121.5170], 15);
            L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png').addTo(map);

            const heatLayer = L.heatLayer([], {radius: 25, blur: 15}).addTo(map);
            const trajectoryGroup = L.layerGroup().addTo(map);
            const odGroup = L.layerGroup().addTo(map);
            const orderPointGroup = window.orderPointGroup = L.layerGroup().addTo(map);
            const highlightGroup = window.highlightGroup = L.layerGroup().addTo(map);

            function distanceMeters(a, b) {
                const R = 6371000;
                const dLat = (b.lat - a.lat) * Math.PI / 180;
                const dLng = (b.lng - a.lng) * Math.PI / 180;
                const lat1 = a.lat * Math.PI / 180;
                const lat2 = b.lat * Math.PI / 180;
                const h = Math.sin(dLat / 2) ** 2 + Math.cos(lat1) * Math.cos(lat2) * Math.sin(dLng / 2) ** 2;
                return 2 * R * Math.asin(Math.sqrt(h));
            }

            const MAX_TRACK_GAP_SEC = 180;
            const MAX_TRACK_GAP_DISTANCE_M = 1500;
            const MAX_TRACK_HARD_DISTANCE_M = 2500;

            function parsePointTime(value) {
                if (!value) return null;
                const dt = new Date(String(value).trim().replace(' ', 'T'));
                return Number.isNaN(dt.getTime()) ? null : dt;
            }

            function shouldConnectTrackPoints(a, b) {
                const dist = distanceMeters(a, b);
                if (dist > MAX_TRACK_HARD_DISTANCE_M) return false;
                const ta = parsePointTime(a.time);
                const tb = parsePointTime(b.time);
                if (ta && tb) {
                    const gapSec = Math.abs((tb.getTime() - ta.getTime()) / 1000);
                    if (gapSec > MAX_TRACK_GAP_SEC) return false;
                    if (dist > MAX_TRACK_GAP_DISTANCE_M && gapSec > 60) return false;
                }
                return true;
            }

            function escapeHtml(value) {
                return String(value ?? '')
                    .replace(/&/g, '&amp;')
                    .replace(/</g, '&lt;')
                    .replace(/>/g, '&gt;')
                    .replace(/"/g, '&quot;')
                    .replace(/'/g, '&#39;');
            }

            function orderPopupHtml(p, stat) {
                return `
                    <div style="color:#111; min-width:210px; font-size:13px; line-height:1.45;">
                        <b style="font-size:14px;">\u8a02\u55ae\u8cc7\u8a0a</b><br>
                        <b>\u4e0a\u8eca:</b> ${escapeHtml(p.pickup || '-')}<br>
                        <b>\u4e0b\u8eca:</b> ${escapeHtml(p.dest || '\u672a\u89e3\u6790')}<br>
                        <b>\u6642\u9593:</b> ${escapeHtml(p.time || '-')}<hr>
                        <b>\u5340\u57df\u7d71\u8a08:</b><br>
                        - \u8fd17\u5929: ${stat.week || 0} \u7b46<br>
                        - \u8fd130\u5929: ${stat.month || 0} \u7b46
                    </div>
                `;
            }

            function highlightOrderLink(p) {
                highlightGroup.clearLayers();
                if (!(p.d_lat && p.d_lng)) return;
                L.polyline([[p.lat, p.lng], [p.d_lat, p.d_lng]], {
                    color: '#00e5ff',
                    weight: 5,
                    opacity: 0.95,
                    dashArray: '16, 10',
                    className: 'od-highlight'
                }).addTo(highlightGroup);
                L.circleMarker([p.d_lat, p.d_lng], {
                    radius: 7,
                    color: '#fff',
                    weight: 2,
                    fillColor: '#00e5ff',
                    fillOpacity: 0.95
                }).addTo(highlightGroup).bindTooltip('\u4e0b\u8eca\u9ede');
            }
            window.orderPopupHtml = orderPopupHtml;
            window.highlightOrderLink = highlightOrderLink;

            function apiDateTime(value) {
                if (!value) return '';
                const cleaned = value.trim().replace('T', ' ');
                if (!cleaned) return '';
                if (/^\\d{4}-\\d{2}-\\d{2} \\d{2}:\\d{2}$/.test(cleaned)) return cleaned + ':00';
                if (/^\\d{4}-\\d{2}-\\d{2}$/.test(cleaned)) return cleaned + ' 00:00:00';
                return cleaned;
            }

            function pad(n) { return String(n).padStart(2, '0'); }

            function formatLocal(dt) {
                return `${dt.getFullYear()}-${pad(dt.getMonth() + 1)}-${pad(dt.getDate())} ${pad(dt.getHours())}:${pad(dt.getMinutes())}`;
            }

            function buildRangeQuery() {
                const start = apiDateTime(document.getElementById('range-start').value);
                const end = apiDateTime(document.getElementById('range-end').value);
                const authCode = document.getElementById('auth-code-select').value;
                const params = new URLSearchParams({ token });
                if (authCode) params.set('auth_code', authCode);
                if (start) params.set('start', start);
                if (end) params.set('end', end);
                return params.toString();
            }

            function clearRange() {
                document.getElementById('range-start').value = '';
                document.getElementById('range-end').value = '';
                refresh();
            }

            function setRangeHours(hours) {
                const end = new Date();
                const start = new Date(end.getTime() - hours * 60 * 60 * 1000);
                document.getElementById('range-start').value = formatLocal(start);
                document.getElementById('range-end').value = formatLocal(end);
                refresh();
            }

            function setTodayRange() {
                const start = new Date();
                start.setHours(0, 0, 0, 0);
                const end = new Date();
                document.getElementById('range-start').value = formatLocal(start);
                document.getElementById('range-end').value = formatLocal(end);
                refresh();
            }

            function updateAuthSelect(codes, selected) {
                const select = document.getElementById('auth-code-select');
                const current = select.value || selected || initialAuthCode;
                const options = [];
                if (codes && codes.length > 1) options.push('ALL');
                if (codes) {
                    for (const code of codes) {
                        if (code && !options.includes(code)) options.push(code);
                    }
                }
                if (!options.includes(current)) options.unshift(current);
                select.innerHTML = '';
                for (const code of options) {
                    const option = document.createElement('option');
                    option.value = code;
                    /*
                    option.textContent = code === 'ALL' ? '全部使用者' : code;
                    */
                    option.textContent = code === 'ALL' ? 'ALL USERS' : code;
                    if (code === selected || code === current) option.selected = true;
                    select.appendChild(option);
                }
            }

            // Keep repaired server points and only fill long visual gaps.
            function smoothPoints(points) {
                if (points.length < 2) return points;
                const out = [{ ...points[0], _breakBefore: false }];
                for (let i = 1; i < points.length; i++) {
                    const a = points[i - 1];
                    const b = points[i];
                    if (!shouldConnectTrackPoints(a, b)) {
                        out.push({ ...b, _breakBefore: true });
                        continue;
                    }
                    const dist = distanceMeters(a, b);
                    const steps = Math.min(5, Math.max(1, Math.ceil(dist / 18)));
                    for (let s = 1; s < steps; s++) {
                        const t = s / steps;
                        out.push({
                            ...b,
                            lat: a.lat + (b.lat - a.lat) * t,
                            lng: a.lng + (b.lng - a.lng) * t,
                            speed: b.speed
                        });
                    }
                    out.push({ ...b, _breakBefore: false });
                }
                return out;
            }

            async function refresh() {
                try {
                    const res = await fetch(`/api/v1/map_data?${buildRangeQuery()}`);
                    const data = await res.json();
                    if (data.error) return;
                    updateAuthSelect(data.available_auth_codes || [], data.stats.auth_code || initialAuthCode);

                    document.getElementById('stats-content').innerHTML = `
                        資料庫軌跡列數: ${data.stats.total_rows_in_db}<br>
                        訂單點: ${data.hotspots.length}<br>
                        GPS repaired: ${data.stats.gps_dropped_points || 0} dropped<br>
                        Auth: ${data.stats.auth_code || '-'}<br>
                        Source: ${data.stats.trajectory_source || '-'}<br>
                        Timezone: ${data.stats.time_zone || 'Asia/Taipei (UTC+8)'}<br>
                        Range: ${data.stats.range_start || '-'} ~ ${data.stats.range_end || '-'}<br>
                        最新資料: ${data.stats.last_entry_time}
                    `;

                    // 1. 蝜芾ˊ?梢?
                    heatLayer.setLatLngs(data.hotspots.map(p => [p.lat, p.lng, 0.6]));

                    // 2. 蝜芾ˊ頠楚 (撟單?????
                    trajectoryGroup.clearLayers();
                    for (const code in data.trajectories) {
                        let points = data.trajectories[code];
                        if (!points || points.length === 0) continue;
                        const rawPoints = data.raw_trajectories ? data.raw_trajectories[code] : null;
                        if (document.getElementById('chk-raw').checked && rawPoints && rawPoints.length > 1) {
                            L.polyline(rawPoints.map(p => [p.lat, p.lng]), {
                                color: '#888', weight: 1, opacity: 0.35, dashArray: '2, 6'
                            }).addTo(trajectoryGroup);
                        }
                        if (document.getElementById('chk-smooth').checked) {
                            points = smoothPoints(points);
                        }

                        for (let i = 1; i < points.length; i++) {
                            const p1 = points[i-1]; const p2 = points[i];
                            if (p2._breakBefore || !shouldConnectTrackPoints(p1, p2)) continue;
                            L.polyline([[p1.lat, p1.lng], [p2.lat, p2.lng]], {
                                color: p2.speed < 20 ? '#00ff00' : (p2.speed < 50 ? '#ffff00' : '#ff0000'),
                                weight: 3, opacity: 0.6
                            }).addTo(trajectoryGroup);
                        }

                        const last = points[points.length - 1];
                        const marker = L.circleMarker([last.lat, last.lng], { radius: 6, color: '#fff', fillColor: '#007bff', fillOpacity: 0.9 }).addTo(trajectoryGroup);
                        marker.bindTooltip(`<b>Auth: ${code}</b><br>?? ${last.speed} km/h<br>??? ${last.state}`);
                    }

                    // 3. 蝜芾ˊ OD ?楝?????
                    odGroup.clearLayers();
                    orderPointGroup.clearLayers();
                    highlightGroup.clearLayers();
                    const areaStatsForMarkers = {};
                    data.hotspots.forEach(p => {
                        const areaKey = `${p.lat.toFixed(3)},${p.lng.toFixed(3)}`;
                        if (!areaStatsForMarkers[areaKey]) areaStatsForMarkers[areaKey] = { week: 0, month: 0, orders: [] };
                        if (p.is_recent_week) areaStatsForMarkers[areaKey].week++;
                        if (p.is_recent_month) areaStatsForMarkers[areaKey].month++;
                        areaStatsForMarkers[areaKey].orders.push(p);
                    });
                    data.hotspots.forEach(p => {
                        const areaKey = `${p.lat.toFixed(3)},${p.lng.toFixed(3)}`;
                        const stat = areaStatsForMarkers[areaKey] || { week: 0, month: 0 };
                        const m = L.circleMarker([p.lat, p.lng], {
                            radius: 4,
                            color: '#ffaa00',
                            weight: 2,
                            fillColor: '#ffaa00',
                            fillOpacity: 0.62
                        }).addTo(orderPointGroup);
                        m.bindPopup(orderPopupHtml(p, stat));
                        m.on('click', () => highlightOrderLink(p));
                    });
                    if (document.getElementById('chk-od').checked) {
                        const areaStats = {}; // ?冽蝯梯?????

                        data.hotspots.forEach(p => {
                            // ??絞閮揣撘?(???賊?敺?雿? 100m 蝭?)
                            const areaKey = `${p.lat.toFixed(3)},${p.lng.toFixed(3)}`;
                            if (!areaStats[areaKey]) areaStats[areaKey] = { week: 0, month: 0, orders: [] };
                            if (p.is_recent_week) areaStats[areaKey].week++;
                            if (p.is_recent_month) areaStats[areaKey].month++;
                            areaStats[areaKey].orders.push(p);

                            // 蝜芾ˊ OD ??
                            if (p.d_lat && p.d_lng) {
                                L.polyline([[p.lat, p.lng], [p.d_lat, p.d_lng]], {
                                    color: '#ffb000', weight: 1, opacity: 0.22, className: 'od-line'
                                }).addTo(odGroup);
                            }
                        });

                        // 暺??梢?憿舐內?孵澆?銵?
                        if (false) data.hotspots.forEach(p => {
                            const areaKey = `${p.lat.toFixed(3)},${p.lng.toFixed(3)}`;
                            const stat = areaStats[areaKey];
                            const m = L.circleMarker([p.lat, p.lng], { radius: 4, color: '#ffaa00', fillOpacity: 0.5 }).addTo(odGroup);
                            m.on('click', () => highlightOrderLink(p));
                            m.on('popupopen', () => {
                                const popup = m.getPopup();
                                if (popup) popup.setContent(orderPopupHtml(p, stat));
                            });
                            m.bindPopup(`
                                <div style="color:#000;">
                                    <b>???瘙???/b><br>
                                    銝?暺? ${p.pickup}<br>
                                    ??銝?: ${p.dest || '?芰'}<br><hr>
                                    <b>?箇?餌?:</b><br>
                                    - ?祇? ${stat.week} 甈?br>
                                    - ?祆?: ${stat.month} 甈?br>
                                    <small>??: ${p.time}</small>
                                </div>
                            `);
                        });
                    }

                } catch (e) { console.error(e); }
            }

            // --- ???曹耨?靽?銝? ---
            let currentTab = 'reports';
            function toggleAdmin() {
                const p = document.getElementById('admin-panel');
                p.style.display = p.style.display === 'none' ? 'block' : 'none';
                if (p.style.display === 'block') refreshAdmin();
            }
            function switchTab(tab) {
                currentTab = tab;
                document.getElementById('tab-reports').className = tab === 'reports' ? 'tab-btn active' : 'tab-btn';
                document.getElementById('tab-unresolved').className = tab === 'unresolved' ? 'tab-btn active' : 'tab-btn';
                document.getElementById('tab-list').className = tab === 'list' ? 'tab-btn active' : 'tab-btn';
                refreshAdmin();
            }
            async function refreshAdmin() {
                const content = document.getElementById('admin-content');
                if (currentTab === 'reports') {
                    content.innerHTML = "甇?????啣靽株???..";
                    try {
                        const res = await fetch(`http://${location.hostname}:${API_PORT}/get_logs?tags=FAILED_ORDER,AUTO_REPORT,MANUAL_REPORT&limit=100`);
                        const json = await res.json();
                        content.innerHTML = "";
                        if(json.data.length === 0) { content.innerHTML = "?怎閫??憭望??曹耨閮?"; return; }
                        json.data.forEach(item => {
                            const div = document.createElement('div');
                            div.className = 'report-item';
                            if (item.tag === 'MANUAL_REPORT') div.style.borderLeftColor = '#ffff00';
                            let addr = "";
                            if(item.tag === 'FAILED_ORDER') { addr = item.message.split('\\n')[0].replace('銝?:', '').trim(); }
                            else {
                                const addrMatch = item.message.match(/(?:地址|上車|下車|地點)[:：]\\s*([^\\n]+)/);
                                addr = addrMatch ? addrMatch[1].trim() : "";
                            }
                            const unicodeMatch = item.message.match(/\\\\u([0-9A-F]{4,5})/g);
                            const unicodeStr = unicodeMatch ? unicodeMatch.map(u => u).join("|") : "";
                            div.innerHTML = `
                                <div style="border-bottom:1px solid #333; margin-bottom:5px; padding-bottom:3px;">
                                    <b>Tag:</b> <span style="color:${item.tag === 'MANUAL_REPORT' ? '#ffff00' : '#00ff00'}">${item.tag}</span>
                                    <span style="float:right; color:#888;">${item.timestamp}</span>
                                </div>
                                <div style="color:#aaa; margin-bottom:8px; font-size:10px; background:#000; padding:3px;">${item.message.replace(/\\n/g, '<br>')}</div>
                                <div style="background:#111; padding:8px; border:1px solid #333; margin-bottom:5px;">
                                    <b style="color:#00ff00">[頧璅??唳?]</b><br>
                                    <input type="text" id="name_${item.id}" value="${addr}" placeholder="?唳??迂">
                                    <button class="btn" onclick="fetchCoords(${item.id})">?芸???摨扳?</button>
                                    <div style="display:flex; gap:5px; margin-top:3px;">
                                        <input type="text" id="lat_${item.id}" placeholder="蝺臬漲" style="width:45%">
                                        <input type="text" id="lng_${item.id}" placeholder="蝬漲" style="width:45%">
                                    </div>
                                    <button class="btn" onclick="saveLandmark(${item.id})" style="width:100%; margin-top:5px; background:#004400">?脣??唳?鞈</button>
                                </div>
                            `;
                            content.appendChild(div);
                        });
                    } catch(e) { content.innerHTML = "鞈???憭望?"; }
                } else if (currentTab === 'unresolved') {
                    content.innerHTML = "讀取待補座標...";
                    try {
                        const res = await fetch(`http://${location.hostname}:${API_PORT}/get_unresolved_geocodes?limit=120`);
                        const json = await res.json();
                        content.innerHTML = "";
                        if(!json.data || json.data.length === 0) {
                            content.innerHTML = "目前沒有待補座標。";
                            return;
                        }
                        json.data.forEach((item, idx) => {
                            const div = document.createElement('div');
                            div.className = 'landmark-item';
                            div.style.borderLeftColor = item.role === 'destination' ? '#ff5555' : '#00ff00';
                            const safeName = String(item.name || '').replace(/"/g, '&quot;');
                            div.innerHTML = `
                                <div style="border-bottom:1px solid #333; margin-bottom:5px; padding-bottom:3px;">
                                    <b>${item.role === 'destination' ? '下車' : '上車'}待補</b>
                                    <span style="float:right; color:#888;">${item.count} 筆</span>
                                </div>
                                <div style="color:#fff; margin-bottom:6px;">${safeName}</div>
                                <div style="color:#888; font-size:10px; margin-bottom:6px;">
                                    first: ${item.first_ts || '-'}<br>
                                    latest: ${item.latest_ts || '-'}
                                </div>
                                <input type="text" id="name_unresolved_${idx}" value="${safeName}" placeholder="地標或地址">
                                <button class="btn" onclick="fetchCoords('unresolved_${idx}')">查座標</button>
                                <div style="display:flex; gap:5px; margin-top:3px;">
                                    <input type="text" id="lat_unresolved_${idx}" placeholder="lat" style="width:45%">
                                    <input type="text" id="lng_unresolved_${idx}" placeholder="lng" style="width:45%">
                                </div>
                                <button class="btn" onclick="saveLandmark('unresolved_${idx}')" style="width:100%; margin-top:5px; background:#004400">補入地標並回填</button>
                            `;
                            content.appendChild(div);
                        });
                    } catch(e) { content.innerHTML = "待補座標讀取失敗"; }
                }
                // ... (?園??唳?皜?摩靽?銝?)
            }
            async function fetchCoords(id) {
                const addr = document.getElementById(`name_${id}`).value;
                if(!addr) return;
                const res = await fetch(`http://${location.hostname}:${API_PORT}/api/geocode?address=${encodeURIComponent(addr)}`);
                const json = await res.json();
                if(json.lat) {
                    document.getElementById(`lat_${id}`).value = json.lat.toFixed(6);
                    document.getElementById(`lng_${id}`).value = json.lng.toFixed(6);
                }
            }
            async function saveLandmark(id) {
                const name = document.getElementById(`name_${id}`).value;
                const lat = parseFloat(document.getElementById(`lat_${id}`).value);
                const lng = parseFloat(document.getElementById(`lng_${id}`).value);
                await fetch(`http://${location.hostname}:${API_PORT}/add_landmark`, {
                    method: 'POST', headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({ name, lat, lng, category: 'manual_fix' })
                });
                refreshAdmin();
            }

            setInterval(refresh, 5000);
            refresh();
        </script>
    </body>
    </html>
    """
    return render_template_string(
        html_template,
        token=token,
        auth_code=auth_code,
        start_value=start_value,
        end_value=end_value,
    )

if __name__ == '__main__':
    app.run(
        host=os.getenv("ROBOTAXI_READ_HOST", "127.0.0.1"),
        port=int(os.getenv("ROBOTAXI_READ_PORT", "5001")),
    )
