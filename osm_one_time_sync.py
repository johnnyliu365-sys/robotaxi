import requests
import sqlite3
import json
from datetime import datetime

# --- 配置區 ---
# 定義抓取範圍 (左下角 LNG, LAT, 右上角 LNG, LAT)
# 預設範例：大台北地區 (經度 121.4~121.6, 緯度 24.9~25.2)
BBOX = "24.9,121.4,25.2,121.6"
DB_NAME = "local_geo_data.db"

def init_local_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    # 建立道路與地標表
    c.execute('''CREATE TABLE IF NOT EXISTS osm_features
                 (id INTEGER PRIMARY KEY, name TEXT, type TEXT, lat REAL, lng REAL, tags TEXT)''')
    c.execute("CREATE INDEX IF NOT EXISTS idx_name ON osm_features(name)")
    conn.commit()
    return conn

def sync_osm_data():
    overpass_url = "https://overpass-api.de/api/interpreter"

    # 抓取該區域內所有具備名稱的道路 (way) 與 設施 (node)
    # [timeout:180] 增加超時時間以應對大數據量
    query = f"""
    [out:json][timeout:180];
    (
      node({BBOX})["name"];
      way({BBOX})["highway"]["name"];
    );
    out center;
    """

    print(f"[{datetime.now()}] 正在啟動一次性同步，範圍: {BBOX}...")

    try:
        response = requests.post(overpass_url, data={'data': query}, timeout=200)
        response.raise_for_status()
        elements = response.json().get('elements', [])
        print(f"抓取完成，共計 {len(elements)} 筆地理要素。開始寫入資料庫...")

        conn = init_local_db()
        c = conn.cursor()

        # 先清空舊資料
        c.execute("DELETE FROM osm_features")

        for el in elements:
            name = el.get('tags', {}).get('name')
            if not name: continue

            f_type = el.get('tags', {}).get('highway', el.get('tags', {}).get('amenity', 'other'))

            # 對於 way，使用 center 座標
            lat = el.get('lat') or el.get('center', {}).get('lat')
            lng = el.get('lon') or el.get('center', {}).get('lon')

            if lat and lng:
                c.execute("INSERT INTO osm_features (name, type, lat, lng, tags) VALUES (?, ?, ?, ?, ?)",
                          (name, f_type, lat, lng, json.dumps(el.get('tags'), ensure_ascii=False)))

        conn.commit()
        conn.close()
        print(f"[{datetime.now()}] 同步成功！資料已存入 {DB_NAME}")

    except Exception as e:
        print(f"同步失敗: {e}")

if __name__ == "__main__":
    sync_osm_data()
