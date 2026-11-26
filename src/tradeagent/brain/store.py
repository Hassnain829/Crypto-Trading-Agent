"""The pattern brain's own database (data/brain.db by default), apart from the trading journal: the setup events and
their paper trades, the newest chart notes, the scoreboard and the brain's progress. The agent's journal is only read.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    symbol TEXT NOT NULL,
    tf TEXT NOT NULL,                -- the trigger's timeframe
    trigger TEXT NOT NULL,
    side INTEGER NOT NULL,           -- 1 long, -1 short
    candle INTEGER NOT NULL,         -- open time of the trigger candle (ms)
    places INTEGER NOT NULL,         -- the higher-timeframe places, 8 bits a pair (library.place_bits)
    kind TEXT NOT NULL,              -- m: market order at the next 1m open; l: resting limit
    order_time INTEGER NOT NULL,
    until INTEGER,                   -- a limit rests until this time
    price REAL,                      -- the limit (or the fill price once filled)
    stop REAL NOT NULL,
    cancel REAL,
    status TEXT NOT NULL,            -- pending, open, closed, missed, skipped
    entry_time INTEGER,
    risk_pct REAL,                   -- the stop's distance, % of the fill
    exit_time INTEGER,
    exit_reason TEXT,
    r REAL,
    mirror_r REAL,                   -- the chance copies (history only)
    shift_r REAL,
    source TEXT NOT NULL,            -- history (the backfill) or forward
    UNIQUE (symbol, tf, trigger, side, candle)
);
CREATE INDEX IF NOT EXISTS events_status ON events (status);
CREATE INDEX IF NOT EXISTS events_candle ON events (candle);
CREATE TABLE IF NOT EXISTS notes (
    symbol TEXT NOT NULL,
    tf TEXT NOT NULL,
    candle INTEGER NOT NULL,         -- the newest closed candle read
    reading TEXT NOT NULL,           -- json
    lines TEXT NOT NULL,             -- json list of plain sentences
    PRIMARY KEY (symbol, tf)
);
CREATE TABLE IF NOT EXISTS scores (
    setup TEXT PRIMARY KEY,          -- pair|trigger|place|rule|side
    pair TEXT NOT NULL,
    tf TEXT NOT NULL,
    trigger TEXT NOT NULL,
    place INTEGER NOT NULL,
    rule TEXT NOT NULL,
    side INTEGER NOT NULL,
    category TEXT NOT NULL,          -- robust, now, before or ''
    n_all INTEGER, r_all REAL, pf_all REAL,
    n_h1 INTEGER, r_h1 REAL, n_h2 INTEGER, r_h2 REAL,
    n_l12 INTEGER, r_l12 REAL, pf_l12 REAL,
    n_fwd INTEGER, r_fwd REAL,
    mirror_h1 REAL, mirror_h2 REAL, shift_h1 REAL, shift_h2 REAL,
    years TEXT,                      -- json {year: [n, R]}
    mark TEXT                        -- a research verdict, e.g. "unseen coins 2026-11-13: fails"
);
CREATE INDEX IF NOT EXISTS scores_category ON scores (category);
CREATE TABLE IF NOT EXISTS state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

EVENT_COLUMNS = ("symbol", "tf", "trigger", "side", "candle", "places", "kind", "order_time", "until", "price", "stop",
                 "cancel", "status", "entry_time", "risk_pct", "exit_time", "exit_reason", "r", "mirror_r", "shift_r",
                 "source")


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.executescript(SCHEMA)
    return conn


def read_only(path: Path) -> sqlite3.Connection | None:
    if not path.exists():
        return None
    return sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=10)


def get_state(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    row = conn.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def set_state(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute("INSERT INTO state (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                 (key, json.dumps(value)))


def insert_events(conn: sqlite3.Connection, rows: list[dict]) -> int:
    """New events (an event seen before is kept as it is). Returns how many were new."""
    if not rows:
        return 0
    before = conn.total_changes
    conn.executemany(f"INSERT OR IGNORE INTO events ({', '.join(EVENT_COLUMNS)}) VALUES "
                     f"({', '.join('?' for _ in EVENT_COLUMNS)})",
                     [tuple(r.get(c) for c in EVENT_COLUMNS) for r in rows])
    return conn.total_changes - before
