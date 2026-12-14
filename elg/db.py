"""Transactional state (jobs, research log, completed work units, archive manifest) in SQLite.

Adapted from SOLARIS backend/db.py (rev 761754f). Added: a versioned schema with ordered
migrations; before any migration the database file is copied to /data/backups.
"""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import contextmanager

from . import config

# Ordered migrations: index + 1 = schema version after applying it. Never edit a released
# migration; append a new one.
MIGRATIONS: list[str] = [
    # v1: SOLARIS job queue
    """
    CREATE TABLE IF NOT EXISTS jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        type TEXT NOT NULL,
        params TEXT NOT NULL DEFAULT '{}',
        status TEXT NOT NULL DEFAULT 'queued',
        progress REAL NOT NULL DEFAULT 0,
        message TEXT DEFAULT '',
        workers INTEGER,
        result TEXT,
        error TEXT,
        created REAL NOT NULL,
        started REAL,
        finished REAL,
        cpu_seconds REAL NOT NULL DEFAULT 0,
        parent_id INTEGER
    );
    CREATE TABLE IF NOT EXISTS job_units (job_id INTEGER NOT NULL, unit TEXT NOT NULL, PRIMARY KEY (job_id, unit));
    CREATE TABLE IF NOT EXISTS research_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, job_id INTEGER,
        level TEXT NOT NULL DEFAULT 'info', message TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
    """,
    # v2: every archive request (query, URL, UTC time, release, checksum, record counts)
    """
    CREATE TABLE IF NOT EXISTS archive_requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        target TEXT, source TEXT NOT NULL, release TEXT, url TEXT NOT NULL, query TEXT,
        retrieved_utc TEXT NOT NULL, sha256 TEXT, bytes INTEGER, n_records INTEGER,
        raw_path TEXT, status TEXT NOT NULL, error TEXT, from_cache INTEGER NOT NULL DEFAULT 0);
    CREATE INDEX IF NOT EXISTS ix_archive_target ON archive_requests(target, source);
    """,
]
SCHEMA_VERSION = len(MIGRATIONS)


def connect() -> sqlite3.Connection:
    config.ensure_dirs()
    con = sqlite3.connect(config.DB_PATH, timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    return con


@contextmanager
def conn():
    con = connect()
    try:
        yield con
    finally:
        con.close()


def schema_version(c: sqlite3.Connection) -> int:
    has_meta = c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='meta'").fetchone()
    if not has_meta:
        return 0
    r = c.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    return int(r["value"]) if r else 0


def backup(tag: str) -> str | None:
    if not config.DB_PATH.exists():
        return None
    dst = config.BACKUP_DIR / f"elg-{time.strftime('%Y%m%dT%H%M%S', time.gmtime())}-{tag}.sqlite"
    with conn() as c:          # consistent copy even in WAL mode
        b = sqlite3.connect(dst)
        c.backup(b)
        b.close()
    return str(dst)


def init_db() -> dict:
    """Create or migrate the schema. Returns {"from": v0, "to": v1, "backup": path|None}."""
    config.ensure_dirs()
    with conn() as c:
        v0 = schema_version(c)
    if v0 > SCHEMA_VERSION:
        raise RuntimeError(f"database schema v{v0} is newer than this application (v{SCHEMA_VERSION}); "
                           "restore the previous image or a backup")
    bak = backup(f"before-v{SCHEMA_VERSION}") if 0 < v0 < SCHEMA_VERSION else None
    with conn() as c:
        for i in range(v0, SCHEMA_VERSION):
            c.execute("BEGIN")
            for stmt in [s for s in MIGRATIONS[i].split(";") if s.strip()]:
                c.execute(stmt)
            c.execute("INSERT INTO meta(key, value) VALUES('schema_version', ?) "
                      "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (str(i + 1),))
            c.execute("COMMIT")
        c.execute("INSERT OR IGNORE INTO meta(key, value) VALUES('initialised', ?)", (str(time.time()),))
    return {"from": v0, "to": SCHEMA_VERSION, "backup": bak}


def log(message: str, level: str = "info", job_id: int | None = None) -> None:
    with conn() as c:
        c.execute("INSERT INTO research_log(ts, job_id, level, message) VALUES(?,?,?,?)",
                  (time.time(), job_id, level, message))


def row_to_dict(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    d = dict(row)
    for k in ("params", "result"):
        if k in d and d[k]:
            try:
                d[k] = json.loads(d[k])
            except ValueError:
                pass
    return d

