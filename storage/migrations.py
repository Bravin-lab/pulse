"""Schema migrations, tracked through SQLite's ``PRAGMA user_version``."""
from __future__ import annotations

import sqlite3

MIGRATIONS = [
    # v1 - initial schema
    """
    CREATE TABLE samples (
        ts         REAL NOT NULL,
        iface      TEXT NOT NULL,
        down_bps   REAL NOT NULL,
        up_bps     REAL NOT NULL,
        peak_down  REAL NOT NULL,
        peak_up    REAL NOT NULL,
        rx_delta   INTEGER NOT NULL,
        tx_delta   INTEGER NOT NULL,
        rx_total   INTEGER NOT NULL,
        tx_total   INTEGER NOT NULL
    );
    CREATE INDEX idx_samples_ts ON samples(ts);
    CREATE INDEX idx_samples_iface_ts ON samples(iface, ts);

    CREATE TABLE latency (
        ts      REAL NOT NULL,
        target  TEXT NOT NULL,
        host    TEXT NOT NULL,
        avg_ms  REAL,
        min_ms  REAL,
        max_ms  REAL,
        sent    INTEGER NOT NULL,
        lost    INTEGER NOT NULL
    );
    CREATE INDEX idx_latency_ts ON latency(ts);
    CREATE INDEX idx_latency_target_ts ON latency(target, ts);

    CREATE TABLE events (
        id        INTEGER PRIMARY KEY AUTOINCREMENT,
        ts        REAL NOT NULL,
        kind      TEXT NOT NULL,
        severity  TEXT NOT NULL DEFAULT 'info',
        message   TEXT NOT NULL,
        data      TEXT
    );
    CREATE INDEX idx_events_ts ON events(ts);
    CREATE INDEX idx_events_kind_ts ON events(kind, ts);
    """,
]


def migrate(conn: sqlite3.Connection) -> int:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
        conn.executescript(script)
        conn.execute(f"PRAGMA user_version={number}")
        conn.commit()
    return len(MIGRATIONS)
