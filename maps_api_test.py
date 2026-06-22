import requests
import time
import json

# 總工程師測試專用：Google Maps API 延時觀測器
def test_maps_latency(api_key, origin_lat, origin_lng, destination):
    url = f"https://maps.googleapis.com/maps/api/distancematrix/json"
    params = {
        "origins": f"{origin_lat},{origin_lng}",
        "destinations": destination,
        "departure_time": "now",
        "traffic_model": "best_guess",
        "key": api_key
    }

    start_time = time.time()
    try:
        response = requests.get(url, params=params)
        latency = (time.time() - start_time) * 1000 # 轉換為毫秒
        data = response.json()

        if data['status'] == 'OK':
            element = data['rows'][0]['elements'][0]
            # 優先抓取即時路況時間 (duration_in_traffic)
            duration = element.get('duration_in_traffic', element.get('duration'))['value']
            minutes = duration // 60
            # 執行 5 的倍數無條件進位
            final_eta = ((minutes + 4) // 5) * 5

            print(f"--- API 請求成功 ---")
            print(f"實質耗時: {latency:.2f} ms")
            print(f"路況預估: {minutes} 分鐘")
            print(f"進位結果: {final_eta} (這是將傳給執行層的數字)")
            return final_eta
        else:
            print(f"API 報錯: {data['status']}")
    except Exception as e:
        print(f"請求失敗: {e}")

# 使用範例 (請替換為您的 API Key)
# test_maps_latency("YOUR_KEY", 25.176, 121.442, "淡水區中正東路二段28號")
