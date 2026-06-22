import sqlite3
import os

DB_NAME = "local_osm_assets.db"

def search_local_osm(keyword):
    if not os.path.exists(DB_NAME):
        print(f"❌ 錯誤：找不到資料庫檔案 {DB_NAME}。請先執行 osm_full_sync.py")
        return

    conn = sqlite3.connect(DB_NAME)
    # 模糊搜尋名稱包含關鍵字的資料
    query = "SELECT name, type, lat, lng, tags FROM osm_data WHERE name LIKE ? LIMIT 20"
    try:
        results = conn.execute(query, (f"%{keyword}%",)).fetchall()
        conn.close()

        if not results:
            print(f"🧐 本地庫中找不到包含 '{keyword}' 的資料。")
        else:
            print(f"\n--- 找到 {len(results)} 筆相符資料 (顯示前 20 筆) ---")
            for r in results:
                print(f"📍 名稱: {r[0]:<20} | 類型: {r[1]:<15} | 座標: {r[2]}, {r[3]}")
    except Exception as e:
        print(f"❌ 查詢出錯: {e}")

if __name__ == "__main__":
    print("=== Robotaxi 本地地理資料庫查詢工具 ===")
    while True:
        kw = input("\n請輸入想搜尋的路名、地標或校名 (輸入 'q' 退出): ")
        if kw.lower() == 'q':
            break
        search_local_osm(kw)
