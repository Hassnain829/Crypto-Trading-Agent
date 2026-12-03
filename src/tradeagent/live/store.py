"""The live trader's records in the journal (migration 18): the mode and the approvals (settings table, audited like the
kill switch), the environments' state, and the live trades and orders."""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

from tradeagent.journal.db import now_ms

MODE_KEY = "live_mode"  # off | demo | live: where new live trades go (switched in the dashboard)
APPROVAL_KEY = "live_approval"  # the strategy version approved for live: {variant_id, params_hash, at, by}
GATE_KEY = "gate_approval"  # the user's go-live approval: {at, by, waived: [check names], note}
MODES = ("off", "demo", "live")
ACTIVE = ("entering", "open")  # trades with an order or a position on Binance
PREFIX = "CAI-"  # every client order id the agent sends starts with it


def _get(conn: sqlite3.Connection, key: str) -> tuple[Any, int | None]:
    row = conn.execute("SELECT value_json, updated_at FROM settings WHERE key = ?", (key,)).fetchone()
    return (json.loads(row[0]), row[1]) if row else (None, None)


def _set(conn: sqlite3.Connection, key: str, value: Any, source: str) -> None:
    old, _ = _get(conn, key)
    now = now_ms()
    with conn:
        conn.execute("INSERT INTO settings (key, value_json, updated_at) VALUES (?, ?, ?) ON CONFLICT (key) DO UPDATE"
                     " SET value_json = excluded.value_json, updated_at = excluded.updated_at", (key, json.dumps(value), now))
        conn.execute("INSERT INTO settings_audit (ts, key, old_json, new_json, source) VALUES (?, ?, ?, ?, ?)",
                     (now, key, json.dumps(old), json.dumps(value), source))


def get_mode(conn: sqlite3.Connection) -> str:
    value, _ = _get(conn, MODE_KEY)
    return value if value in MODES else "off"


def mode_since(conn: sqlite3.Connection) -> int | None:
    """When the current mode was switched on (signals entering before it are not traded)."""
    return _get(conn, MODE_KEY)[1]


def set_mode(conn: sqlite3.Connection, mode: str, source: str) -> None:
    if mode not in MODES:
        raise ValueError(f"live mode must be one of {MODES}")
    if mode != get_mode(conn):
        _set(conn, MODE_KEY, mode, source)


def get_live_approval(conn: sqlite3.Connection) -> dict[str, Any] | None:
    return _get(conn, APPROVAL_KEY)[0]


def set_live_approval(conn: sqlite3.Connection, variant_id: str, params_hash: str, source: str) -> None:
    _set(conn, APPROVAL_KEY, {"variant_id": variant_id, "params_hash": params_hash, "at": now_ms(), "by": source}, source)


def get_gate_approval(conn: sqlite3.Connection) -> dict[str, Any] | None:
    return _get(conn, GATE_KEY)[0]


def set_gate_approval(conn: sqlite3.Connection, waived: list[str], note: str, source: str) -> None:
    _set(conn, GATE_KEY, {"at": now_ms(), "by": source, "waived": waived, "note": note}, source)


def client_id(env: str, trade_id: int, role: str, n: int) -> str:
    """CAI-<D|L>-<trade id>-<E|S|T|X><n>: 36 characters at most, Binance's allowed characters only."""
    letter = {"entry": "E", "stop": "S", "target": "T", "exit": "X"}[role]
    return f"{PREFIX}{'D' if env == 'demo' else 'L'}-{trade_id}-{letter}{n}"


def utc_day(ms: int) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ms / 1000))


def current_stop(t: sqlite3.Row | dict[str, Any]) -> float:
    """The open trade's stop-loss now: the user's from the dashboard, else the plan's (live_trades.stop stays the plan,
    so R and the shadow check keep the planned risk)."""
    user = json.loads(t["context_json"] or "{}").get("user_sl")
    return user["price"] if user and user.get("price") else t["stop"]


COMMANDS = ("close", "stop", "target")
COMMAND_MAX_AGE_MS = 5 * 60_000  # a request the trader did not see in this time (the agent was off) is not done


def request_command(conn: sqlite3.Connection, env: str, trade_id: int, action: str, price: float | None = None,
                    source: str = "dashboard") -> int:
    """The user's request for one open live trade (the dashboard writes it; the trader does it). Returns its id."""
    if action not in COMMANDS:
        raise ValueError(f"the action must be one of {COMMANDS}")
    if action != "close" and not (price and price > 0):
        raise ValueError("a price above 0 is needed")
    row = conn.execute("SELECT status FROM live_trades WHERE id = ? AND env = ?", (trade_id, env)).fetchone()
    if row is None or row[0] not in ACTIVE:
        raise ValueError("the trade is no longer open")
    with conn:
        cur = conn.execute("INSERT INTO live_commands (env, live_trade_id, action, price, status, source, created_at)"
                           " VALUES (?, ?, ?, ?, 'pending', ?, ?)",
                           (env, trade_id, action, price if action != "close" else None, source, now_ms()))
    return int(cur.lastrowid)


def recent_commands(conn: sqlite3.Connection, env: str, since: int) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT c.*, t.symbol, t.side FROM live_commands c LEFT JOIN live_trades t ON t.id = c.live_trade_id"
                        " WHERE c.env = ? AND c.created_at >= ? ORDER BY c.id DESC LIMIT 8", (env, since)).fetchall()
    return [dict(r) for r in rows]


