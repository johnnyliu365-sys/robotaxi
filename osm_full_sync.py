import requests
import sqlite3
import json
import os
import time
from datetime import datetime

# --- 配置區 (符合規則：廣域範圍，一次性抓取) ---
# 北至基隆 (25.30)、南至大溪 (24.80)、西至桃園 (121.15)、東至瑞芳 (121.90)
CHUNKS = [
    {"name": "西北 (台北市區/北投/淡水)", "bbox": "25.05,121.15,25.30,121.50"},
    {"name": "東北 (內湖/汐止/基隆/瑞芳)", "bbox": "25.05,121.50,25.30,121.90"},
    {"name": "西南 (桃園/中壢/板橋/土城)", "bbox": "24.80,121.15,25.05,121.50"},
    {"name": "東南 (新店/深坑/平溪/大溪)", "bbox": "24.80,121.50,25.05,121.90"}
]

DB_NAME = "local_osm_assets.db"

# 鏡像站點 (全球備援)
MIRRORS = [
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
    "https://z.overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter"
]

def init_db():
    conn = sqlite3.connect(DB_NAME)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS osm_data
                 (id INTEGER PRIMARY KEY, name TEXT, category TEXT, type TEXT, lat REAL, lng REAL, tags TEXT)''')
    c.execute("CREATE INDEX IF NOT EXISTS idx_name ON osm_data(name)")
    conn.commit()
    return conn

def fetch_chunk(chunk_name, bbox):
    # --- 符合規則：明確的 User-Agent ---
    # 說明應用名稱，避免被判定為無名爬蟲
    headers = {
        "User-Agent": "RobotaxiMapCollector/1.0 (FSD_Data_Project; contact: dev@example.com)",
        "Accept": "application/json"
    }

    # --- 符合規則：明確指定 [out:json] ---
    query = f"""
    [out:json][timeout:300];
    (
      node({bbox})["name"];
      way({bbox})["highway"]["name"];
      node({bbox})["addr:housenumber"];
    );
    out center;
    """

    for url in MIRRORS:
        try:
            print(f"  > 正在從 {url} 獲取 {chunk_name} ...")
            # 採取最標準的 POST 提交方式
            response = requests.post(url, data={'data': query}, headers=headers, timeout=300)

            if response.status_code == 200:
                return response.json().get('elements', [])
            else:
                print(f"    ⚠️ 站點 {url} 回應錯誤 {response.status_code}")
                # 406 錯誤特別處理：如果還是 406，嘗試移除 Accept 標頭重試一次
                if response.status_code == 406:
                    print("    (嘗試移除 Accept 標頭再次重試...)")
                    headers.pop("Accept", None)
                    response = requests.post(url, data={'data': query}, headers=headers, timeout=300)
                    if response.status_code == 200:
                        return response.json().get('elements', [])
        except Exception as e:
            print(f"    ❌ 連線異常: {e}")
            continue
    return None

def run_chunked_sync():
    print(f"[{datetime.now()}] 啟動符合 OSM 規範的『分片全量同步』...")
    print(f"目標：建立本地離線地理庫，減少對 Google API 的需求。")

    conn = init_db()
    c = conn.cursor()
    c.execute("DELETE FROM osm_data") # 確保是一次性全新同步
    conn.commit()

    total_count = 0
    for chunk in CHUNKS:
        elements = fetch_chunk(chunk['name'], chunk['bbox'])
        if elements:
            print(f"  ✅ {chunk['name']} 取得 {len(elements)} 筆資料，正在寫入...")
            chunk_success = 0
            for el in elements:
                tags = el.get('tags', {})
                name = tags.get('name') or f"{tags.get('addr:street', '')}{tags.get('addr:housenumber', '')}"
                if not name: continue

                category = "road" if "highway" in tags else "poi"
                f_type = tags.get('highway', tags.get('amenity', tags.get('shop', 'other')))

                lat = el.get('lat') or el.get('center', {}).get('lat')
                lng = el.get('lon') or el.get('center', {}).get('lon')

                if lat and lng:
                    c.execute("INSERT INTO osm_data (name, category, type, lat, lng, tags) VALUES (?, ?, ?, ?, ?, ?)",
                              (name, category, f_type, lat, lng, json.dumps(tags, ensure_ascii=False)))
                    chunk_success += 1

            conn.commit()
            total_count += chunk_success
            print(f"  目前累計筆數: {total_count}")
        else:
            print(f"  ❌ {chunk['name']} 同步失敗。請檢查網路或稍後重試。")

        # --- 符合規則：不要高頻抓取 ---
        # 區塊間隔 10 秒，保護 Overpass 伺服器
        time.sleep(10)

    conn.close()
    print(f"\n[{datetime.now()}] 同步完成。總計 {total_count} 筆本地地理資料。")

if __name__ == "__main__":
    run_chunked_sync()
