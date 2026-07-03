# C:/Users/GameBoy/AndroidStudioProjects/MyApplication/Reciever_Read.py
import sqlite3
from flask import Flask, request, jsonify, abort, render_template_string
import os
from datetime import datetime
from math import radians, cos, sin, asin, sqrt

app = Flask(__name__)
DB_READ = "quality_orders.db"
# 監控資料庫通常位於專案根目錄 (Reciever.py 所在位置)
DB_MONITOR_PATH = "C:/Users/GameBoy/AndroidStudioProjects/MyApplication/robotaxi_monitor.db"

# [安全性管理]
AUTHORIZED_TABLET_TOKENS = {
    token.strip()
    for token in os.getenv("ROBOTAXI_TABLET_VIEW_TOKENS", "").split(",")
    if token.strip()
}
B_PUSH_TOKEN = os.getenv("B_ACCESS_TOKEN", "").strip()

def haversine(lon1, lat1, lon2, lat2):
    """計算兩點間的公里數"""
    lon1, lat1, lon2, lat2 = map(radians, [lon1, lat1, lon2, lat2])
    dlon = lon2 - lon1
    dlat = lat2 - lat1
    a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
    c = 2 * asin(sqrt(a))
    return c * 6371

def init_db():
    with sqlite3.connect(DB_READ) as conn:
        conn.execute('''CREATE TABLE IF NOT EXISTS quality_orders
                         (id INTEGER PRIMARY KEY AUTOINCREMENT,
                          order_id TEXT UNIQUE, pickup TEXT, destination TEXT,
                          amount INTEGER, distance REAL, status TEXT DEFAULT 'available',
                          pushed_at DATETIME DEFAULT CURRENT_TIMESTAMP)''')
        conn.execute('''CREATE TABLE IF NOT EXISTS revoked_tokens
                         (token TEXT PRIMARY KEY, revoked_at DATETIME DEFAULT CURRENT_TIMESTAMP)''')
        print("A-Read (戰術地圖引擎) 已啟動於 Port 5001")

def is_token_revoked(token):
    try:
        with sqlite3.connect(DB_READ) as conn:
            res = conn.execute("SELECT 1 FROM revoked_tokens WHERE token = ?", (token,)).fetchone()
            return res is not None
    except: return False

# --- [視覺化 API] ---

@app.route('/api/v1/map_data', methods=['GET'])
def get_map_data():
    """提供前端地圖所需的軌跡與熱點數據"""
    token = request.args.get("token")
    if token not in AUTHORIZED_TABLET_TOKENS or is_token_revoked(token): abort(401)

    today_start = datetime.now().strftime('%Y-%m-%d 00:00:00')
    trajectories = {}
    hotspots = []

    if not os.path.exists(DB_MONITOR_PATH):
        return jsonify({"trajectories": {}, "hotspots": [], "error": "Monitor DB not found"})

    try:
        # 以唯讀模式開啟資料庫，確保不鎖定 Reciever.py 的寫入
        conn = sqlite3.connect(f"file:{DB_MONITOR_PATH}?mode=ro", uri=True)
        conn.row_factory = sqlite3.Row

        # 1. 抓取今日軌跡 (按車輛分組)
        logs = conn.execute("""SELECT auth_code, lat, lng, timestamp
                               FROM location_logs
                               WHERE timestamp >= ?
                               ORDER BY auth_code, timestamp ASC""", (today_start,)).fetchall()

        for row in logs:
            code = row['auth_code']
            if code not in trajectories: trajectories[code] = []

            lat, lng = row['lat'], row['lng']
            ts = row['timestamp']
            speed = 0.0

            if trajectories[code]:
                prev = trajectories[code][-1]
                dist = haversine(prev['lng'], prev['lat'], lng, lat)
                try:
                    t1 = datetime.strptime(prev['time'], '%Y-%m-%d %H:%M:%S')
                    t2 = datetime.strptime(ts, '%Y-%m-%d %H:%M:%S')
                    dt = (t2 - t1).total_seconds()
                    if dt > 0: speed = (dist / dt) * 3600 # 換算為 km/h
                except: pass

            trajectories[code].append({
                "lat": lat, "lng": lng, "time": ts, "speed": round(speed, 1)
            })

        # 2. 抓取今日訂單熱點
        orders = conn.execute("""SELECT lat, lng FROM captured_orders
                                 WHERE timestamp >= ? AND lat IS NOT NULL""", (today_start,)).fetchall()
        hotspots = [{"lat": r['lat'], "lng": r['lng']} for r in orders]
        conn.close()
    except Exception as e:
        return jsonify({"error": str(e)}), 500

    return jsonify({"trajectories": trajectories, "hotspots": hotspots})

# --- [戰術地圖前端網頁] ---

