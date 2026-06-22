import requests
import json
import os

def fetch_osm_data(lat, lng, radius=500, output_file="local_osm_data.json"):
    """
    透過 Overpass API 抓取指定座標周邊的道路與地標資料
    """
    overpass_url = "https://overpass-api.de/api/interpreter"

    # Overpass QL 查詢語句：抓取周邊的道路 (highway) 與 公共設施 (amenity)
    overpass_query = f"""
    [out:json][timeout:25];
    (
      node(around:{radius}, {lat}, {lng})["amenity"];
      way(around:{radius}, {lat}, {lng})["highway"];
      node(around:{radius}, {lat}, {lng})["railway"="station"];
    );
    out body;
    >;
    out skel qt;
    """

    print(f"正在從 Overpass API 抓取座標 ({lat}, {lng}) 周邊 {radius}m 的數據...")

    try:
        response = requests.post(overpass_url, data={'data': overpass_query}, timeout=30)
        response.raise_for_status()
        data = response.json()

        # 存儲為本地 JSON 檔案
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

        element_count = len(data.get('elements', []))
        print(f"成功！抓取到 {element_count} 個地理要素，已儲存至: {output_file}")
        return data

    except requests.exceptions.RequestException as e:
        print(f"抓取失敗: {e}")
        return None

if __name__ == "__main__":
    # 測試範例：以台北車站為中心抓取周邊 1km 數據
    test_lat, test_lng = 25.0478, 121.5170
    fetch_osm_data(test_lat, test_lng, radius=1000)
