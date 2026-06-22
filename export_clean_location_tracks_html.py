from __future__ import annotations

import argparse
import html
import json
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any


def table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def fetch_rows(
    conn: sqlite3.Connection,
    table: str,
    auth_code: str = "",
    since: str = "",
    until: str = "",
    kept_only: bool = False,
) -> list[sqlite3.Row]:
    params: list[Any] = []
    if table == "location_track_cleaned":
        where = ["1=1"]
        time_col = "raw_timestamp"
        if kept_only:
            where.append("is_kept = 1")
        select_sql = """
            SELECT raw_location_id AS id, auth_code, device_uid,
                   smoothed_lat AS lat, smoothed_lng AS lng,
                   raw_timestamp AS timestamp,
                   timestamp_ms,
                   accuracy, state, yaw,
                   speed_kmh_from_prev AS speed,
                   distance_m_from_prev,
                   gap_sec_from_prev,
                   quality_flags,
                   removed_reason,
                   is_kept,
                   segment_id,
                   sequence_in_segment
            FROM location_track_cleaned
        """
        order_sql = "ORDER BY auth_code, device_uid, timestamp_ms, raw_location_id"
    else:
        where = ["lat IS NOT NULL", "lng IS NOT NULL"]
        time_col = "timestamp"
        select_sql = """
            SELECT id, auth_code, device_uid, lat, lng, timestamp,
                   0 AS timestamp_ms,
                   accuracy, state, yaw,
                   0 AS speed,
                   0 AS distance_m_from_prev,
                   0 AS gap_sec_from_prev,
                   '' AS quality_flags,
                   '' AS removed_reason,
                   1 AS is_kept,
                   '' AS segment_id,
                   0 AS sequence_in_segment
            FROM location_logs
        """
        order_sql = "ORDER BY auth_code, device_uid, timestamp, id"

    if auth_code:
        where.append("auth_code = ?")
        params.append(auth_code)
    if since:
        where.append(f"{time_col} >= ?")
        params.append(since)
    if until:
        where.append(f"{time_col} < ?")
        params.append(until)

    return conn.execute(
        f"{select_sql} WHERE {' AND '.join(where)} {order_sql}",
        params,
    ).fetchall()


def normalize_point(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "auth_code": row["auth_code"] or "",
        "device_uid": row["device_uid"] or "",
        "lat": row["lat"],
        "lng": row["lng"],
        "time": row["timestamp"] or "",
        "timestamp_ms": row["timestamp_ms"] or 0,
        "accuracy": row["accuracy"] or 0,
        "state": row["state"] or "",
        "yaw": row["yaw"] or 0,
        "speed": round(row["speed"] or 0, 1),
        "distance_m": round(row["distance_m_from_prev"] or 0, 1),
        "gap_sec": round(row["gap_sec_from_prev"] or 0, 1),
        "quality_flags": row["quality_flags"] or "",
        "removed_reason": row["removed_reason"] or "",
        "is_kept": int(row["is_kept"] or 0),
        "segment_id": row["segment_id"] or "",
        "sequence_in_segment": row["sequence_in_segment"] or 0,
    }


def build_payload(
    conn: sqlite3.Connection,
    auth_code: str = "",
    since: str = "",
    until: str = "",
    include_raw: bool = True,
) -> dict[str, Any]:
    if not table_exists(conn, "location_track_cleaned"):
        raise RuntimeError("location_track_cleaned table not found. Run rebuild_clean_location_tracks.py first.")

    cleaned_rows = fetch_rows(
        conn,
        "location_track_cleaned",
        auth_code=auth_code,
        since=since,
        until=until,
        kept_only=True,
    )
    removed_rows = fetch_rows(
        conn,
        "location_track_cleaned",
        auth_code=auth_code,
        since=since,
        until=until,
        kept_only=False,
    )
    removed_points = [normalize_point(row) for row in removed_rows if int(row["is_kept"] or 0) == 0]

    raw_points: list[dict[str, Any]] = []
    if include_raw and table_exists(conn, "location_logs"):
        raw_points = [
            normalize_point(row)
            for row in fetch_rows(conn, "location_logs", auth_code=auth_code, since=since, until=until)
        ]

    trajectories: dict[str, list[dict[str, Any]]] = defaultdict(list)
    segment_counts: Counter[str] = Counter()
    flag_counts: Counter[str] = Counter()
    for row in cleaned_rows:
        point = normalize_point(row)
        key = point["auth_code"] or "UNKNOWN"
        trajectories[key].append(point)
        if point["segment_id"]:
            segment_counts[point["segment_id"]] += 1
        for flag in point["quality_flags"].split(","):
            if flag:
                flag_counts[flag] += 1

    removed_reason_counts = Counter(point["removed_reason"] for point in removed_points if point["removed_reason"])

    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "auth_code": auth_code,
        "since": since,
        "until": until,
        "trajectories": dict(trajectories),
        "raw_points": raw_points,
        "removed_points": removed_points,
        "stats": {
            "cleaned_kept_points": sum(len(points) for points in trajectories.values()),
            "raw_points": len(raw_points),
            "removed_points": len(removed_points),
            "segment_count": len(segment_counts),
            "flag_counts": dict(flag_counts.most_common()),
            "removed_reason_counts": dict(removed_reason_counts.most_common()),
        },
    }


