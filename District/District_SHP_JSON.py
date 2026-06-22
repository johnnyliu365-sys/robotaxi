import geopandas as gpd
import json
import os
from shapely.ops import transform

def convert_nlsc_shp(shp_path, output_geojson="taiwan_districts.geojson", simplify_factor=0.0001, precision=6):
    """
    shp_path: .shp 檔案路徑
    simplify_factor: 簡化係數 (0.0001 約可減少 80% 體積)
    precision: 小數點位數限制 (預設 6 位，約 0.1 米精度)
    """
    if not os.path.exists(shp_path):
        print(f"❌ 找不到檔案: {shp_path}")
        return

    print(f"--- 1. 讀取 {shp_path} ---")
    try:
        gdf = gpd.read_file(shp_path, encoding='utf-8')
    except:
        gdf = gpd.read_file(shp_path, encoding='cp950')
    
    # 修正警告：明確包含 'object' 與 'string'
    char_cols = gdf.select_dtypes(include=['object', 'string']).columns
    for col in char_cols:
        gdf[col] = gdf[col].astype(str).str.strip()

    print("--- 2. 座標轉換 (TWD97 -> WGS84) ---")
    if gdf.crs != "EPSG:4326":
        gdf = gdf.to_crs(epsg=4326)

    print(f"--- 3. 處理效能問題 (簡化 + 限制小數點 {precision} 位) ---")
    # 步驟 A: 簡化幾何結構
    gdf['geometry'] = gdf['geometry'].simplify(simplify_factor, preserve_topology=True)
    
    # 步驟 B: 強制限制小數點位數 (優化 A/B 機傳輸速度)
    def round_coords(geom):
        return transform(lambda x, y, z=None: (round(x, precision), round(y, precision)), geom)
    
    gdf['geometry'] = gdf['geometry'].apply(round_coords)

    print("--- 4. 建立 Reciever.py 兼容欄位 ---")
    if 'COUNTYNAME' in gdf.columns and 'TOWNNAME' in gdf.columns:
        gdf['name'] = gdf['COUNTYNAME'] + gdf['TOWNNAME']
    
    target_cols = [
        'name', 'COUNTYNAME', 'TOWNNAME', 'TOWNCODE', 
        'COUNTYCODE', 'COUNTYID', 'geometry'
    ]
    existing_cols = [c for c in target_cols if c in gdf.columns]
    gdf = gdf[existing_cols]

    print(f"--- 5. 匯出 GeoJSON (路徑: {output_geojson}) ---")
    # 匯出時確保編碼與驅動程式正確
    gdf.to_file(output_geojson, driver='GeoJSON', encoding='utf-8')
    
    file_size = os.path.getsize(output_geojson) / (1024 * 1024)
    print(f"✅ 轉換完成！")
    print(f"📊 最終檔案大小: {file_size:.2f} MB")
    print(f"📍 包含行政區數量: {len(gdf)}")

if __name__ == "__main__":
    TARGET_SHP = "TOWN_MOI_1140318.shp" 
    
    if os.path.exists(TARGET_SHP):
        FILE_PATH = TARGET_SHP
        OUTPUT_PATH = "../taiwan_districts.geojson"
    else:
        FILE_PATH = os.path.join("District", TARGET_SHP)
        OUTPUT_PATH = "taiwan_districts.geojson"
        
    convert_nlsc_shp(FILE_PATH, output_geojson=OUTPUT_PATH)
