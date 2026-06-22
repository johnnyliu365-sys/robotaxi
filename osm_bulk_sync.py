import requests
import sqlite3
import json
import os
from datetime import datetime

# --- 配置區 ---
# 定義抓取範圍 (南緯, 西經, 北緯, 東經)
# 範例：涵蓋大台北核心區 (板橋、台北、三重、中永和、新店、汐止)
BBOX = "24.90,121.40,25.15,121.65"

# 本地資料庫名稱
DB_NAME = "local_geo_data.db"

def init_db():
    """初始化本地地理資料庫"""
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    # 建立表格：儲存路名與地標
    c.execute('''CREATE TABLE IF NOT EXISTS osm_features
                 (id INTEGER PRIMARY KEY,
                  name TEXT,
                  type TEXT,
                  lat REAL,
                  lng REAL,
                  tags TEXT)''')
    # 建立索引以利秒級查詢
    c.execute("CREATE INDEX IF NOT EXISTS idx_name ON osm_features(name)")
    conn.commit()
    return conn

def bulk_sync_from_osm():
    """執行一次性大規模同步"""
    overpass_url = "https://overpass-api.de/api/interpreter"

    # Overpass QL 指令：
    # 1. node[name]: 抓取區域內所有有名字的點 (地標、商店、車站)
    # 2. way[highway][name]: 抓取區域內所有有名字的道路
    # [out:json][timeout:180]: 設定 JSON 輸出及較長的超時時間
    query = f"""
    [out:json][timeout:180];
    (
      node({BBOX})["name"];
      way({BBOX})["highway"]["name"];
    );
    out center;
    """

    print(f"[{datetime.now()}] 啟動大規模同步...")
    print(f"目標區域: {BBOX}")
    print("正在請求 Overpass API (數據量大時可能需要 1-2 分鐘)，請稍候...")

    try:
        # 使用 POST 發送大數據量請求
        response = requests.post(overpass_url, data={'data': query}, timeout=200)
        response.raise_for_status()
        result = response.json()
        elements = result.get('elements', [])

        print(f"抓取成功！取得 {len(elements)} 筆地理要素。")

        conn = init_db()
        c = conn.cursor()

        # 為了保持資料純淨，同步前先清空舊資料
        c.execute("DELETE FROM osm_features")

        count = 0
        for el in elements:
            tags = el.get('tags', {})
            name = tags.get('name')
            if not name: continue

            # 取得要素類型 (道路類別或設施類別)
            f_type = tags.get('highway', tags.get('amenity', 'poi'))

            # 取得座標 (node 直接取 lat, way 則使用 center 座標)
            lat = el.get('lat') or el.get('center', {}).get('lat')
            lng = el.get('lon') or el.get('center', {}).get('lon')

            if lat and lng:
                c.execute("INSERT INTO osm_features (name, type, lat, lng, tags) VALUES (?, ?, ?, ?, ?)",
                          (name, f_type, lat, lng, json.dumps(tags, ensure_ascii=False)))
                count += 1

        conn.commit()
        conn.close()
        print(f"[{datetime.now()}] 寫入完成！已儲存 {count} 筆資料至 {DB_NAME}")

    except Exception as e:
        print(f"同步過程中發生錯誤: {e}")

if __name__ == "__main__":
    # 執行同步
    bulk_sync_from_osm()

    # 示範查詢：同步完後可以直接在本地查
    print("\n--- 本地查詢測試 ---")
    conn = sqlite3.connect(DB_NAME)
    test_name = "中山路"
    res = conn.execute("SELECT name, type, lat, lng FROM osm_features WHERE name LIKE ? LIMIT 5", (f"%{test_name}%",)).fetchall()
    for r in res:
        print(f"找到: {r[0]} ({r[1]}) -> 座標: {r[2]}, {r[3]}")
    conn.close()
