import argparse
import sqlite3


def rows(conn, query, params=()):
    conn.row_factory = sqlite3.Row
    return [dict(row) for row in conn.execute(query, params).fetchall()]


def main():
    parser = argparse.ArgumentParser(
        description="Diagnose why an order/bid/dispatcher mention did not become a runtime assigned/unavailable state."
    )
    parser.add_argument("--db", default="robotaxi_monitor.db")
    parser.add_argument("--since", required=True, help="Local timestamp, e.g. 2026-06-08 21:00:00")
    parser.add_argument("--until", default=None, help="Local timestamp. Optional.")
    parser.add_argument("--keyword", default="", help="Pickup/bid keyword, e.g. 南京")
    parser.add_argument("--limit", type=int, default=80)
    args = parser.parse_args()

    conn = sqlite3.connect(args.db)
    conn.row_factory = sqlite3.Row
    try:
        time_where = "timestamp >= ?"
        params = [args.since]
        if args.until:
            time_where += " AND timestamp <= ?"
            params.append(args.until)

        keyword_where = ""
        if args.keyword:
            keyword_where = " AND message LIKE ?"
            params_with_keyword = params + [f"%{args.keyword}%"]
        else:
            params_with_keyword = params

        print("=== Evidence logs containing keyword ===")
        for row in rows(
            conn,
            f"""
            SELECT id, timestamp, tag, message
            FROM system_logs
            WHERE {time_where}
              AND tag IN (
                'SHADOW_EVIDENCE',
                'CLAIM_REPLY_EVIDENCE',
                'DISPATCH_MENTION_EVIDENCE',
                'NOTIF_DROPPED',
                'NOTIF_SUPPRESSED',
                'COMPETITION_AUDIT'
              )
              {keyword_where}
            ORDER BY id ASC
            LIMIT ?
            """,
            params_with_keyword + [args.limit],
        ):
            print(f"\n[{row['id']}] {row['timestamp']} {row['tag']}")
            print((row["message"] or "")[:1200])

        print("\n=== Recent claim evidence ===")
        for row in rows(
            conn,
            """
            SELECT driver_display_name, reply_text, app_order_id, runtime_order_id,
                   pickup_text, dropoff_text, match_status, status, claim_received_at_ms
            FROM runtime_claim_evidence
            ORDER BY claim_received_at_ms DESC
            LIMIT ?
            """,
            [args.limit],
        ):
            if args.keyword and args.keyword not in " ".join(str(v or "") for v in row.values()):
                continue
            print(row)

        print("\n=== Runtime order states ===")
        order_keyword = f"%{args.keyword}%" if args.keyword else "%"
        for row in rows(
            conn,
            """
            SELECT order_id, group_name, pickup_text, dropoff_text, state,
                   first_seen_at_ms, last_updated_at_ms, source_event_ids_json
            FROM runtime_order_states
            WHERE pickup_text LIKE ? OR dropoff_text LIKE ?
            ORDER BY last_updated_at_ms DESC
            LIMIT ?
            """,
            [order_keyword, order_keyword, args.limit],
        ):
            print(row)

        print("\n=== Runtime audit entries ===")
        for row in rows(
            conn,
            """
            SELECT a.id, a.source_event_id, a.order_id, a.previous_state,
                   a.next_state, a.reason, a.confidence, a.timestamp_ms
            FROM runtime_audit_entries a
            LEFT JOIN runtime_order_states s ON s.order_id = a.order_id
            WHERE (? = '' OR s.pickup_text LIKE ? OR s.dropoff_text LIKE ? OR a.reason LIKE ?)
            ORDER BY a.id DESC
            LIMIT ?
            """,
            [args.keyword, order_keyword, order_keyword, order_keyword, args.limit],
        ):
            print(row)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
