import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


PREFERRED_COLUMNS = [
    "address",
    "lat",
    "lng",
    "source",
    "type",
    "updated_at",
    "last_used_at",
    "hit_count",
    "confidence",
]


def table_columns(conn, table):
    return [row[1] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()]


def ensure_cache_table(conn):
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS address_cache (
            address TEXT PRIMARY KEY,
            lat REAL,
            lng REAL,
            source TEXT,
            type TEXT
        )
        """
    )
    cols = set(table_columns(conn, "address_cache"))
    for name, decl in {
        "source": "TEXT",
        "type": "TEXT",
    }.items():
        if name not in cols:
            conn.execute(f"ALTER TABLE address_cache ADD COLUMN {name} {decl}")
    conn.commit()


def export_cache(db_path, out_path, limit=None):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    cols = table_columns(conn, "address_cache")
    if "address" not in cols:
        raise SystemExit("address_cache table has no address column")

    export_cols = [c for c in PREFERRED_COLUMNS if c in cols]
    if "address" not in export_cols:
        export_cols.insert(0, "address")

    sql = f"SELECT {', '.join(export_cols)} FROM address_cache WHERE address IS NOT NULL AND address != ''"
    params = []
    if limit and limit > 0:
        sql += " LIMIT ?"
        params.append(limit)

    rows = [dict(row) for row in conn.execute(sql, params).fetchall()]
    payload = {
        "schema": "robotaxi_address_cache_export_v1",
        "exported_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_db": str(Path(db_path).resolve()),
        "columns": export_cols,
        "row_count": len(rows),
        "rows": rows,
    }
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": "exported", "rows": len(rows), "out": str(out)}, ensure_ascii=False, indent=2))


def import_cache(db_path, in_path):
    data = json.loads(Path(in_path).read_text(encoding="utf-8"))
    rows = data.get("rows") or []
    conn = sqlite3.connect(db_path)
    ensure_cache_table(conn)
    cols = set(table_columns(conn, "address_cache"))
    import_cols = [c for c in PREFERRED_COLUMNS if c in cols]
    if "address" not in import_cols:
        raise SystemExit("address_cache table has no address column")

    inserted = 0
    skipped = 0
    for row in rows:
        address = str(row.get("address") or "").strip()
        if not address:
            skipped += 1
            continue
        values = {c: row.get(c) for c in import_cols}
        values["address"] = address
        columns = list(values.keys())
        placeholders = ", ".join(["?"] * len(columns))
        update_clause = ", ".join([f"{c}=excluded.{c}" for c in columns if c != "address"])
        sql = (
            f"INSERT INTO address_cache ({', '.join(columns)}) VALUES ({placeholders}) "
            f"ON CONFLICT(address) DO UPDATE SET {update_clause}"
        )
        conn.execute(sql, [values[c] for c in columns])
        inserted += 1
    conn.commit()
    print(json.dumps({"status": "imported", "rows": inserted, "skipped": skipped}, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description="Export/import Robotaxi address_cache")
    sub = parser.add_subparsers(dest="command", required=True)

    exp = sub.add_parser("export")
    exp.add_argument("--db", default="robotaxi_monitor.db")
    exp.add_argument("--out", required=True)
    exp.add_argument("--limit", type=int, default=0)

    imp = sub.add_parser("import")
    imp.add_argument("--db", default="robotaxi_monitor.db")
    imp.add_argument("--in-json", required=True)

    args = parser.parse_args()
    if args.command == "export":
        export_cache(args.db, args.out, args.limit)
    elif args.command == "import":
        import_cache(args.db, args.in_json)


if __name__ == "__main__":
    main()
