import sqlite3
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

DB = "robotaxi_monitor.db"
AUTH = "TEST999"
SQLITE_SINCE = "2026-06-21 16:00:00"
SQLITE_UNTIL = "2026-06-22 16:00:00"
MS_SINCE = 1782057600000
MS_UNTIL = 1782144000000


def rows(conn, sql, params=()):
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def show(title, data):
    print(f"\n## {title}")
    if not data:
        print("(none)")
        return
    for item in data:
        print(item)


def main():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row

    show("clock max", [{
        "system_logs_max": conn.execute("SELECT MAX(timestamp) FROM system_logs").fetchone()[0],
        "runtime_events_max": conn.execute("SELECT MAX(received_at_ms) FROM runtime_events").fetchone()[0],
        "orders_max": conn.execute("SELECT MAX(timestamp) FROM captured_orders").fetchone()[0],
        "location_max": conn.execute("SELECT MAX(timestamp) FROM location_logs").fetchone()[0],
    }])

    show("token", rows(conn, """
        SELECT auth_code, role, is_active, can_upload, automation_enabled, observe_only, expires_at
        FROM client_tokens
        WHERE auth_code = ?
    """, (AUTH,)))

    show("device latest", rows(conn, """
        SELECT auth_code, device_uid, app_version, app_version_code, app_build_type, last_seen, last_ip, is_active
        FROM client_devices
        WHERE auth_code = ?
        ORDER BY last_seen DESC
        LIMIT 5
    """, (AUTH,)))

    show("system tag counts today", rows(conn, """
        SELECT tag, COUNT(*) AS count
        FROM system_logs
        WHERE auth_code = ? AND timestamp >= ? AND timestamp < ?
        GROUP BY tag
        ORDER BY count DESC
        LIMIT 80
    """, (AUTH, SQLITE_SINCE, SQLITE_UNTIL)))

    show("runtime event tag counts today", rows(conn, """
        SELECT tag, COUNT(*) AS count
        FROM runtime_events
        WHERE tenant_id = ? AND received_at_ms >= ? AND received_at_ms < ?
        GROUP BY tag
        ORDER BY count DESC
        LIMIT 80
    """, (AUTH, MS_SINCE, MS_UNTIL)))

    show("captured orders latest today", rows(conn, """
        SELECT id, timestamp, road_name, dest_name, status, distance, lat, lng, dest_lat, dest_lng
        FROM captured_orders
        WHERE auth_code = ? AND timestamp >= ? AND timestamp < ?
        ORDER BY timestamp DESC
        LIMIT 20
    """, (AUTH, SQLITE_SINCE, SQLITE_UNTIL)))

    show("runtime audits dispatch/claim today", rows(conn, """
        SELECT reason, COUNT(*) AS count
        FROM runtime_audit_entries
        WHERE timestamp_ms >= ? AND timestamp_ms < ?
          AND (reason LIKE 'dispatch_%' OR reason LIKE 'runtime_claim_%')
        GROUP BY reason
        ORDER BY count DESC
    """, (MS_SINCE, MS_UNTIL)))

    show("latest key system logs", rows(conn, """
        SELECT id, timestamp, tag, message
        FROM system_logs
        WHERE auth_code = ?
          AND tag IN ('CLAIM_REPLY_EVIDENCE','DISPATCH_MENTION_EVIDENCE','SHADOW_EVIDENCE','ATTEMPT_RECORD','NOTIF_DROPPED')
        ORDER BY id DESC
        LIMIT 30
    """, (AUTH,)))

    show("latest key runtime events", rows(conn, """
        SELECT tenant_id, tag, group_name, sender_display_name, raw_text, received_at_ms, created_at
        FROM runtime_events
        WHERE tenant_id = ?
          AND received_at_ms >= ? AND received_at_ms < ?
          AND tag IN ('CLAIM_REPLY_EVIDENCE','DISPATCH_MENTION_EVIDENCE','SHADOW_EVIDENCE','ATTEMPT_RECORD','NOTIF_DROPPED')
        ORDER BY received_at_ms DESC
        LIMIT 30
    """, (AUTH, MS_SINCE, MS_UNTIL)))

    conn.close()


if __name__ == "__main__":
    main()
