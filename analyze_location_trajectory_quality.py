from __future__ import annotations

import argparse
import json
import math
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


def parse_ts(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius_km = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lng = math.radians(lng2 - lng1)
    r_lat1 = math.radians(lat1)
    r_lat2 = math.radians(lat2)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(r_lat1) * math.cos(r_lat2) * math.sin(d_lng / 2) ** 2
    )
    return radius_km * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def is_valid_coord(lat: object, lng: object) -> bool:
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        return False
    return 20.0 <= lat_f <= 26.5 and 118.0 <= lng_f <= 123.5 and not (
        lat_f == 0.0 and lng_f == 0.0
    )


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    idx = int(round((len(ordered) - 1) * pct / 100.0))
    return ordered[max(0, min(idx, len(ordered) - 1))]


def bucket_gap(seconds: float) -> str:
    if seconds <= 5:
        return "<=5s"
    if seconds <= 15:
        return "5-15s"
    if seconds <= 30:
        return "15-30s"
    if seconds <= 60:
        return "30-60s"
    if seconds <= 180:
        return "1-3m"
    if seconds <= 600:
        return "3-10m"
    if seconds <= 1800:
        return "10-30m"
    return ">30m"


def analyze(db_path: str, auth_code: str = "", limit: int = 30) -> dict:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    where = "WHERE lat IS NOT NULL AND lng IS NOT NULL"
    params: list[object] = []
    if auth_code:
        where += " AND auth_code = ?"
        params.append(auth_code)

    rows = conn.execute(
        f"""
        SELECT id, auth_code, device_uid, lat, lng, accuracy, state, timestamp,
               acc_x, acc_y, acc_z, gyro_x, gyro_y, gyro_z, yaw, gyro_mag
        FROM location_logs
        {where}
        ORDER BY auth_code, device_uid, timestamp, id
        """,
        params,
    ).fetchall()

    total_rows = len(rows)
    invalid_rows = [r for r in rows if not is_valid_coord(r["lat"], r["lng"])]
    valid_rows = [r for r in rows if is_valid_coord(r["lat"], r["lng"])]
    by_device: dict[tuple[str, str], list[sqlite3.Row]] = defaultdict(list)
    for row in valid_rows:
        by_device[(str(row["auth_code"] or ""), str(row["device_uid"] or ""))].append(row)

    intervals: list[float] = []
    distances: list[float] = []
    speeds_kmh: list[float] = []
    accuracy_values: list[float] = []
    gap_buckets: Counter[str] = Counter()
    state_counts: Counter[str] = Counter()
    duplicate_coord_count = 0
    zero_motion_intervals = 0
    time_backwards = 0
    long_gaps: list[dict] = []
    jump_samples: list[dict] = []
    impossible_samples: list[dict] = []
    suspect_stop_samples: list[dict] = []

    for row in valid_rows:
        state_counts[str(row["state"] or "")] += 1
        try:
            accuracy_values.append(float(row["accuracy"] or 0))
        except (TypeError, ValueError):
            pass

    for (auth, device), group_rows in by_device.items():
        prev = None
        for row in group_rows:
            if prev is None:
                prev = row
                continue
            t1 = parse_ts(str(prev["timestamp"]))
            t2 = parse_ts(str(row["timestamp"]))
            dt = (t2 - t1).total_seconds()
            if dt <= 0:
                time_backwards += 1
                prev = row
                continue
            dist = haversine_km(float(prev["lat"]), float(prev["lng"]), float(row["lat"]), float(row["lng"]))
            speed = dist / (dt / 3600.0)
            intervals.append(dt)
            distances.append(dist)
            speeds_kmh.append(speed)
            gap_buckets[bucket_gap(dt)] += 1
            same_coord = (
                abs(float(prev["lat"]) - float(row["lat"])) < 0.000001
                and abs(float(prev["lng"]) - float(row["lng"])) < 0.000001
            )
            if same_coord:
                duplicate_coord_count += 1
            if dist < 0.005:
                zero_motion_intervals += 1
            if dt > 180 and len(long_gaps) < limit:
                long_gaps.append(
                    {
                        "auth_code": auth,
                        "device_uid": device,
                        "from_id": prev["id"],
                        "to_id": row["id"],
                        "from_ts": prev["timestamp"],
                        "to_ts": row["timestamp"],
                        "gap_sec": round(dt, 1),
                        "distance_km": round(dist, 3),
                        "speed_kmh": round(speed, 1),
                    }
                )
            if speed > 160 and dist > 0.3 and len(impossible_samples) < limit:
                impossible_samples.append(
                    {
                        "auth_code": auth,
                        "device_uid": device,
                        "from_id": prev["id"],
                        "to_id": row["id"],
                        "from_ts": prev["timestamp"],
                        "to_ts": row["timestamp"],
                        "gap_sec": round(dt, 1),
                        "distance_km": round(dist, 3),
                        "speed_kmh": round(speed, 1),
                        "from": [float(prev["lat"]), float(prev["lng"])],
                        "to": [float(row["lat"]), float(row["lng"])],
                        "from_accuracy": prev["accuracy"],
                        "to_accuracy": row["accuracy"],
                    }
                )
            if speed > 100 and dist > 0.2 and len(jump_samples) < limit:
                jump_samples.append(
                    {
                        "auth_code": auth,
                        "device_uid": device,
                        "from_id": prev["id"],
                        "to_id": row["id"],
                        "from_ts": prev["timestamp"],
                        "to_ts": row["timestamp"],
                        "gap_sec": round(dt, 1),
                        "distance_km": round(dist, 3),
                        "speed_kmh": round(speed, 1),
                        "from": [float(prev["lat"]), float(prev["lng"])],
                        "to": [float(row["lat"]), float(row["lng"])],
                    }
                )
            if dt <= 30 and dist < 0.005 and len(suspect_stop_samples) < limit:
                suspect_stop_samples.append(
                    {
                        "auth_code": auth,
                        "device_uid": device,
                        "from_id": prev["id"],
                        "to_id": row["id"],
                        "from_ts": prev["timestamp"],
                        "to_ts": row["timestamp"],
                        "gap_sec": round(dt, 1),
                        "distance_m": round(dist * 1000, 1),
                    }
                )
            prev = row

    def count_speed(threshold: float) -> int:
        return sum(1 for value in speeds_kmh if value > threshold)

    report = {
        "db": str(Path(db_path).resolve()),
        "auth_code_filter": auth_code,
        "total_location_rows": total_rows,
        "valid_coord_rows": len(valid_rows),
        "invalid_coord_rows": len(invalid_rows),
        "device_count": len(by_device),
        "device_counts": [
            {"auth_code": auth, "device_uid": device, "count": len(device_rows)}
            for (auth, device), device_rows in sorted(
                by_device.items(), key=lambda item: len(item[1]), reverse=True
            )
        ],
        "state_counts": dict(state_counts.most_common()),
        "accuracy_m": {
            "p50": percentile(accuracy_values, 50),
            "p90": percentile(accuracy_values, 90),
            "p95": percentile(accuracy_values, 95),
            "max": max(accuracy_values) if accuracy_values else None,
            "over_30m": sum(1 for value in accuracy_values if value > 30),
            "over_50m": sum(1 for value in accuracy_values if value > 50),
        },
        "interval_sec": {
            "count": len(intervals),
            "p50": percentile(intervals, 50),
            "p90": percentile(intervals, 90),
            "p95": percentile(intervals, 95),
            "max": max(intervals) if intervals else None,
            "buckets": dict(gap_buckets),
            "over_180s": sum(1 for value in intervals if value > 180),
            "over_600s": sum(1 for value in intervals if value > 600),
        },
        "speed_kmh": {
            "p50": percentile(speeds_kmh, 50),
            "p90": percentile(speeds_kmh, 90),
            "p95": percentile(speeds_kmh, 95),
            "p99": percentile(speeds_kmh, 99),
            "max": max(speeds_kmh) if speeds_kmh else None,
            "over_80": count_speed(80),
            "over_100": count_speed(100),
            "over_160": count_speed(160),
        },
        "duplicate_coord_intervals": duplicate_coord_count,
        "near_zero_motion_intervals": zero_motion_intervals,
        "time_backwards_intervals": time_backwards,
        "long_gap_samples": long_gaps,
        "jump_samples_over_100_kmh": jump_samples,
        "impossible_samples_over_160_kmh": impossible_samples,
        "near_zero_motion_samples": suspect_stop_samples,
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default="robotaxi_monitor.db")
    parser.add_argument("--auth-code", default="")
    parser.add_argument("--out-json", default="")
    parser.add_argument("--limit", type=int, default=30)
    args = parser.parse_args()

    report = analyze(args.db, args.auth_code, args.limit)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.out_json:
        target = Path(args.out_json)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
