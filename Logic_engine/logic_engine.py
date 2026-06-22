import requests
import numpy as np
import time
import os
import csv
import json
from datetime import datetime
from math import radians, cos, sin, asin, sqrt, pi
from collections import defaultdict, deque

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# --- 安全載入環境變數 ---
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(BASE_DIR, ".env"))
except ImportError:
    pass

# --- 運算配置區 ---
A_MACHINE_URL = os.getenv("A_MACHINE_URL", "http://100.124.154.28:5000")
B_TOKEN = os.getenv("B_ACCESS_TOKEN", "ROBOTAXI_V1_SECURE_TOKEN_2024")
SAVE_DIR = os.path.join(BASE_DIR, "training_data")
ANALYSIS_DIR = os.path.join(BASE_DIR, "demand_analysis")
STATE_FILE = os.path.join(BASE_DIR, "last_processed_ts.txt")
DEMAND_LOG = os.path.join(ANALYSIS_DIR, "order_records.csv")
# 原本的固定檔名改為動態生成，此處保留變數僅供參考，實際邏輯移至函式內
ORIGIN_POINT = (25.1957, 121.4252)
SEQ_LEN = 10
VELOCITY_THRESHOLD = 0.5 # 判定為移動的最小速度 (m/s)

# 車站資料來源
STATION_GEOJSON = os.path.join(BASE_DIR, "taiwan_stations.geojson")
STATION_CSV = os.path.join(BASE_DIR, "taiwan_stations.csv")

def load_hubs():
    hubs = []
    if os.path.exists(STATION_GEOJSON):
        try:
            with open(STATION_GEOJSON, 'r', encoding='utf-8') as f:
                data = json.load(f)
                features = data.get('features', [])
                for feature in features:
                    geom = feature.get('geometry', {})
                    if geom.get('type') == 'Point':
                        coords = geom.get('coordinates')
                        hubs.append((coords[1], coords[0]))
        except: pass
    if not hubs:
        hubs = [(25.0478, 121.5170), (25.0131, 121.4638), (25.0531, 121.6071), (25.1678, 121.4456)]
    return hubs

HUBS = load_hubs()
FLEET_BUFFER = {}
DEMAND_TS_CACHE = None
ENV_CELL_DEG = 0.005

# 確保目錄結構
for d in [os.path.join(SAVE_DIR, "moving"), os.path.join(SAVE_DIR, "stationary"), ANALYSIS_DIR]:
    if not os.path.exists(d): os.makedirs(d)

def haversine_km(lat1, lon1, lat2, lon2):
    if None in [lat1, lon1, lat2, lon2]: return 0.0
    try:
        lon1, lat1, lon2, lat2 = map(radians, [float(lon1), float(lat1), float(lon2), float(lat2)])
        dlon, dlat = lon2 - lon1, lat2 - lat1
        a = sin(dlat/2)**2 + cos(lat1) * cos(lat2) * sin(dlon/2)**2
        return 2 * asin(sqrt(a)) * 6371
    except: return 0.0

def latlng_to_meters(lat, lng):
    R = 6371000
    phi_origin = np.radians(ORIGIN_POINT[0])
    y = (lat - ORIGIN_POINT[0]) * (np.pi / 180) * R
    x = (lng - ORIGIN_POINT[1]) * (np.pi / 180) * R * np.cos(phi_origin)
    return x, y

def get_dist_to_hub(lat, lng):
    dists = [haversine_km(lat, lng, h[0], h[1]) for h in HUBS]
    return min(dists) if dists else 99.0

def grid_key(lat, lng, cell_deg=ENV_CELL_DEG):
    try:
        return int(float(lat) / cell_deg), int(float(lng) / cell_deg)
    except:
        return None

def neighbor_keys(key, radius=1):
    if key is None: return []
    x, y = key
    return [(x + dx, y + dy) for dx in range(-radius, radius + 1) for dy in range(-radius, radius + 1)]

def build_environment_index(rows):
    """Build a coarse spatial index so traffic/pressure is not O(n^2)."""
    vehicle_grid = defaultdict(list)
    order_grid = defaultdict(list)
    for idx, row in enumerate(rows):
        key = grid_key(row.get('lat'), row.get('lng'))
        if key: vehicle_grid[key].append(idx)

        if row.get('p_lat') and row.get('p_lng'):
            p_key = grid_key(row.get('p_lat'), row.get('p_lng'))
            if p_key: order_grid[p_key].append(idx)
    return {"vehicle_grid": vehicle_grid, "order_grid": order_grid, "rows": rows}

