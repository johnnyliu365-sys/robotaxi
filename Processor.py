import requests
import time
from datetime import datetime

# === 配置區 ===
MACHINE_A_IP = "192.168.0.146"  # A 機的 VPN/區域網路 IP
MACHINE_A_URL = f"http://{MACHINE_A_IP}:5000/get_history"
AUTH_CODE = "TEST999"           # 您的測試授權碼
FETCH_INTERVAL = 5              # 每 5 秒拉取一次資料
# =============

def run_model(data_list):
    """
    運算模型佔位符
    這裡可以接入您的路徑預測、行為分析或車隊排程模型
    """
    if not data_list:
        return

    print(f"[{datetime.now()}] 正在運算 {len(data_list)} 筆來自 {AUTH_CODE} 的座標...")

    # 範例：列印最新的一筆座標
    latest = data_list[0]
    print(f"   -> 最新位置: Lat {latest['lat']}, Lng {latest['lng']} | 狀態: {latest['state']}")

    # --- 在此加入您的模型代碼 ---
    # model.predict(data_list)
    # -----------------------

def start_processing():
    last_processed_id = 0

    print(f"[{datetime.now()}] B 機運算端啟動，連線至 A 機: {MACHINE_A_IP}")

    while True:
        try:
            # 向 A 機請求資料
            # 我們可以利用 limit 獲取最近的數據，或者未來加入 since_id 邏輯
            params = {
                "auth_code": AUTH_CODE,
                "limit": 50
            }
            response = requests.get(MACHINE_A_URL, params=params, timeout=5)

            if response.status_code == 200:
                data = response.json()
                if data:
                    # 檢查是否有新數據（簡單判斷 ID）
                    if data[0]['id'] != last_processed_id:
                        run_model(data)
                        last_processed_id = data[0]['id']
                    else:
                        # print("暫無新數據...")
                        pass
            else:
                print(f"錯誤: 無法從 A 機獲取資料 (Status: {response.status_code})")

        except Exception as e:
            print(f"連線異常: {e}")

        time.sleep(FETCH_INTERVAL)

if __name__ == "__main__":
    start_processing()