def render_html(payload: dict[str, Any]) -> str:
    payload_json = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    title = "Robotaxi Clean Trajectory"
    return f"""<!doctype html>
<html lang="zh-Hant">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css">
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
  <style>
    html, body, #map {{ height: 100%; margin: 0; background: #0b0f14; color: #f4f7fb; font-family: Arial, "Microsoft JhengHei", sans-serif; }}
    #panel {{ position: absolute; z-index: 1000; top: 14px; left: 14px; width: 330px; max-height: calc(100vh - 28px); overflow: auto;
      background: rgba(10, 14, 20, .91); border: 1px solid rgba(255, 204, 0, .45); border-radius: 10px; padding: 14px; box-shadow: 0 8px 28px rgba(0,0,0,.45); }}
    h1 {{ font-size: 17px; margin: 0 0 10px; color: #ffd21f; }}
    .stat {{ font-size: 12px; line-height: 1.55; color: #d8dee8; }}
    .controls {{ display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-top: 10px; }}
    label {{ font-size: 12px; color: #d8dee8; }}
    button {{ background: #17202b; color: #ffd21f; border: 1px solid rgba(255, 204, 0, .6); border-radius: 6px; padding: 7px; cursor: pointer; }}
    button:hover {{ background: #263241; }}
    .legend {{ margin-top: 12px; font-size: 11px; color: #aeb8c7; }}
    .swatch {{ display: inline-block; width: 22px; height: 3px; margin-right: 6px; vertical-align: middle; }}
    .mono {{ font-family: Consolas, monospace; }}
  </style>
</head>
<body>
  <div id="map"></div>
  <div id="panel">
    <h1>Robotaxi 修復軌跡</h1>
    <div id="stats" class="stat"></div>
    <div class="controls">
      <label><input id="toggleRaw" type="checkbox"> 原始軌跡</label>
      <label><input id="toggleRemoved" type="checkbox" checked> 移除跳點</label>
      <label><input id="toggleMarkers" type="checkbox" checked> 起終點</label>
      <button onclick="fitAll()">縮放到全部</button>
    </div>
    <div class="legend">
      <div><span class="swatch" style="background:#00d084"></span>低速/正常</div>
      <div><span class="swatch" style="background:#ffd21f"></span>中高速</div>
      <div><span class="swatch" style="background:#ff4d4d"></span>高速 review</div>
      <div><span class="swatch" style="background:#888"></span>raw overlay</div>
    </div>
  </div>
  <script>
    const payload = {payload_json};
    const map = L.map('map', {{ zoomControl: true }}).setView([25.0478, 121.5170], 12);
    L.tileLayer('https://{{s}}.basemaps.cartocdn.com/dark_all/{{z}}/{{x}}/{{y}}{{r}}.png', {{
      maxZoom: 20,
      attribution: '&copy; OpenStreetMap & Carto'
    }}).addTo(map);

    const cleanLayer = L.layerGroup().addTo(map);
    const rawLayer = L.layerGroup();
    const removedLayer = L.layerGroup().addTo(map);
    const markerLayer = L.layerGroup().addTo(map);
    const allBounds = [];

    function colorForSpeed(speed) {{
      if (speed >= 100) return '#ff4d4d';
      if (speed >= 50) return '#ffd21f';
      return '#00d084';
    }}

    function popup(point) {{
      return `<div class="mono">
        id=${{point.id}}<br>
        time=${{point.time}}<br>
        speed=${{point.speed}} km/h<br>
        acc=${{point.accuracy}} m<br>
        state=${{point.state || '-'}}<br>
        flags=${{point.quality_flags || '-'}}
      </div>`;
    }}

    function drawClean() {{
      cleanLayer.clearLayers();
      markerLayer.clearLayers();
      Object.entries(payload.trajectories).forEach(([code, points]) => {{
        for (let i = 1; i < points.length; i++) {{
          const a = points[i - 1], b = points[i];
          const line = L.polyline([[a.lat, a.lng], [b.lat, b.lng]], {{
            color: colorForSpeed(b.speed || 0),
            weight: 3,
            opacity: 0.78
          }}).bindPopup(popup(b));
          line.addTo(cleanLayer);
          allBounds.push([a.lat, a.lng], [b.lat, b.lng]);
        }}
        if (points.length && document.getElementById('toggleMarkers').checked) {{
          const first = points[0], last = points[points.length - 1];
          L.circleMarker([first.lat, first.lng], {{ radius: 6, color: '#00d084', fillColor: '#00d084', fillOpacity: .9 }})
            .bindTooltip(`${{code}} start`).addTo(markerLayer);
          L.circleMarker([last.lat, last.lng], {{ radius: 7, color: '#ffffff', fillColor: '#2f8cff', fillOpacity: .95 }})
            .bindTooltip(`${{code}} latest<br>${{last.time}}`).addTo(markerLayer);
        }}
      }});
    }}

    function drawRaw() {{
      rawLayer.clearLayers();
      const byCode = {{}};
      payload.raw_points.forEach(p => {{
        if (!byCode[p.auth_code]) byCode[p.auth_code] = [];
        byCode[p.auth_code].push(p);
      }});
      Object.values(byCode).forEach(points => {{
        if (points.length > 1) {{
          L.polyline(points.map(p => [p.lat, p.lng]), {{
            color: '#9aa0a6',
            weight: 1,
            opacity: .32,
            dashArray: '3,7'
          }}).addTo(rawLayer);
        }}
      }});
    }}

    function drawRemoved() {{
      removedLayer.clearLayers();
      payload.removed_points.forEach(p => {{
        L.circleMarker([p.lat, p.lng], {{
          radius: 4,
          color: '#ff4d4d',
          fillColor: '#ff4d4d',
          fillOpacity: .85
        }}).bindPopup(popup(p) + `<br>removed=${{p.removed_reason}}`).addTo(removedLayer);
      }});
    }}

    function updateLayers() {{
      if (document.getElementById('toggleRaw').checked) {{
        if (!map.hasLayer(rawLayer)) rawLayer.addTo(map);
      }} else if (map.hasLayer(rawLayer)) {{
        map.removeLayer(rawLayer);
      }}
      if (document.getElementById('toggleRemoved').checked) {{
        if (!map.hasLayer(removedLayer)) removedLayer.addTo(map);
      }} else if (map.hasLayer(removedLayer)) {{
        map.removeLayer(removedLayer);
      }}
      drawClean();
    }}

    function fitAll() {{
      if (allBounds.length) map.fitBounds(allBounds, {{ padding: [30, 30] }});
    }}

    document.getElementById('toggleRaw').addEventListener('change', updateLayers);
    document.getElementById('toggleRemoved').addEventListener('change', updateLayers);
    document.getElementById('toggleMarkers').addEventListener('change', updateLayers);

    document.getElementById('stats').innerHTML = `
      產生時間：${{payload.generated_at}}<br>
      Token：${{payload.auth_code || 'ALL'}}<br>
      區間：${{payload.since || '全部'}} ~ ${{payload.until || '現在'}}<br>
      cleaned kept：${{payload.stats.cleaned_kept_points}}<br>
      raw points：${{payload.stats.raw_points}}<br>
      removed jumps：${{payload.stats.removed_points}}<br>
      segments：${{payload.stats.segment_count}}<br>
      flags：<span class="mono">${{JSON.stringify(payload.stats.flag_counts)}}</span>
    `;

    drawRaw();
    drawRemoved();
    updateLayers();
    fitAll();
  </script>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="robotaxi_monitor.db")
    parser.add_argument("--auth-code", default="")
    parser.add_argument("--since", default="")
    parser.add_argument("--until", default="")
    parser.add_argument("--out-html", default="")
    parser.add_argument("--no-raw", action="store_true")
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    try:
        payload = build_payload(
            conn,
            auth_code=args.auth_code,
            since=args.since,
            until=args.until,
            include_raw=not args.no_raw,
        )
    finally:
        conn.close()

    html_text = render_html(payload)
    out_html = args.out_html
    if not out_html:
        suffix = args.auth_code or "all"
        out_html = f"runtime_exports/clean_location_tracks_{suffix}.html"
    target = Path(out_html)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html_text, encoding="utf-8")
    print(json.dumps({"status": "success", "out_html": str(target), "stats": payload["stats"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