@app.route('/map')
def tactical_map():
    token = request.args.get("token", "")
    html_template = """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Robotaxi 戰術監控系統</title>
        <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
        <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
        <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
        <script src="https://unpkg.com/leaflet.heat@0.2.0/dist/leaflet-heat.js"></script>
        <style>
            body, html, #map { height: 100%; margin: 0; background: #0b0e11; overflow: hidden; }
            #info { position: absolute; top: 15px; right: 15px; z-index: 1000; background: rgba(11, 14, 17, 0.95);
                    color: #00ff00; padding: 15px; border-radius: 10px; font-family: 'Courier New', monospace;
                    font-size: 13px; border: 1px solid #343a40; box-shadow: 0 4px 20px rgba(0,0,0,0.6); }
            .status-dot { height: 8px; width: 8px; background-color: #00ff00; border-radius: 50%; display: inline-block; margin-right: 8px; animation: blink 1.2s infinite; }
            @keyframes blink { 0% { opacity: 1; } 50% { opacity: 0.3; } 100% { opacity: 1; } }
            #legend { position: absolute; bottom: 30px; left: 20px; z-index: 1000; background: rgba(0,0,0,0.85);
                      color: #fff; padding: 12px; border-radius: 8px; font-size: 11px; line-height: 1.8; border: 1px solid #444; }
        </style>
    </head>
    <body>
        <div id="info">
            <span class="status-dot"></span><b>ROBOTAXI TACTICAL UNIT</b><br>
            系統狀態: 正常運作<br>
            同步時間: <span id="update-time">-</span><br>
            目前車輛: <span id="car-count">0</span><br>
            今日熱點: <span id="order-count">0</span>
        </div>
        <div id="legend">
            <b>速度分析監控</b><br>
            <span style="color:#ff4d4d">■</span> < 10 km/h (待命/停等)<br>
            <span style="color:#00ff00">■</span> 10 - 40 km/h (一般穿梭)<br>
            <span style="color:#00d2ff">■</span> > 40 km/h (巡航/快速路)
        </div>
        <div id="map"></div>
        <script>
            const token = "{{ token }}";
            const map = L.map('map', { zoomControl: false }).setView([25.0478, 121.5170], 12);

            // 使用 Dark Mode 底圖 (CartoDB Dark Matter)
            L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
                attribution: '&copy; CartoDB'
            }).addTo(map);

            const heatLayer = L.heatLayer([], {radius: 25, blur: 15, max: 0.8, gradient: {0.4: 'blue', 0.65: 'lime', 1: 'red'}}).addTo(map);
            const pathGroup = L.layerGroup().addTo(map);

            function getColor(speed) {
                if (speed > 40) return '#00d2ff';
                if (speed > 10) return '#00ff00';
                return '#ff4d4d';
            }

            async function updateData() {
                try {
                    const response = await fetch(`/api/v1/map_data?token=${token}`);
                    const data = await response.json();
                    if(data.error) { console.error(data.error); return; }

                    document.getElementById('update-time').innerText = new Date().toLocaleTimeString();
                    document.getElementById('order-count').innerText = data.hotspots.length;

                    // 1. 更新熱點圖
                    const heatPoints = data.hotspots.map(p => [p.lat, p.lng, 0.6]);
                    heatLayer.setLatLngs(heatPoints);

                    // 2. 更新軌跡線
                    pathGroup.clearLayers();
                    let carCount = 0;
                    for (const code in data.trajectories) {
                        carCount++;
                        const points = data.trajectories[code];
                        for (let i = 1; i < points.length; i++) {
                            const segment = [[points[i-1].lat, points[i-1].lng], [points[i].lat, points[i].lng]];
                            L.polyline(segment, { color: getColor(points[i].speed), weight: 4, opacity: 0.85 }).addTo(pathGroup);
                        }
                        // 標記目前位置
                        const last = points[points.length - 1];
                        L.circleMarker([last.lat, last.lng], {
                            radius: 8, color: '#fff', fillColor: '#007bff', fillOpacity: 1, weight: 2
                        }).addTo(pathGroup).bindPopup(`<b>司機代號: ${code}</b><br>速度: ${last.speed} km/h<br>最後更新: ${last.time}`);
                    }
                    document.getElementById('car-count').innerText = carCount;
                } catch (e) { console.error("同步失敗", e); }
            }

            setInterval(updateData, 30000); // 每 30 秒自動刷新
            updateData();
        </script>
    </body>
    </html>
    """
    return render_template_string(html_template, token=token)

# --- [原有端點保留] ---
@app.route('/push_order', methods=['POST'])
def push_order():
    if request.headers.get("X-B-Token") != B_PUSH_TOKEN: abort(403)
    data = request.json
    with sqlite3.connect(DB_READ) as conn:
        conn.execute("""INSERT OR REPLACE INTO quality_orders
                        (order_id, pickup, destination, amount, distance, status)
                        VALUES (?, ?, ?, ?, ?, 'available')""",
                     (data['order_id'], data['pickup'], data['destination'], data['amount'], data['distance']))
        conn.commit()
    return jsonify({"status": "pushed"}), 200

@app.route('/v1/get_orders', methods=['GET'])
def get_orders_v1():
    token = request.headers.get("X-Tablet-Token")
    if token not in AUTHORIZED_TABLET_TOKENS or is_token_revoked(token): abort(401)
    with sqlite3.connect(DB_READ) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.execute("SELECT * FROM quality_orders WHERE status = 'available' ORDER BY pushed_at DESC LIMIT 50")
        return jsonify([dict(row) for row in cursor.fetchall()])

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5001)