class LiveStore:
    """Rows of live_trades, live_orders and live_state on one connection (the trader's own)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # ---- trades --------------------------------------------------------------------------------
    def trade(self, trade_id: int) -> sqlite3.Row:
        return self.conn.execute("SELECT * FROM live_trades WHERE id = ?", (trade_id,)).fetchone()

    def trades(self, env: str, statuses: tuple[str, ...] = ACTIVE) -> list[sqlite3.Row]:
        marks = ", ".join("?" * len(statuses))
        return self.conn.execute(f"SELECT * FROM live_trades WHERE env = ? AND status IN ({marks}) ORDER BY entry_time, id",
                                 (env, *statuses)).fetchall()

    def decided(self, env: str, variant_id: str, symbol: str, tf: str, side: str, confirm_time: int) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM live_trades WHERE env = ? AND variant_id = ? AND symbol = ? AND timeframe = ? AND side = ?"
            " AND confirm_time = ?", (env, variant_id, symbol, tf, side, confirm_time)).fetchone() is not None

    def insert_trade(self, **fields: Any) -> int:
        now = now_ms()
        fields = {**fields, "created_at": now, "updated_at": now}
        if isinstance(fields.get("context_json"), dict):
            fields["context_json"] = json.dumps(fields["context_json"], sort_keys=True)
        names = ", ".join(fields)
        with self.conn:
            cur = self.conn.execute(f"INSERT INTO live_trades ({names}) VALUES ({', '.join('?' * len(fields))})",
                                    tuple(fields.values()))
        return int(cur.lastrowid)

    def update_trade(self, live_id: int, /, **fields: Any) -> None:
        fields["updated_at"] = now_ms()
        sets = ", ".join(f"{k} = ?" for k in fields)
        with self.conn:
            self.conn.execute(f"UPDATE live_trades SET {sets} WHERE id = ?", (*fields.values(), live_id))

    def context(self, trade: sqlite3.Row) -> dict[str, Any]:
        return json.loads(trade["context_json"] or "{}")

    # ---- orders --------------------------------------------------------------------------------
    def orders(self, trade_id: int, role: str | None = None) -> list[sqlite3.Row]:
        if role:
            return self.conn.execute("SELECT * FROM live_orders WHERE live_trade_id = ? AND role = ? ORDER BY id",
                                     (trade_id, role)).fetchall()
        return self.conn.execute("SELECT * FROM live_orders WHERE live_trade_id = ? ORDER BY id", (trade_id,)).fetchall()

    def order_by_client(self, client: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM live_orders WHERE client_id = ?", (client,)).fetchone()

    def next_n(self, trade_id: int) -> int:
        return (self.conn.execute("SELECT count(*) FROM live_orders WHERE live_trade_id = ?", (trade_id,)).fetchone()[0]) + 1

    def insert_order(self, **fields: Any) -> int:
        now = now_ms()
        fields = {**fields, "created_at": now, "updated_at": now}
        names = ", ".join(fields)
        with self.conn:
            cur = self.conn.execute(f"INSERT INTO live_orders ({names}) VALUES ({', '.join('?' * len(fields))})",
                                    tuple(fields.values()))
        return int(cur.lastrowid)

    def update_order(self, order_id: int, /, **fields: Any) -> None:
        fields["updated_at"] = now_ms()
        sets = ", ".join(f"{k} = ?" for k in fields)
        with self.conn:
            self.conn.execute(f"UPDATE live_orders SET {sets} WHERE id = ?", (*fields.values(), order_id))

    def working_orders(self, env: str) -> list[sqlite3.Row]:
        """Orders the records think are still working on Binance."""
        return self.conn.execute("SELECT * FROM live_orders WHERE env = ? AND status IN ('sending', 'new', 'partially_filled')"
                                 " ORDER BY id", (env,)).fetchall()

    # ---- the user's requests from the dashboard ------------------------------------------------
    def pending_commands(self, env: str) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM live_commands WHERE env = ? AND status = 'pending' ORDER BY id",
                                 (env,)).fetchall()

    def finish_command(self, command_id: int, status: str, result: str) -> None:
        with self.conn:
            self.conn.execute("UPDATE live_commands SET status = ?, result = ?, handled_at = ? WHERE id = ?",
                              (status, result, now_ms(), command_id))

    # ---- environment state ---------------------------------------------------------------------
    def state(self, env: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM live_state WHERE env = ?", (env,)).fetchone()
        if row is None:
            return {"env": env, "wallet": None, "equity": None, "available": None, "day": None, "day_start": None,
                    "status": {}, "updated_at": None}
        out = dict(row)
        out["status"] = json.loads(out.pop("status_json") or "{}")
        return out

    def save_state(self, env: str, *, status: dict[str, Any] | None = None, **fields: Any) -> None:
        """Upsert the environment's row; `status` is merged into status_json (None values remove a key)."""
        current = self.state(env)
        merged = dict(current["status"])
        for k, v in (status or {}).items():
            if v is None:
                merged.pop(k, None)
            else:
                merged[k] = v
        row = {k: fields.get(k, current.get(k)) for k in ("wallet", "equity", "available", "day", "day_start")}
        with self.conn:
            self.conn.execute(
                "INSERT INTO live_state (env, wallet, equity, available, day, day_start, status_json, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (env) DO UPDATE SET wallet = excluded.wallet,"
                " equity = excluded.equity, available = excluded.available, day = excluded.day,"
                " day_start = excluded.day_start, status_json = excluded.status_json, updated_at = excluded.updated_at",
                (env, row["wallet"], row["equity"], row["available"], row["day"], row["day_start"],
                 json.dumps(merged, sort_keys=True), now_ms()))