def calculate_environmental_factors(row, all_rows):
    lat, lng = row['lat'], row['lng']
    traffic_count, order_count = 0, 0
    for other in all_rows:
        d = haversine_km(lat, lng, other['lat'], other['lng'])
        if d < 0.5: traffic_count += 1
        if other.get('p_lat') and haversine_km(lat, lng, other['p_lat'], other['p_lng']) < 1.0:
            order_count += 1
    return traffic_count, order_count

def calculate_environmental_factors_fast(row, env_index):
    lat, lng = row.get('lat'), row.get('lng')
    key = grid_key(lat, lng)
    if key is None:
        return 0, 0

    rows = env_index["rows"]
    traffic_count, order_count = 0, 0

    for nk in neighbor_keys(key, radius=1):
        for idx in env_index["vehicle_grid"].get(nk, []):
            other = rows[idx]
            if haversine_km(lat, lng, other.get('lat'), other.get('lng')) < 0.5:
                traffic_count += 1

    for nk in neighbor_keys(key, radius=2):
        for idx in env_index["order_grid"].get(nk, []):
            other = rows[idx]
            if haversine_km(lat, lng, other.get('p_lat'), other.get('p_lng')) < 1.0:
                order_count += 1

    return traffic_count, order_count

def get_time_features(ts_str):
    dt = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
    curr_seconds = dt.hour * 3600 + dt.minute * 60 + dt.second
    angle = 2 * pi * curr_seconds / 86400.0
    return sin(angle), cos(angle)

def log_demand_record(row):
    """將單筆訂單資訊存入需求分析 CSV"""
    global DEMAND_TS_CACHE
    if not row.get('p_lat'): return

    file_exists = os.path.exists(DEMAND_LOG)
    if DEMAND_TS_CACHE is None:
        DEMAND_TS_CACHE = deque(maxlen=2000)
        if file_exists:
            try:
                with open(DEMAND_LOG, 'r', encoding='utf-8-sig') as f:
                    reader = csv.reader(f)
                    next(reader, None) # 跳過 header
                    for r in reader:
                        if r: DEMAND_TS_CACHE.append(r[0])
            except: pass

    if row['timestamp'] in DEMAND_TS_CACHE: return

    with open(DEMAND_LOG, 'a', encoding='utf-8-sig', newline='') as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(['timestamp', 'auth_code', 'pick_lat', 'pick_lng', 'dest_lat', 'dest_lng', 'dist_hub'])
        writer.writerow([
            row['timestamp'], row['auth_code'],
            row['p_lat'], row['p_lng'],
            row.get('dest_lat'), row.get('dest_lng'),
            get_dist_to_hub(row['p_lat'], row['p_lng'])
        ])
        DEMAND_TS_CACHE.append(row['timestamp'])

def load_recent_demand_timestamps(limit=2000):
    """Compatibility placeholder for older operational notes."""
    existing_timestamps = set()
    if os.path.exists(DEMAND_LOG):
        try:
            with open(DEMAND_LOG, 'r', encoding='utf-8-sig') as f:
                reader = csv.reader(f)
                next(reader, None) # 跳過 header
                for r in list(reader)[-limit:]:
                    if r: existing_timestamps.add(r[0])
        except: pass
    return existing_timestamps

def pull_manual_reports():
    """抓取 A 機標記為 MANUAL_REPORT 或 AUTO_REPORT 的報修日誌，並按日期存放"""
    headers = {"X-B-Token": B_TOKEN}
    tags = ["MANUAL_REPORT", "AUTO_REPORT"]

    # 根據當天日期生成檔名
    today_str = datetime.now().strftime('%Y-%m-%d')
    daily_log_path = os.path.join(ANALYSIS_DIR, f"manual_reports_{today_str}.txt")

    new_total = 0
    for tag in tags:
        try:
            response = requests.get(f"{A_MACHINE_URL}/get_logs?tag={tag}", headers=headers, timeout=10)
            res_json = response.json()
            if res_json.get('status') == 'success' and res_json.get('data'):
                last_entries_content = ""
                if os.path.exists(daily_log_path):
                    with open(daily_log_path, 'r', encoding='utf-8') as f:
                        last_entries_content = f.read()

                with open(daily_log_path, 'a', encoding='utf-8') as f:
                    for entry in res_json['data']:
                        msg = entry.get('message', '')
                        ts = entry.get('timestamp', '')
                        content = f"[{ts}] {msg}"
                        # 檢查時間戳，避免重複同步
                        if ts not in last_entries_content:
                            f.write(content + "\n")
                            f.write("-" * 60 + "\n")
                            new_total += 1
        except: pass

    if new_total > 0:
        print(f"[{datetime.now().strftime('%H:%M:%S')}] 同步 {new_total} 筆報修至 {daily_log_path}")

