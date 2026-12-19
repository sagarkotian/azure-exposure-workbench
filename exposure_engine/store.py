"""Append-only SQLite store for importer-owned files."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

APP_ID = 0x415A4531
TABLES = ("assets", "entries", "attachments", "assignments", "coverage", "networks")


def encode(record):
    return json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False)


def manifest(snapshot):
    result = {k: v for k, v in snapshot.items() if k != "tenants"}
    result["tenants"] = {}
    for tenant, data in snapshot["tenants"].items():
        info = {k: v for k, v in data.items() if k not in TABLES or k == "coverage"}
        info["counts"] = {table: len(data[table]) for table in TABLES}
        result["tenants"][tenant] = info
    return result


def initialize(conn):
    app = conn.execute("PRAGMA application_id").fetchone()[0]
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if app == APP_ID and version == 2:
        return
    if app or version or conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
        raise ValueError("Use an empty database or a supported evidence store")
    conn.execute(f"PRAGMA application_id={APP_ID}")
    conn.execute("PRAGMA user_version=2")
    conn.execute("CREATE TABLE snapshots (id TEXT PRIMARY KEY, manifest TEXT NOT NULL)")
    for table in TABLES:
        conn.execute(f"""CREATE TABLE {table} (
            snapshot TEXT NOT NULL REFERENCES snapshots(id), tenant TEXT NOT NULL,
            key TEXT NOT NULL, principal TEXT, resource TEXT, evidence TEXT NOT NULL,
            PRIMARY KEY(snapshot,tenant,key)) WITHOUT ROWID""")
        if table in ("attachments", "assignments"):
            for column in ("principal", "resource"):
                conn.execute(f"CREATE INDEX {table}_{column} ON {table}(snapshot,tenant,{column})")
    for table in ("snapshots", *TABLES):
        for operation in ("UPDATE", "DELETE"):
            conn.execute(f"""CREATE TRIGGER prevent_{operation}_{table} BEFORE {operation} ON {table}
                BEGIN SELECT RAISE(ABORT, 'immutable evidence snapshot'); END""")


def save(path, snapshot):
    path = Path(path)
    if path.is_symlink():
        raise ValueError("Refusing linked database file")
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("PRAGMA trusted_schema=OFF")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN IMMEDIATE")
        initialize(conn)
        run = snapshot["snapshot"]
        if conn.execute("SELECT 1 FROM snapshots WHERE id=?", (run,)).fetchone():
            return
        conn.execute("INSERT INTO snapshots VALUES (?,?)", (run, encode(manifest(snapshot))))
        for tenant, records in snapshot["tenants"].items():
            for table in TABLES:
                data = records[table]
                items = data.items() if isinstance(data, dict) else enumerate(data)
                conn.executemany(f"INSERT INTO {table} VALUES (?,?,?,?,?,?)", (
                    (run, tenant, str(key), v.get("principal"), v.get("resource", v.get("scope")), encode(v))
                    for key, v in items
                ))
