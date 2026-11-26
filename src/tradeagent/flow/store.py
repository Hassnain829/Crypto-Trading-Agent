"""The market-flow database (data/streams.db by default), apart from the trading journal. The recorder (recorder.py) is
its only writer; the setup engine reads it when it records a trade's context (context.py). Times are UTC ms."""

from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS liquidations (       -- Binance liquidation orders (!forceOrder@arr): at most one a second a market
    time INTEGER NOT NULL,                       -- the order's trade time
    symbol TEXT NOT NULL,                        -- the agent's coin (XRP, SOL, ETH) or BTC
    side TEXT NOT NULL,                          -- long: a long position was liquidated (the order sells); short: the opposite
    price REAL NOT NULL,                         -- average fill price
    qty REAL NOT NULL,
    usd REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS liquidations_symbol_time ON liquidations (symbol, time);
CREATE TABLE IF NOT EXISTS trade_flow (         -- aggregated trades summed per minute; buy/sell = the taker's side
    symbol TEXT NOT NULL,
    minute INTEGER NOT NULL,                     -- open time of the minute
    buy_usd REAL NOT NULL,
    sell_usd REAL NOT NULL,
    trades INTEGER NOT NULL,
    buy50 REAL NOT NULL, sell50 REAL NOT NULL, n50 INTEGER NOT NULL,       -- single trades of $50k or more
    buy250 REAL NOT NULL, sell250 REAL NOT NULL, n250 INTEGER NOT NULL,    -- $250k or more
    buy1m REAL NOT NULL, sell1m REAL NOT NULL, n1m INTEGER NOT NULL,       -- $1M or more
    max_usd REAL NOT NULL,                       -- the biggest single trade
    PRIMARY KEY (symbol, minute)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS book (               -- the REST order book (1000 levels a side), about once a minute
    symbol TEXT NOT NULL,
    time INTEGER NOT NULL,
    mid REAL NOT NULL,
    bid025 REAL, ask025 REAL, bid05 REAL, ask05 REAL,   -- USD resting within 0.25% / 0.5% of the mid
    bid1 REAL, ask1 REAL, bid2 REAL, ask2 REAL,          -- ... within 1% / 2% (partial when reach_pct is smaller)
    reach_pct REAL NOT NULL,                     -- how far the 1000 levels reach, % of the mid (the smaller side)
    wall_bid_pct REAL, wall_bid_usd REAL,        -- the largest single bid level within 1%: its distance and size
    wall_ask_pct REAL, wall_ask_usd REAL,
    PRIMARY KEY (symbol, time)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS cz_liq (             -- Coinalyze's 1-minute liquidation history of the Binance perp, kept for good
    symbol TEXT NOT NULL,                        -- (Coinalyze deletes intraday data after ~1,500-3,000 points)
    time INTEGER NOT NULL,                       -- minutes without liquidations have no row
    long_usd REAL NOT NULL,
    short_usd REAL NOT NULL,
    PRIMARY KEY (symbol, time)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS cz_liq12 (           -- Coinalyze's 12-hour liquidation history (the signal card's B3a2 flag)
    symbol TEXT NOT NULL,
    time INTEGER NOT NULL,                       -- the bar's start; the newest bar grows until it is over
    long_usd REAL NOT NULL,
    short_usd REAL NOT NULL,
    PRIMARY KEY (symbol, time)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS macro (              -- daily closes of outside markets (the signal card's B4b flag)
    series TEXT NOT NULL,                        -- SP500 (Yahoo ^GSPC)
    day TEXT NOT NULL,                           -- the market's own day (YYYY-MM-DD); today's close changes until it is over
    value REAL NOT NULL,
    PRIMARY KEY (series, day)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

ALIVE_MS = 120_000  # a recorder whose heartbeat is older than this is gone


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


def recorder_alive(path: Path, now_ms: int | None = None) -> bool:
    """True while a recorder process keeps its heartbeat fresh."""
    conn = read_only(path)
    if conn is None:
        return False
    try:
        beat = get_state(conn, "heartbeat")
    except sqlite3.Error:
        return False
    finally:
        conn.close()
    now = now_ms if now_ms is not None else int(time.time() * 1000)
    return bool(beat) and now - int(beat.get("at", 0)) < ALIVE_MS