def pull_demand_only():
    """獨立拉取 A 機所有已解析訂單，解決車沒動時數據遺漏問題"""
    headers = {"X-B-Token": B_TOKEN}
    try:
        response = requests.get(f"{A_MACHINE_URL}/get_demand_data", headers=headers, timeout=10)
        res_json = response.json()
        if res_json['status'] == 'success' and res_json['data']:
            for order in res_json['data']:
                mock_row = {
                    'timestamp': order['timestamp'],
                    'auth_code': 'REMOTE_SYNC',
                    'p_lat': order['lat'],
                    'p_lng': order['lng'],
                    'dest_lat': order.get('dest_lat'),
                    'dest_lng': order.get('dest_lng')
                }
                log_demand_record(mock_row)
    except Exception as e:
        print(f"[市場數據同步異常] {e}")

def pull_and_process_fsd():
    global FLEET_BUFFER
    headers = {"X-B-Token": B_TOKEN}
    since_ts = None
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r") as f: since_ts = f.read().strip()
        except: pass

    params = {"since_ts": since_ts} if since_ts else {"minutes": 5}

    try:
        # 性能優化：增加超時容忍度至 30 秒，解決高負載下拉取超時問題
        response = requests.get(f"{A_MACHINE_URL}/get_batch_data", params=params, headers=headers, timeout=30)
        res_json = response.json()
        if res_json['status'] != 'success' or res_json['count'] == 0: return

        raw_data = res_json['data']
        latest_ts = raw_data[-1]['timestamp']
        print(f"[{datetime.now().strftime('%H:%M:%S')}] 處理 {len(raw_data)} 軌跡點位...")
        env_index = build_environment_index(raw_data)

        for row in raw_data:
            if row.get('p_lat'): log_demand_record(row)

            code = row['auth_code']
            if code not in FLEET_BUFFER: FLEET_BUFFER[code] = []

            p_lat, d_lat = row.get('p_lat'), row.get('dest_lat')
            tx, ty, has_goal = 0.0, 0.0, False
            if p_lat and d_lat:
                tx, ty = latlng_to_meters(d_lat, row['dest_lng']); has_goal = True
            elif p_lat:
                tx, ty = latlng_to_meters(p_lat, row['p_lng']); has_goal = True

            traffic, pressure = calculate_environmental_factors_fast(row, env_index)
            cur_x, cur_y = latlng_to_meters(row['lat'], row['lng'])
            t_sin, t_cos = get_time_features(row['timestamp'])

            FLEET_BUFFER[code].append({
                'x': cur_x, 'y': cur_y, 'ts': datetime.strptime(row['timestamp'], "%Y-%m-%d %H:%M:%S").timestamp(),
                'state': 1 if has_goal else 0, 'tx': tx, 'ty': ty,
                'dist_hub': get_dist_to_hub(row['lat'], row['lng']),
                'traffic': traffic, 'pressure': pressure, 't_sin': t_sin, 't_cos': t_cos
            })

        for code in list(FLEET_BUFFER.keys()):
            pts = FLEET_BUFFER[code]
            if len(pts) < SEQ_LEN: continue
            pts.sort(key=lambda p: p['ts'])

            sequences, max_v = [], 0.0
            for i in range(1, len(pts)):
                dt = pts[i]['ts'] - pts[i-1]['ts']
                if dt <= 0: continue
                vx, vy = (pts[i]['x'] - pts[i-1]['x'])/dt, (pts[i]['y'] - pts[i-1]['y'])/dt
                max_v = max(max_v, sqrt(vx**2 + vy**2))

                feat = [
                    pts[i]['x'], pts[i]['y'], vx, vy,
                    pts[i]['state'], pts[i]['tx']-pts[i]['x'], pts[i]['ty']-pts[i]['y'],
                    max(0.0, 1.0 - abs(dt - 15.0)/60.0), pts[i]['dist_hub'],
                    pts[i]['traffic'], pts[i]['pressure'], pts[i]['t_sin'], pts[i]['t_cos']
                ]
                sequences.append(feat)

            if len(sequences) >= SEQ_LEN:
                subfolder = "moving" if max_v > VELOCITY_THRESHOLD else "stationary"
                final_seq = np.array(sequences[-SEQ_LEN:], dtype=np.float32)
                np.save(os.path.join(SAVE_DIR, subfolder, f"v12_{code}_{int(pts[-1]['ts'])}.npy"), final_seq)

            FLEET_BUFFER[code] = pts[-SEQ_LEN:]

        with open(STATE_FILE, "w") as f: f.write(latest_ts)

    except Exception as e:
        print(f"[B機異常] {e}")

if __name__ == '__main__':
    print("Logic Engine v5.8 - Multi-File Reporting Mode Active")
    while True:
        pull_and_process_fsd() # 軌跡與實時訂單處理
        pull_demand_only()     # 獨立訂單庫同步
        pull_manual_reports()  # 同步報修日誌 (按日期存檔)
        time.sleep(15)
