from __future__ import annotations

import argparse
import json
import math
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any


TAIWAN_LAT_MIN = 20.0
TAIWAN_LAT_MAX = 26.5
TAIWAN_LNG_MIN = 118.0
TAIWAN_LNG_MAX = 123.5

MAX_ACCURACY_M = 50.0
IMPOSSIBLE_SPEED_KMH = 160.0
REVIEW_SPEED_KMH = 100.0
JUMP_MIN_DISTANCE_M = 50.0
SEGMENT_GAP_SEC = 600.0


def parse_ts(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")


def ts_to_ms(value: str) -> int:
    return int(parse_ts(value).timestamp() * 1000)


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value is None or value == "":
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def safe_int(value: Any, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def is_valid_taiwan_coord(lat: Any, lng: Any) -> bool:
    lat_f = safe_float(lat, math.nan)
    lng_f = safe_float(lng, math.nan)
    if math.isnan(lat_f) or math.isnan(lng_f):
        return False
    if lat_f == 0.0 and lng_f == 0.0:
        return False
    return TAIWAN_LAT_MIN <= lat_f <= TAIWAN_LAT_MAX and TAIWAN_LNG_MIN <= lng_f <= TAIWAN_LNG_MAX


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius_m = 6371000.0
    d_lat = math.radians(lat2 - lat1)
    d_lng = math.radians(lng2 - lng1)
    r_lat1 = math.radians(lat1)
    r_lat2 = math.radians(lat2)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(r_lat1) * math.cos(r_lat2) * math.sin(d_lng / 2) ** 2
    )
    return radius_m * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS location_track_cleaned (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            raw_location_id INTEGER UNIQUE,
            auth_code TEXT,
            device_uid TEXT,
            segment_id TEXT,
            sequence_in_segment INTEGER,
            raw_timestamp TEXT,
            timestamp_ms INTEGER,
            timestamp_source TEXT,
            lat REAL,
            lng REAL,
            smoothed_lat REAL,
            smoothed_lng REAL,
            accuracy REAL,
            state TEXT,
            distance_m_from_prev REAL,
            gap_sec_from_prev REAL,
            speed_kmh_from_prev REAL,
            is_kept INTEGER,
            quality_flags TEXT,
            removed_reason TEXT,
            acc_x REAL,
            acc_y REAL,
            acc_z REAL,
            gyro_x REAL,
            gyro_y REAL,
            gyro_z REAL,
            yaw REAL,
            gyro_mag REAL,
            location_speed_mps REAL,
            location_bearing REAL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_clean_location_auth_ms ON location_track_cleaned (auth_code, timestamp_ms)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_clean_location_segment ON location_track_cleaned (segment_id, sequence_in_segment)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_clean_location_kept ON location_track_cleaned (auth_code, is_kept, timestamp_ms)"
    )


def fetch_location_rows(
    conn: sqlite3.Connection,
    auth_code: str = "",
    since: str = "",
    until: str = "",
) -> list[sqlite3.Row]:
    cols = {row[1] for row in conn.execute("PRAGMA table_info(location_logs)").fetchall()}
    optional_cols = [
        "client_ts_ms",
        "server_received_at_ms",
        "location_elapsed_realtime_nanos",
        "location_speed_mps",
        "location_bearing",
        "location_provider",
    ]
    select_optional = [col if col in cols else f"0 AS {col}" for col in optional_cols]
    where = ["lat IS NOT NULL", "lng IS NOT NULL"]
    params: list[Any] = []
    if auth_code:
        where.append("auth_code = ?")
        params.append(auth_code)
    if since:
        where.append("timestamp >= ?")
        params.append(since)
    if until:
        where.append("timestamp < ?")
        params.append(until)
    return conn.execute(
        f"""
        SELECT id, auth_code, device_uid, lat, lng, accuracy, state, timestamp,
               acc_x, acc_y, acc_z, gyro_x, gyro_y, gyro_z, yaw, gyro_mag,
               {", ".join(select_optional)}
        FROM location_logs
        WHERE {" AND ".join(where)}
        ORDER BY auth_code, device_uid, timestamp, id
        """,
        params,
    ).fetchall()


def build_sort_ms(row: sqlite3.Row) -> tuple[int, str]:
    client_ms = safe_int(row["client_ts_ms"], 0)
    if client_ms > 0:
        return client_ms, "client_ts_ms"
    raw_ts = str(row["timestamp"] or "")
    return ts_to_ms(raw_ts), "timestamp_second"


def rebuild_clean_tracks(
    conn: sqlite3.Connection,
    auth_code: str = "",
    since: str = "",
    until: str = "",
    reset: bool = False,
) -> dict[str, Any]:
    ensure_schema(conn)
    rows = fetch_location_rows(conn, auth_code=auth_code, since=since, until=until)
    if reset:
        if auth_code or since or until:
            clauses: list[str] = []
            params: list[Any] = []
            if auth_code:
                clauses.append("auth_code = ?")
                params.append(auth_code)
            if since:
                clauses.append("raw_timestamp >= ?")
                params.append(since)
            if until:
                clauses.append("raw_timestamp < ?")
                params.append(until)
            conn.execute(f"DELETE FROM location_track_cleaned WHERE {' AND '.join(clauses)}", params)
        else:
            conn.execute("DELETE FROM location_track_cleaned")

    by_device: dict[tuple[str, str], list[sqlite3.Row]] = defaultdict(list)
    for row in rows:
        by_device[(str(row["auth_code"] or ""), str(row["device_uid"] or ""))].append(row)

    inserted = 0
    kept = 0
    removed = 0
    flag_counts: Counter[str] = Counter()
    removed_counts: Counter[str] = Counter()
    segment_counts: Counter[str] = Counter()

    for (auth, device), device_rows in by_device.items():
        enriched: list[tuple[int, str, sqlite3.Row]] = [
            (*build_sort_ms(row), row) for row in device_rows
        ]
        enriched.sort(key=lambda item: (item[0], safe_int(item[2]["id"])))

        prev_kept: tuple[int, sqlite3.Row] | None = None
        segment_index = 0
        sequence_in_segment = 0

        for timestamp_ms, timestamp_source, row in enriched:
            flags: list[str] = []
            removed_reason = ""
            is_kept = 1
            distance_m = None
            gap_sec = None
            speed_kmh = None

            lat = safe_float(row["lat"], math.nan)
            lng = safe_float(row["lng"], math.nan)
            accuracy = safe_float(row["accuracy"], 0.0)

            if timestamp_source == "timestamp_second":
                flags.append("TIMESTAMP_SECOND_ONLY")
            if not is_valid_taiwan_coord(lat, lng):
                flags.append("INVALID_COORD")
                is_kept = 0
                removed_reason = "INVALID_COORD"
            if accuracy > MAX_ACCURACY_M:
                flags.append("LOW_ACCURACY")
                is_kept = 0
                removed_reason = removed_reason or "LOW_ACCURACY"

            if prev_kept is None or is_kept == 0:
                if prev_kept is None:
                    flags.append("SEGMENT_START")
            else:
                prev_ms, prev_row = prev_kept
                gap_ms = timestamp_ms - prev_ms
                if gap_ms <= 0 and timestamp_source == "timestamp_second":
                    # 舊資料只有秒級，同一秒多筆無法還原真實毫秒差。
                    # 用 1 秒保守估算速度，並留下旗標，避免製造 1ms 假速度。
                    gap_sec = 1.0
                    flags.append("TIMESTAMP_SECOND_AMBIGUOUS")
                else:
                    gap_sec = gap_ms / 1000.0
                if gap_sec <= 0:
                    flags.append("NON_POSITIVE_DT")
                    is_kept = 0
                    removed_reason = removed_reason or "NON_POSITIVE_DT"
                else:
                    prev_lat = safe_float(prev_row["lat"], math.nan)
                    prev_lng = safe_float(prev_row["lng"], math.nan)
                    distance_m = haversine_m(prev_lat, prev_lng, lat, lng)
                    speed_kmh = distance_m / gap_sec * 3.6
                    if gap_sec > SEGMENT_GAP_SEC:
                        segment_index += 1
                        sequence_in_segment = 0
                        flags.append("GAP_SEGMENT_BREAK")
                    if distance_m < 3.0 and gap_sec < 10:
                        flags.append("NEAR_DUPLICATE_STATIC")
                    if speed_kmh > REVIEW_SPEED_KMH and distance_m > 200.0:
                        flags.append("HIGH_SPEED_REVIEW")
                    if speed_kmh > IMPOSSIBLE_SPEED_KMH and distance_m > JUMP_MIN_DISTANCE_M:
                        flags.append("IMPOSSIBLE_JUMP")
                        is_kept = 0
                        removed_reason = removed_reason or "IMPOSSIBLE_JUMP"

            segment_id = f"{auth}:{device}:seg{segment_index:05d}"
            if is_kept:
                prev_kept = (timestamp_ms, row)
                kept += 1
                sequence = sequence_in_segment
                sequence_in_segment += 1
            else:
                removed += 1
                sequence = -1

            for flag in flags:
                flag_counts[flag] += 1
            if removed_reason:
                removed_counts[removed_reason] += 1
            segment_counts[segment_id] += 1

            conn.execute(
                """
                INSERT OR REPLACE INTO location_track_cleaned (
                    raw_location_id, auth_code, device_uid, segment_id, sequence_in_segment,
                    raw_timestamp, timestamp_ms, timestamp_source,
                    lat, lng, smoothed_lat, smoothed_lng, accuracy, state,
                    distance_m_from_prev, gap_sec_from_prev, speed_kmh_from_prev,
                    is_kept, quality_flags, removed_reason,
                    acc_x, acc_y, acc_z, gyro_x, gyro_y, gyro_z, yaw, gyro_mag,
                    location_speed_mps, location_bearing
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    safe_int(row["id"]),
                    auth,
                    device,
                    segment_id,
                    sequence,
                    row["timestamp"],
                    timestamp_ms,
                    timestamp_source,
                    lat,
                    lng,
                    lat,
                    lng,
                    accuracy,
                    row["state"],
                    distance_m,
                    gap_sec,
                    speed_kmh,
                    is_kept,
                    ",".join(flags),
                    removed_reason,
                    safe_float(row["acc_x"], 0.0),
                    safe_float(row["acc_y"], 0.0),
                    safe_float(row["acc_z"], 0.0),
                    safe_float(row["gyro_x"], 0.0),
                    safe_float(row["gyro_y"], 0.0),
                    safe_float(row["gyro_z"], 0.0),
                    safe_float(row["yaw"], 0.0),
                    safe_float(row["gyro_mag"], 0.0),
                    safe_float(row["location_speed_mps"], 0.0),
                    safe_float(row["location_bearing"], 0.0),
                ),
            )
            inserted += 1

    conn.commit()
    return {
        "source_rows": len(rows),
        "inserted_or_replaced": inserted,
        "kept_rows": kept,
        "removed_rows": removed,
        "device_count": len(by_device),
        "segment_count": len(segment_counts),
        "flag_counts": dict(flag_counts.most_common()),
        "removed_reason_counts": dict(removed_counts.most_common()),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="robotaxi_monitor.db")
    parser.add_argument("--auth-code", default="")
    parser.add_argument("--since", default="")
    parser.add_argument("--until", default="")
    parser.add_argument("--reset", action="store_true")
    parser.add_argument("--out-json", default="")
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    try:
        report = rebuild_clean_tracks(
            conn,
            auth_code=args.auth_code,
            since=args.since,
            until=args.until,
            reset=args.reset,
        )
    finally:
        conn.close()

    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.out_json:
        target = Path(args.out_json)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
